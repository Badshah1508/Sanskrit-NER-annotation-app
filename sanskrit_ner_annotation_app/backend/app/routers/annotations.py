from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, selectinload

from ..auth import assert_sentence_in_scope, get_current_user, resolve_workspace_scope
from ..config import APPROVED_NER_TAG_SET
from ..database import get_db
from ..models import Sentence, User, utcnow
from ..schemas import (
    AnnotationPayload,
    SentenceOut,
    SkipResponse,
    SkippedSentenceSummary,
)
from .dataset import compute_range_stats, fetch_next_sentence_in_scope

router = APIRouter(prefix="/api/annotations", tags=["annotations"])


def _get_sentence_or_404(db: Session, annotation_id: str) -> Sentence:
    sentence = (
        db.query(Sentence)
        .options(selectinload(Sentence.tokens))
        .filter(Sentence.annotation_id == annotation_id)
        .first()
    )
    if not sentence:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Sentence '{annotation_id}' not found.",
        )
    return sentence


def _normalize_optional_tag(raw_tag: Optional[str]) -> Optional[str]:
    if raw_tag is None:
        return None
    cleaned = raw_tag.strip()
    if not cleaned:
        return None
    if cleaned not in APPROVED_NER_TAG_SET:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid NER tag '{cleaned}'. Approved tags: {sorted(APPROVED_NER_TAG_SET)}",
        )
    return cleaned


@router.get("/skipped", response_model=list[SkippedSentenceSummary])
def list_skipped_sentences(
    workspace: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _ws_name, start_pos, end_pos = resolve_workspace_scope(current_user, workspace, db)
    if end_pos < start_pos:
        return []

    rows = (
        db.query(Sentence)
        .options(selectinload(Sentence.tokens))
        .filter(
            Sentence.sentence_position >= start_pos,
            Sentence.sentence_position <= end_pos,
            Sentence.annotation_status == "skipped",
        )
        .order_by(Sentence.skipped_at.asc(), Sentence.sentence_position.asc())
        .all()
    )
    return [
        SkippedSentenceSummary(
            annotation_id=s.annotation_id,
            sentence_position=s.sentence_position,
            doc_id=s.doc_id,
            sentence_id=s.sentence_id,
            sentence_text=s.sentence_text,
            token_count=s.token_count,
            assigned_tag_count=sum(1 for t in s.tokens if t.gold_ner_tag),
            annotation_note=s.annotation_note,
            skipped_at=s.skipped_at,
        )
        for s in rows
    ]


@router.post("/{annotation_id}/draft", response_model=SentenceOut)
def save_draft(
    annotation_id: str,
    payload: AnnotationPayload,
    workspace: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sentence = _get_sentence_or_404(db, annotation_id)
    assert_sentence_in_scope(sentence, current_user, db, workspace)

    token_map = {t.token_id: t for t in sentence.tokens}
    seen_ids: set[int] = set()
    updates: list[tuple[int, Optional[str]]] = []

    for item in payload.tokens:
        if item.token_id not in token_map:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown token_id {item.token_id} for sentence '{annotation_id}'.",
            )
        if item.token_id in seen_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Duplicate token_id {item.token_id} in draft payload.",
            )
        seen_ids.add(item.token_id)
        updates.append((item.token_id, _normalize_optional_tag(item.gold_ner_tag)))

    for tid, tag in updates:
        token_map[tid].gold_ner_tag = tag

    if payload.annotation_note is not None:
        sentence.annotation_note = payload.annotation_note.strip() or None
    sentence.annotation_status = "in_progress"
    sentence.skipped_at = None
    sentence.updated_at = utcnow()

    db.commit()
    db.refresh(sentence)
    return SentenceOut.model_validate(sentence)


@router.post("/{annotation_id}/verify", response_model=SentenceOut)
def verify_sentence(
    annotation_id: str,
    payload: AnnotationPayload,
    workspace: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Atomic verification transaction:
    Validates that ALL tokens exist and carry an approved NER tag from the 10-tag list.
    Rolls back completely if any token is missing or invalid.
    """
    sentence = _get_sentence_or_404(db, annotation_id)
    assert_sentence_in_scope(sentence, current_user, db, workspace)

    token_map = {t.token_id: t for t in sentence.tokens}
    expected_ids = set(token_map.keys())
    if not expected_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Sentence '{annotation_id}' has no tokens to verify.",
        )

    validated_tags: dict[int, str] = {}
    try:
        for item in payload.tokens:
            if item.token_id not in token_map:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Unknown token_id {item.token_id} for sentence '{annotation_id}'.",
                )
            if item.token_id in validated_tags:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Duplicate token_id {item.token_id} in verification payload.",
                )
            tag = _normalize_optional_tag(item.gold_ner_tag)
            if tag is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Token #{item.token_id} ('{token_map[item.token_id].token}') is unassigned. Every token must have a valid NER tag before verification.",
                )
            validated_tags[item.token_id] = tag

        missing_ids = sorted(expected_ids - set(validated_tags.keys()))
        if missing_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Missing token_id(s) {missing_ids} for sentence '{annotation_id}'.",
            )

        for tid, tag in validated_tags.items():
            token_map[tid].gold_ner_tag = tag

        if payload.annotation_note is not None:
            sentence.annotation_note = payload.annotation_note.strip() or None
        sentence.annotation_status = "verified"
        sentence.verified_by = current_user.username
        sentence.verified_at = utcnow()
        sentence.skipped_at = None
        sentence.updated_at = utcnow()

        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Atomic verification transaction failed and was rolled back.",
        ) from exc

    db.refresh(sentence)
    return SentenceOut.model_validate(sentence)


@router.post("/{annotation_id}/skip", response_model=SkipResponse)
def skip_sentence(
    annotation_id: str,
    payload: Optional[AnnotationPayload] = Body(default=None),
    workspace: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sentence = _get_sentence_or_404(db, annotation_id)
    ws_name, start_pos, end_pos = assert_sentence_in_scope(sentence, current_user, db, workspace)

    if sentence.annotation_status == "verified":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Sentence '{annotation_id}' is already verified and cannot be skipped.",
        )

    if payload is not None:
        token_map = {t.token_id: t for t in sentence.tokens}
        seen_ids: set[int] = set()
        updates: list[tuple[int, Optional[str]]] = []
        for item in payload.tokens:
            if item.token_id not in token_map:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Unknown token_id {item.token_id} for sentence '{annotation_id}'.",
                )
            if item.token_id in seen_ids:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Duplicate token_id {item.token_id} in skip payload.",
                )
            seen_ids.add(item.token_id)
            updates.append((item.token_id, _normalize_optional_tag(item.gold_ner_tag)))

        for tid, tag in updates:
            token_map[tid].gold_ner_tag = tag
        if payload.annotation_note is not None:
            sentence.annotation_note = payload.annotation_note.strip() or None

    sentence.annotation_status = "skipped"
    sentence.skipped_at = utcnow()
    sentence.updated_at = utcnow()
    db.commit()

    nxt = fetch_next_sentence_in_scope(db, start_pos, end_pos, prefer_other_than=annotation_id)
    stats = compute_range_stats(db, ws_name, start_pos, end_pos)
    return SkipResponse(
        skipped_annotation_id=annotation_id,
        next_sentence=SentenceOut.model_validate(nxt) if nxt else None,
        completed=stats.is_completed,
        message=(
            None
            if nxt
            else f"Skipped queue has no other unverified sentences in workspace '{ws_name}'."
        ),
    )


@router.post("/{annotation_id}/resume", response_model=SentenceOut)
def resume_skipped_sentence(
    annotation_id: str,
    workspace: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sentence = _get_sentence_or_404(db, annotation_id)
    assert_sentence_in_scope(sentence, current_user, db, workspace)

    if sentence.annotation_status == "verified":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Sentence '{annotation_id}' is already verified.",
        )

    sentence.annotation_status = "in_progress"
    sentence.skipped_at = None
    sentence.updated_at = utcnow()
    db.commit()
    db.refresh(sentence)
    return SentenceOut.model_validate(sentence)
