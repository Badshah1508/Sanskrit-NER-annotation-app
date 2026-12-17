from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    email: Mapped[Optional[str]] = mapped_column(String(120), unique=True, nullable=True)
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="annotator")
    assigned_range_start: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    assigned_range_end: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Sentence(Base):
    __tablename__ = "sentences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sentence_position: Mapped[int] = mapped_column(Integer, unique=True, nullable=False, index=True)
    doc_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    sentence_id: Mapped[str] = mapped_column(String(64), nullable=False)
    annotation_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    sentence_text: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    annotation_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", index=True
    )
    annotation_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    verified_by: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    skipped_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    tokens: Mapped[list["Token"]] = relationship(
        "Token",
        back_populates="sentence",
        cascade="all, delete-orphan",
        order_by="Token.token_id",
        lazy="selectin",
    )

    __table_args__ = (
        Index("ix_sentences_pos_status", "sentence_position", "annotation_status"),
    )


class Token(Base):
    __tablename__ = "tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sentence_ref_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("sentences.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    token_id: Mapped[int] = mapped_column(Integer, nullable=False)
    token: Mapped[str] = mapped_column(String(255), nullable=False)
    ner_hint: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    gold_ner_tag: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)

    sentence: Mapped["Sentence"] = relationship("Sentence", back_populates="tokens")

    __table_args__ = (
        UniqueConstraint("sentence_ref_id", "token_id", name="uq_sentence_token_id"),
    )
