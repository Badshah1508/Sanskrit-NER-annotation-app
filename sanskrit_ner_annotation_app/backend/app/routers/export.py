from __future__ import annotations

import csv
import io
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session, selectinload

from ..auth import get_current_user, resolve_workspace_scope
from ..database import get_db
from ..models import Sentence, User

router = APIRouter(prefix="/api/export", tags=["export"])

CSV_COLUMNS = [
    "doc_id",
    "sentence_id",
    "annotation_id",
    "sentence_text",
    "token_id",
    "token",
    "ner_hint",
    "gold_ner_tag",
    "annotation_status",
    "annotation_note",
    "verified_by",
    "verified_at",
]


def _ensure_admin(current_user: User) -> None:
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Export is restricted to administrator accounts.",
        )


def _fetch_verified_sentences(
    db: Session,
    current_user: User,
    workspace: Optional[str],
) -> tuple[str, list[Sentence]]:
    ws_name, start_pos, end_pos = resolve_workspace_scope(current_user, workspace, db)
    if end_pos < start_pos:
        return ws_name, []

    sentences = (
        db.query(Sentence)
        .options(selectinload(Sentence.tokens))
        .filter(
            Sentence.sentence_position >= start_pos,
            Sentence.sentence_position <= end_pos,
            Sentence.annotation_status == "verified",
        )
        .order_by(Sentence.sentence_position.asc())
        .all()
    )
    return ws_name, sentences


@router.get("/verified.csv")
def export_verified_csv(
    workspace: Optional[str] = Query(default="all"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _ensure_admin(current_user)
    ws_name, sentences = _fetch_verified_sentences(db, current_user, workspace)

    def _csv_stream():
        buffer = io.StringIO()
        # UTF-8 BOM for Excel / Devanagari safety
        buffer.write("\ufeff")
        writer = csv.writer(buffer)
        writer.writerow(CSV_COLUMNS)
        yield buffer.getvalue().encode("utf-8")
        buffer.seek(0)
        buffer.truncate(0)

        for sent in sentences:
            verified_at_str = sent.verified_at.isoformat() if sent.verified_at else ""
            for tok in sent.tokens:
                writer.writerow(
                    [
                        sent.doc_id,
                        sent.sentence_id,
                        sent.annotation_id,
                        sent.sentence_text,
                        tok.token_id,
                        tok.token,
                        tok.ner_hint or "",
                        tok.gold_ner_tag or "",
                        sent.annotation_status,
                        sent.annotation_note or "",
                        sent.verified_by or "",
                        verified_at_str,
                    ]
                )
            yield buffer.getvalue().encode("utf-8")
            buffer.seek(0)
            buffer.truncate(0)

    filename = f"sanskrit_ner_verified_{ws_name}.csv"
    return StreamingResponse(
        _csv_stream(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/verified.conll")
def export_verified_conll(
    workspace: Optional[str] = Query(default="all"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _ensure_admin(current_user)
    ws_name, sentences = _fetch_verified_sentences(db, current_user, workspace)

    lines: list[str] = []
    for sent in sentences:
        for tok in sent.tokens:
            lines.append(f"{tok.token}\t{tok.gold_ner_tag or 'O'}")
        lines.append("")

    content = "\n".join(lines)
    filename = f"sanskrit_ner_verified_{ws_name}.conll"
    return Response(
        content=content.encode("utf-8"),
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
