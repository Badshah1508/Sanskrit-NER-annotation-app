# Sanskrit NER Annotation & Verification Portal

Standalone full-stack **Named Entity Recognition (NER)** annotation and verification platform for Sanskrit news-domain sentences, built with **React + Vite**, **FastAPI + SQLAlchemy**, and **PostgreSQL (Neon) / SQLite**.

- **Live Portal (Vercel):** https://sanskrit-ner-annotation-app.vercel.app
- **Backend API (Render):** https://sanskrit-ner-annotation-app.onrender.com

---

## Architecture & NLP Pipeline

1. **Raw Corpus Cleaning & Tokenization (`sanskrit_ner_annotation_app/backend/scripts/tokenize_raw_ner.py`):**
   - Processes `auto_pos.csv` (`3,597` documents, `7,000` unique sentences) while preserving `doc_id`, `sentence_id`, `annotation_id`, and sentence order.
   - Normalizes Unicode (`NFC`) and whitespace, and deterministically splits Devanagari sentences into `81,837` ordered tokens (`token_id = 1..M`) with punctuation (`।`, `॥`, `,`, `;`, `:`, `.`, `?`, `!`, quotes, parentheses) separated into standalone tokens.
   - Generates optional read-only `ner_hint` RegEx badges (`DATE`, `TIME`, `MONEY`, `PERCENT`) while leaving `gold_ner_tag` empty (`NULL`) for mandatory expert annotation.
2. **Database Ingestion & 7-Expert Partitioning (`sanskrit_ner_annotation_app/backend/scripts/ingest_db.py`):**
   - Imports all `7,000` sentences and `81,837` tokens into SQLite (local dev) or PostgreSQL / Neon (production).
   - Assigns equal, disjoint `sentence_position` ranges across `7` isolated expert workspaces (`user1`: `1–1000` through `user7`: `6001–7000`, `1,000` sentences each) plus `1` `admin` account.
3. **Annotation & Verification Portal:**
   - **Strict Workspace Isolation:** Every queue, stats, draft, skip, resume, and verify query enforces server-side SQL range filtering (`assigned_range_start <= sentence_position <= assigned_range_end`) and rejects cross-workspace requests with HTTP `403`.
   - **Atomic Verification:** `POST /api/annotations/{annotation_id}/verify` validates every token has an approved tag in a single transaction, rolling back completely on missing or invalid tags.
   - **Usability & Queue Management:** `Noto Sans Devanagari` typography, color-coded tag badges, **`⚡ Fill Unassigned as O`** (with manual review before verification), **`💾 Save Draft`**, **`⏭ Skip Sentence`**, and **`⏭ Skipped Queue`** modal with **`▶ Resume`**.
   - **Admin-Only Gold Export:** Exports verified sentences as UTF-8 BOM CSV (`/api/export/verified.csv`) and CoNLL (`/api/export/verified.conll`) using `selectinload(Sentence.tokens)`.

---

## Approved Sanskrit NER Tag Inventory (10 Tags)

| Tag | Full Name | Description |
|---|---|---|
| `PER` | Person | Names of individuals, politicians, authors, deities, historical figures |
| `ORG` | Organization | Institutions, companies, ministries, committees, universities, parties |
| `LOC` | Location | Non-GPE geographical locations (rivers, mountains, regions, landmarks) |
| `GPE` | Geopolitical Entity | Countries, states, cities, districts, capitals |
| `DATE` | Date | Calendar dates, years, months, days, eras, tithis |
| `TIME` | Time | Clock times, parts of day, durations |
| `EVENT` | Event | Named events, festivals, summits, wars, conferences, sports events |
| `MONEY` | Monetary Value | Currency amounts, budgets, prices, financial figures |
| `PERCENT` | Percentage | Percentage values and ratios |
| `O` | Non-entity | Any word or punctuation token that is not a named entity |

---

## Repository Structure

```text
.
├── README.md
├── auto_pos.csv
└── sanskrit_ner_annotation_app/
    ├── .env.example
    ├── render.yaml
    ├── vercel.json
    ├── start_public_portal.sh
    ├── shared/ner_tags.json
    ├── backend/
    │   ├── requirements.txt
    │   ├── app/
    │   │   ├── main.py, config.py, database.py, models.py, schemas.py, auth.py
    │   │   └── routers/ (auth.py, dataset.py, annotations.py, export.py)
    │   ├── scripts/ (tokenize_raw_ner.py, ingest_db.py)
    │   └── tests/test_ner_portal.py
    └── frontend/
        ├── package.json, vite.config.js, vercel.json
        └── src/ (App.jsx, api/client.js, config/nerTags.js, components/)
```

---

## Local Development Setup

### 1. Backend (FastAPI + SQLite / PostgreSQL)
```bash
cd sanskrit_ner_annotation_app/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Tokenize raw corpus & ingest into local SQLite (or set DATABASE_URL for PostgreSQL)
python scripts/tokenize_raw_ner.py
EXPERT_DEFAULT_PASSWORD="your-expert-password" ADMIN_DEFAULT_PASSWORD="your-admin-password" \
  python scripts/ingest_db.py --reset

uvicorn app.main:app --reload --port 8000
```

### 2. Frontend (React + Vite)
```bash
cd sanskrit_ner_annotation_app/frontend
npm install
npm run dev
```

### 3. Run Automated Tests & Production Build
```bash
# Backend unit & API tests
cd sanskrit_ner_annotation_app/backend
.venv/bin/python -m unittest discover -s tests -v

# Frontend production build check
cd ../frontend
npm run build
```

---

## Production Deployment

- **Database (Neon PostgreSQL):** Provision a Neon database and run `scripts/ingest_db.py --reset` with `DATABASE_URL` set to your Neon URI.
- **Backend (Render):** Deployed via `sanskrit_ner_annotation_app/render.yaml` (`rootDir: sanskrit_ner_annotation_app/backend`) with `DATABASE_URL`, `JWT_SECRET_KEY`, and `CORS_ORIGINS=https://sanskrit-ner-annotation-app.vercel.app`.
- **Frontend (Vercel):** Deployed with root directory `sanskrit_ner_annotation_app/frontend` and `VITE_API_BASE_URL=https://sanskrit-ner-annotation-app.onrender.com`.
