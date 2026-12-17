from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=1, max_length=128)


class UserOut(BaseModel):
    id: int
    username: str
    email: Optional[str] = None
    display_name: str
    role: str
    assigned_range_start: Optional[int] = None
    assigned_range_end: Optional[int] = None

    model_config = {"from_attributes": True}


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class WorkspaceInfo(BaseModel):
    workspace: str
    display_name: str
    range_start: int
    range_end: int
    sentence_count: int
    document_count: int
    verified_sentences: int
    skipped_sentences: int


class DatasetStatsOut(BaseModel):
    workspace: str
    range_start: int
    range_end: int
    total_documents: int
    total_sentences: int
    assigned_sentences: int
    pending_sentences: int
    in_progress_sentences: int
    skipped_sentences: int
    verified_sentences: int
    total_tokens: int
    completion_percentage: float
    is_completed: bool


class TokenOut(BaseModel):
    id: int
    token_id: int
    token: str
    ner_hint: Optional[str] = None
    gold_ner_tag: Optional[str] = None

    model_config = {"from_attributes": True}


class SentenceOut(BaseModel):
    id: int
    sentence_position: int
    doc_id: str
    sentence_id: str
    annotation_id: str
    sentence_text: str
    token_count: int
    annotation_status: str
    annotation_note: Optional[str] = None
    verified_by: Optional[str] = None
    verified_at: Optional[datetime] = None
    skipped_at: Optional[datetime] = None
    tokens: list[TokenOut]

    model_config = {"from_attributes": True}


class TokenTagUpdate(BaseModel):
    token_id: int = Field(..., ge=1)
    gold_ner_tag: Optional[str] = None


class AnnotationPayload(BaseModel):
    tokens: list[TokenTagUpdate]
    annotation_note: Optional[str] = Field(default=None, max_length=2000)


class SkipResponse(BaseModel):
    skipped_annotation_id: str
    next_sentence: Optional[SentenceOut] = None
    completed: bool = False
    message: Optional[str] = None


class SkippedSentenceSummary(BaseModel):
    annotation_id: str
    sentence_position: int
    doc_id: str
    sentence_id: str
    sentence_text: str
    token_count: int
    assigned_tag_count: int
    annotation_note: Optional[str] = None
    skipped_at: Optional[datetime] = None
