from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .config import get_settings
from .database import get_db
from .models import Sentence, User

bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(plain_password: str) -> str:
    salt = bcrypt.gensalt(rounds=10)
    return bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(user: User) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user.username,
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def authenticate_user(db: Session, identifier: str, password: str) -> Optional[User]:
    cleaned = identifier.strip().lower()
    user = (
        db.query(User)
        .filter(or_(func.lower(User.username) == cleaned, func.lower(User.email) == cleaned))
        .first()
    )
    if not user or not verify_password(password, user.password_hash):
        return None
    return user


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    settings = get_settings()
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
        username = payload.get("sub")
        if not username:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token payload.")
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired. Please sign in again.")
    except jwt.PyJWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authentication token.")

    user = db.query(User).filter(User.username == username).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account no longer exists.")
    return user


def resolve_workspace_scope(
    current_user: User,
    requested_workspace: Optional[str],
    db: Session,
) -> tuple[str, int, int]:
    """
    Resolve trusted server-side (workspace_name, start_pos, end_pos) from the DB.
    Annotators are strictly locked to their own assigned_range_start..assigned_range_end.
    Admin may inspect 'all' or any specific annotator workspace ('user1'..'user7').
    """
    req = requested_workspace.strip().lower() if requested_workspace else None

    if current_user.role != "admin":
        if req and req != current_user.username.lower():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied: {current_user.username} cannot access workspace '{requested_workspace}'.",
            )
        if current_user.assigned_range_start is None or current_user.assigned_range_end is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Workspace assignment range is not configured for this user.",
            )
        return (
            current_user.username,
            current_user.assigned_range_start,
            current_user.assigned_range_end,
        )

    # Admin user
    if not req or req == "all":
        bounds = db.query(
            func.min(Sentence.sentence_position),
            func.max(Sentence.sentence_position),
        ).first()
        min_pos = int(bounds[0]) if bounds and bounds[0] is not None else 1
        max_pos = int(bounds[1]) if bounds and bounds[1] is not None else 0
        return ("all", min_pos, max_pos)

    target_user = (
        db.query(User)
        .filter(func.lower(User.username) == req, User.role == "annotator")
        .first()
    )
    if not target_user or target_user.assigned_range_start is None or target_user.assigned_range_end is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Workspace '{requested_workspace}' not found.",
        )
    return (
        target_user.username,
        target_user.assigned_range_start,
        target_user.assigned_range_end,
    )


def assert_sentence_in_scope(
    sentence: Sentence,
    current_user: User,
    db: Session,
    requested_workspace: Optional[str] = None,
) -> tuple[str, int, int]:
    """
    Validate that sentence.sentence_position falls strictly inside the resolved
    trusted server-side range. Raises HTTP 403 on cross-workspace access.
    """
    ws_name, start_pos, end_pos = resolve_workspace_scope(current_user, requested_workspace, db)
    if not (start_pos <= sentence.sentence_position <= end_pos):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Cross-workspace action rejected: sentence position {sentence.sentence_position} "
                f"is outside workspace '{ws_name}' range [{start_pos}, {end_pos}]."
            ),
        )
    return ws_name, start_pos, end_pos
