# Sanskrit NER Annotation & Verification Portal

Standalone full-stack Named Entity Recognition (NER) annotation and verification platform for Sanskrit news-domain sentences, built with **FastAPI + SQLAlchemy** (SQLite dev / PostgreSQL Neon prod) and **React + Vite**.

## Pipeline Overview

1. **Tokenization & RegEx Hinting (`backend/scripts/tokenize_raw_ner.py`):**
   - Inspects and cleans `../../auto_pos.csv` (7,000 unique sentences across 3,597 documents).
   - Splits Devanagari text deterministically into ordered tokens (`token_id = 1..M`), separating punctuation (`।`, `॥`, `,`, `;`, `:`, `.`, `?`, `!`, quotes, parentheses) into standalone tokens.
   - Assigns global `sentence_position` (`1..7000`) and optional read-only `ner_hint` (`PERCENT`, `MONEY`, `TIME`, `DATE`). `gold_ner_tag` stays `NULL` until verified by an expert.
2. **Database Ingestion (`backend/scripts/ingest_db.py`):**
   - Imports all sentences and tokens into SQLite or PostgreSQL.
   - Creates `user1`–`user7` with equal, disjoint `sentence_position` ranges (`1–1000`, `1001–2000`, ..., `6001–7000`) plus `admin`.

## Approved NER Tags (10)

`PER`, `ORG`, `LOC`, `GPE`, `DATE`, `TIME`, `EVENT`, `MONEY`, `PERCENT`, `O`

## Local Setup

### Backend
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/tokenize_raw_ner.py
python scripts/ingest_db.py --reset
uvicorn app.main:app --reload --port 8000
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```

### Tests
```bash
cd backend
.venv/bin/python -m unittest discover -s tests -v
```
