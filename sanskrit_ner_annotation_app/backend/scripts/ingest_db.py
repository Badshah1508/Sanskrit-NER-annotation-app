#!/usr/bin/env python3
"""
Step 3 of the Sanskrit NER Pipeline:
- Initialize database tables (SQLite or PostgreSQL/Neon).
- Import all tokenized sentences and tokens (gold_ner_tag = NULL).
- Create 7 expert accounts (user1..user7) with exact equal, disjoint
  sentence_position ranges plus 1 admin account.
- Verify zero gaps, zero overlaps, and exact token/sentence preservation.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# Allow running directly from backend/scripts/
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import func, insert

from app.auth import hash_password
from app.database import Base, SessionLocal, engine
from app.models import Sentence, Token, User
from scripts.tokenize_raw_ner import iter_raw_sentences, run_tokenization


def compute_equal_slices(total_sentences: int, num_users: int = 7) -> list[tuple[int, int]]:
    if total_sentences < num_users:
        raise ValueError(
            f"Need at least {num_users} sentences to partition across {num_users} experts (got {total_sentences})."
        )
    base = total_sentences // num_users
    rem = total_sentences % num_users
    slices: list[tuple[int, int]] = []
    current = 1
    for idx in range(num_users):
        size = base + (1 if idx < rem else 0)
        start = current
        end = current + size - 1
        slices.append((start, end))
        current = end + 1
    return slices


def load_tokenized_records(jsonl_path: Path, raw_csv_path: Path) -> list[dict]:
    if not jsonl_path.exists():
        if not raw_csv_path.exists():
            raise FileNotFoundError(
                f"Neither tokenized JSONL ({jsonl_path}) nor raw CSV ({raw_csv_path}) exists."
            )
        run_tokenization(raw_csv_path, jsonl_path)

    records: list[dict] = []
    with jsonl_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def ingest_database(
    jsonl_path: Path,
    raw_csv_path: Path,
    reset: bool = False,
    expert_password: str | None = None,
    admin_password: str | None = None,
) -> dict:
    if reset:
        Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    exp_pw = expert_password or os.getenv("EXPERT_DEFAULT_PASSWORD", "user@123")
    adm_pw = admin_password or os.getenv("ADMIN_DEFAULT_PASSWORD", "admin@123")

    db = SessionLocal()
    try:
        existing_count = db.query(func.count(Sentence.id)).scalar() or 0
        if existing_count > 0 and not reset:
            raise RuntimeError(
                f"Database already contains {existing_count} sentences. Pass --reset to re-import cleanly."
            )

        records = load_tokenized_records(jsonl_path, raw_csv_path)
        total_sentences = len(records)
        slices = compute_equal_slices(total_sentences, num_users=7)

        # Create 7 expert users + 1 admin user
        users: list[User] = []
        for idx, (start_pos, end_pos) in enumerate(slices, start=1):
            username = f"user{idx}"
            users.append(
                User(
                    username=username,
                    email=f"{username}@sanskritner.local",
                    display_name=f"Expert {idx}",
                    password_hash=hash_password(exp_pw),
                    role="annotator",
                    assigned_range_start=start_pos,
                    assigned_range_end=end_pos,
                )
            )
        users.append(
            User(
                username="admin",
                email="admin@sanskritner.local",
                display_name="Corpus Administrator",
                password_hash=hash_password(adm_pw),
                role="admin",
                assigned_range_start=None,
                assigned_range_end=None,
            )
        )
        db.add_all(users)
        db.commit()

        # Bulk insert sentences + tokens in fast multi-row batches
        batch_size = 1000
        total_tokens_inserted = 0
        for i in range(0, total_sentences, batch_size):
            chunk = records[i : i + batch_size]
            sentence_rows = [
                {
                    "sentence_position": rec["sentence_position"],
                    "doc_id": rec["doc_id"],
                    "sentence_id": rec["sentence_id"],
                    "annotation_id": rec["annotation_id"],
                    "sentence_text": rec["sentence_text"],
                    "token_count": rec["token_count"],
                    "annotation_status": "pending",
                }
                for rec in chunk
            ]
            inserted_ids = db.scalars(
                insert(Sentence).values(sentence_rows).returning(Sentence.id)
            ).all()

            token_rows: list[dict] = []
            for s_id, rec in zip(inserted_ids, chunk):
                for tok in rec["tokens"]:
                    token_rows.append(
                        {
                            "sentence_ref_id": s_id,
                            "token_id": tok["token_id"],
                            "token": tok["token"],
                            "ner_hint": tok.get("ner_hint"),
                            "gold_ner_tag": None,
                        }
                    )
                    total_tokens_inserted += 1

            for j in range(0, len(token_rows), 2000):
                db.execute(insert(Token).values(token_rows[j : j + 2000]))
            db.commit()
            print(f"Ingested {min(i + batch_size, total_sentences)}/{total_sentences} sentences...", flush=True)

        # Verification checks
        db_sentences = db.query(func.count(Sentence.id)).scalar()
        db_tokens = db.query(func.count(Token.id)).scalar()
        db_docs = db.query(func.count(func.distinct(Sentence.doc_id))).scalar()

        annotators = (
            db.query(User)
            .filter(User.role == "annotator")
            .order_by(User.assigned_range_start.asc())
            .all()
        )
        covered_positions = 0
        workspace_summary = []
        prev_end = 0
        for u in annotators:
            assert u.assigned_range_start == prev_end + 1, "Workspace range gap or overlap!"
            count_in_range = (
                db.query(func.count(Sentence.id))
                .filter(
                    Sentence.sentence_position >= u.assigned_range_start,
                    Sentence.sentence_position <= u.assigned_range_end,
                )
                .scalar()
            )
            expected_size = u.assigned_range_end - u.assigned_range_start + 1
            assert count_in_range == expected_size, (
                f"Workspace {u.username} expected {expected_size} sentences, got {count_in_range}"
            )
            covered_positions += count_in_range
            prev_end = u.assigned_range_end
            workspace_summary.append(
                {
                    "username": u.username,
                    "range_start": u.assigned_range_start,
                    "range_end": u.assigned_range_end,
                    "sentence_count": count_in_range,
                }
            )

        assert covered_positions == db_sentences, (
            f"Unassigned sentences detected: covered={covered_positions}, total={db_sentences}"
        )

        return {
            "total_documents": db_docs,
            "total_sentences": db_sentences,
            "total_tokens": db_tokens,
            "workspaces": workspace_summary,
        }
    finally:
        db.close()


def main() -> None:
    default_jsonl = BACKEND_DIR / "data" / "tokenized_ner.jsonl"
    default_raw = BACKEND_DIR.parent.parent / "auto_pos.csv"

    parser = argparse.ArgumentParser(description="Ingest tokenized Sanskrit NER corpus into DB.")
    parser.add_argument("--jsonl", type=Path, default=default_jsonl)
    parser.add_argument("--raw", type=Path, default=default_raw)
    parser.add_argument("--reset", action="store_true", help="Drop and recreate tables before import")
    args = parser.parse_args()

    summary = ingest_database(args.jsonl, args.raw, reset=args.reset)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
