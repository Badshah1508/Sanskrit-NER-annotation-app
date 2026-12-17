from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import case, func
from sqlalchemy.orm import Session, selectinload

from ..auth import get_current_user, resolve_workspace_scope
from ..database import get_db
from ..models import Sentence, User
from ..schemas import DatasetStatsOut, SentenceOut, WorkspaceInfo

router = APIRouter(prefix="/api/dataset", tags=["dataset"])


def compute_range_stats(db: Session, ws_name: str, start_pos: int, end_pos: int) -> DatasetStatsOut:
    if end_pos < start_pos:
        return DatasetStatsOut(
            workspace=ws_name,
            range_start=start_pos,
            range_end=end_pos,
            total_documents=0,
            total_sentences=0,
            assigned_sentences=0,
            pending_sentences=0,
            in_progress_sentences=0,
            skipped_sentences=0,
            verified_sentences=0,
            total_tokens=0,
            completion_percentage=0.0,
            is_completed=False,
        )

    row = (
        db.query(
            func.count(Sentence.id),
            func.count(func.distinct(Sentence.doc_id)),
            func.coalesce(func.sum(Sentence.token_count), 0),
            func.coalesce(func.sum(case((Sentence.annotation_status == "pending", 1), else_=0)), 0),
            func.coalesce(func.sum(case((Sentence.annotation_status == "in_progress", 1), else_=0)), 0),
            func.coalesce(func.sum(case((Sentence.annotation_status == "skipped", 1), else_=0)), 0),
            func.coalesce(func.sum(case((Sentence.annotation_status == "verified", 1), else_=0)), 0),
        )
        .filter(
            Sentence.sentence_position >= start_pos,
            Sentence.sentence_position <= end_pos,
        )
        .one()
    )

    total_sentences = int(row[0] or 0)
    total_documents = int(row[1] or 0)
    total_tokens = int(row[2] or 0)
    pending = int(row[3] or 0)
    in_progress = int(row[4] or 0)
    skipped = int(row[5] or 0)
    verified = int(row[6] or 0)

    completion_pct = round((verified / total_sentences) * 100.0, 2) if total_sentences > 0 else 0.0
    is_completed = (
        total_sentences > 0
        and verified == total_sentences
        and pending == 0
        and in_progress == 0
        and skipped == 0
    )

    return DatasetStatsOut(
        workspace=ws_name,
        range_start=start_pos,
        range_end=end_pos,
        total_documents=total_documents,
        total_sentences=total_sentences,
        assigned_sentences=total_sentences,
        pending_sentences=pending,
        in_progress_sentences=in_progress,
        skipped_sentences=skipped,
        verified_sentences=verified,
        total_tokens=total_tokens,
        completion_percentage=completion_pct,
        is_completed=is_completed,
    )


def fetch_next_sentence_in_scope(
    db: Session,
    start_pos: int,
    end_pos: int,
    prefer_other_than: Optional[str] = None,
) -> Optional[Sentence]:
    if end_pos < start_pos:
        return None

    base_filter = [
        Sentence.sentence_position >= start_pos,
        Sentence.sentence_position <= end_pos,
    ]
    if prefer_other_than:
        base_filter.append(Sentence.annotation_id != prefer_other_than)

    # 1. First in_progress draft
    nxt = (
        db.query(Sentence)
        .options(selectinload(Sentence.tokens))
        .filter(*base_filter, Sentence.annotation_status == "in_progress")
        .order_by(Sentence.sentence_position.asc())
        .first()
    )
    if nxt:
        return nxt

    # 2. First pending sentence
    nxt = (
        db.query(Sentence)
        .options(selectinload(Sentence.tokens))
        .filter(*base_filter, Sentence.annotation_status == "pending")
        .order_by(Sentence.sentence_position.asc())
        .first()
    )
    if nxt:
        return nxt

    # 3. Earliest skipped sentence (second pass)
    nxt = (
        db.query(Sentence)
        .options(selectinload(Sentence.tokens))
        .filter(*base_filter, Sentence.annotation_status == "skipped")
        .order_by(Sentence.skipped_at.asc(), Sentence.sentence_position.asc())
        .first()
    )
    if nxt:
        return nxt

    if prefer_other_than:
        # Check if the excluded sentence itself is still unverified (e.g., last skipped item)
        return (
            db.query(Sentence)
            .options(selectinload(Sentence.tokens))
            .filter(
                Sentence.sentence_position >= start_pos,
                Sentence.sentence_position <= end_pos,
                Sentence.annotation_id == prefer_other_than,
                Sentence.annotation_status != "verified",
            )
            .first()
        )
    return None


@router.get("/workspaces", response_model=list[WorkspaceInfo])
def list_workspaces(
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    annotators = (
        db.query(User)
        .filter(User.role == "annotator")
        .order_by(User.assigned_range_start.asc(), User.username.asc())
        .all()
    )
    workspaces: list[WorkspaceInfo] = []
    for u in annotators:
        start_pos = u.assigned_range_start or 0
        end_pos = u.assigned_range_end or -1
        stats = compute_range_stats(db, u.username, start_pos, end_pos)
        workspaces.append(
            WorkspaceInfo(
                workspace=u.username,
                display_name=u.display_name,
                range_start=start_pos,
                range_end=end_pos,
                sentence_count=stats.assigned_sentences,
                document_count=stats.total_documents,
                verified_sentences=stats.verified_sentences,
                skipped_sentences=stats.skipped_sentences,
            )
        )
    return workspaces


@router.get("/stats", response_model=DatasetStatsOut)
def get_dataset_stats(
    workspace: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ws_name, start_pos, end_pos = resolve_workspace_scope(current_user, workspace, db)
    return compute_range_stats(db, ws_name, start_pos, end_pos)


@router.get("/sentences/next", response_model=SentenceOut)
def get_next_sentence(
    workspace: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ws_name, start_pos, end_pos = resolve_workspace_scope(current_user, workspace, db)
    nxt = fetch_next_sentence_in_scope(db, start_pos, end_pos)
    if nxt:
        return SentenceOut.model_validate(nxt)

    stats = compute_range_stats(db, ws_name, start_pos, end_pos)
    if stats.is_completed:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"COMPLETED: All {stats.assigned_sentences} sentences in workspace '{ws_name}' have been verified.",
        )

    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=(
            f"CONFLICT: No sentence returned for workspace '{ws_name}' while status counts disagree "
            f"(assigned={stats.assigned_sentences}, verified={stats.verified_sentences}, "
            f"pending={stats.pending_sentences}, in_progress={stats.in_progress_sentences}, "
            f"skipped={stats.skipped_sentences})."
        ),
    )
