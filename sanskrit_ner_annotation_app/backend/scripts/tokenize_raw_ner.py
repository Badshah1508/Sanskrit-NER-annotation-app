#!/usr/bin/env python3
"""
Step 1 & 2 of the Sanskrit NER Pipeline:
- Inspect and clean raw Sanskrit news CSV (auto_pos.csv) while preserving doc_id,
  sentence_id, annotation_id, and original sentence order.
- Deterministic Devanagari-aware word tokenization separating punctuation marks
  into standalone tokens (token_id = 1, 2, ...).
- Optional lightweight RegEx hint pre-annotator (ner_hint) for obvious PERCENT,
  MONEY, TIME, and DATE tokens. gold_ner_tag is NEVER populated automatically.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import unicodedata
from pathlib import Path
from typing import Iterator, Optional

# Punctuation & special token regex (ordered by priority)
_TOKEN_PATTERN = re.compile(
    r"""
    https?://[^\s\)\]\}>"']+                                  # URLs
    | [0-9०-९]+(?:[.,][0-9०-९]+)*%                            # Percentages like 98.2%, ९१%
    | [0-9०-९]+:[0-9०-९]{2}(?::[0-9०-९]{2}(?:\.[0-9०-९]+)?)?  # Clock times like 10:30, 3:44.72
    | [0-9०-९]+(?:[.,][0-9०-९]+)+                             # Decimals / formatted numbers
    | ॥|।।|\|\||\.\.\.|…                                      # Multi-char punctuation
    | [।|,;:.?!\(\)\[\]\{\}"'‘’“”«»–—%$₹€£]                   # Standalone punctuation & currency symbols
    | [0-9०-९]+(?:-[0-9०-९]+)*                                # Standalone or hyphenated numbers
    | (?:[^\s।|,;:.?!\(\)\[\]\{\}"'‘’“”«»–—%$₹€£0-9०-९]+)     # Words (Devanagari/Latin/compounds)
    """,
    re.VERBOSE,
)

# Optional assistive RegEx hints (read-only UI badges, never gold tags)
_RE_PERCENT = re.compile(r"^(?:[0-9०-९]+(?:[.,][0-9०-९]+)*%|प्रतिशत\w*)$")
_RE_MONEY_SYMBOL_AMT = re.compile(r"^(?:₹|\$|€|£)$")
_RE_MONEY_WORD = re.compile(
    r"^(?:रुप्यक\w*|रूप्यक\w*|रूप्याक\w*|डॉलर\w*|पौण्ड\w*|यूरो\w*|कोटि-?रूप्य\w*|लक्ष-?रूप्य\w*|USD|INR|EUR|GBP)$",
    re.IGNORECASE,
)
_RE_TIME = re.compile(
    r"^(?:[0-9०-९]{1,2}:[0-9०-९]{2}(?::[0-9०-९]{2}(?:\.[0-9०-९]+)?)?|\S*वादने|\S*वादनात्|\S*वादनतः|\S*वादनपर्यन्तं|\S*वादनादारभ्य|प्रातः|सायं|मध्याह्ने)$"
)
_RE_DATE = re.compile(
    r"^(?:"
    r"(?:19|20)[0-9]{2}|[१२][०-९]{3}"
    r"|(?:जनवरी|फरवरी|मार्च|अप्रैल|मई|जून|जुलाई|अगस्त|सितम्बर|सितंबर|अक्टूबर|अक्तूबर|नवम्बर|नवंबर|दिसम्बर|दिसंबर"
    r"|चैत्र|वैशाख|ज्येष्ठ|आषाढ|श्रावण|भाद्रपद|आश्विन|कार्तिक|मार्गशीर्ष|पौष|माघ|फाल्गुन)\S*"
    r"|[0-9०-९]{1,2}[-/][0-9०-९]{1,2}[-/][0-9०-९]{2,4}"
    r")$"
)

# Strip zero-width space / BOM / soft hyphen, normalize whitespace
_RE_WHITESPACE = re.compile(r"[\s\u00a0]+")
_RE_STRIP_INVISIBLE = re.compile(r"[\ufeff\u200b\u00ad]")


def clean_sentence_text(text: str) -> str:
    """Clean whitespace and encoding anomalies while preserving Devanagari text and ZWJ/ZWNJ."""
    if not text:
        return ""
    cleaned = _RE_STRIP_INVISIBLE.sub("", text)
    cleaned = unicodedata.normalize("NFC", cleaned)
    cleaned = _RE_WHITESPACE.sub(" ", cleaned).strip()
    return cleaned


def infer_ner_hint(token: str) -> Optional[str]:
    """
    Lightweight optional RegEx pre-annotator for assistive UI hints ONLY.
    Returns one of PERCENT, MONEY, TIME, DATE, or None.
    """
    if not token:
        return None
    if _RE_PERCENT.match(token):
        return "PERCENT"
    if _RE_MONEY_SYMBOL_AMT.match(token) or _RE_MONEY_WORD.match(token):
        return "MONEY"
    if _RE_TIME.match(token):
        return "TIME"
    if _RE_DATE.match(token):
        return "DATE"
    return None


def tokenize_sentence(text: str) -> list[dict]:
    """
    Deterministically tokenize a cleaned Sanskrit sentence into ordered tokens
    with 1-based token_id and optional ner_hint.
    """
    cleaned = clean_sentence_text(text)
    if not cleaned:
        return []

    raw_tokens = _TOKEN_PATTERN.findall(cleaned)
    tokens: list[dict] = []
    idx = 1
    for tok in raw_tokens:
        tok = tok.strip()
        if not tok:
            continue
        # Strip stray leading/trailing hyphens if attached to non-numeric punctuation residue,
        # while keeping compound words like भारत-चीन-रशिय intact.
        if tok != "-" and (tok.startswith("-") or tok.endswith("-")):
            # Split leading/trailing hyphen only if it's purely a boundary dash
            lead = tok.startswith("-")
            trail = tok.endswith("-")
            core = tok.strip("-")
            if core:
                if lead:
                    tokens.append({"token_id": idx, "token": "-", "ner_hint": None})
                    idx += 1
                tokens.append({"token_id": idx, "token": core, "ner_hint": infer_ner_hint(core)})
                idx += 1
                if trail:
                    tokens.append({"token_id": idx, "token": "-", "ner_hint": None})
                    idx += 1
                continue
        tokens.append(
            {
                "token_id": idx,
                "token": tok,
                "ner_hint": infer_ner_hint(tok),
            }
        )
        idx += 1
    return tokens


def iter_raw_sentences(raw_csv_path: Path) -> Iterator[dict]:
    """
    Stream unique sentences in exact original file order from raw auto_pos.csv.
    Preserves doc_id, sentence_id, annotation_id, and assigns 1-based sentence_position.
    """
    seen_annotations: set[str] = set()
    position = 0

    with raw_csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        required_cols = {"doc_id", "sentence_id", "sentence_text"}
        if not reader.fieldnames or not required_cols.issubset(set(reader.fieldnames)):
            raise ValueError(
                f"Raw CSV missing required columns {required_cols}. Found: {reader.fieldnames}"
            )

        for row in reader:
            doc_id = str(row["doc_id"]).strip()
            sentence_id = str(row["sentence_id"]).strip()
            annotation_id = str(row.get("annotation_id") or f"{doc_id}_{sentence_id}").strip()
            if not annotation_id:
                annotation_id = f"{doc_id}_{sentence_id}"

            if annotation_id in seen_annotations:
                continue
            seen_annotations.add(annotation_id)

            sentence_text = clean_sentence_text(row["sentence_text"])
            if not sentence_text:
                continue

            tokens = tokenize_sentence(sentence_text)
            if not tokens:
                continue

            position += 1
            yield {
                "sentence_position": position,
                "doc_id": doc_id,
                "sentence_id": sentence_id,
                "annotation_id": annotation_id,
                "sentence_text": sentence_text,
                "token_count": len(tokens),
                "tokens": tokens,
            }


def run_tokenization(raw_csv_path: Path, output_jsonl_path: Path) -> dict:
    """Tokenize all sentences from raw_csv_path and write JSONL to output_jsonl_path."""
    output_jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    doc_ids: set[str] = set()
    sentence_count = 0
    token_count = 0
    hint_counts: dict[str, int] = {}

    with output_jsonl_path.open("w", encoding="utf-8") as out_f:
        for record in iter_raw_sentences(raw_csv_path):
            doc_ids.add(record["doc_id"])
            sentence_count += 1
            token_count += record["token_count"]
            for tok in record["tokens"]:
                if tok["ner_hint"]:
                    hint_counts[tok["ner_hint"]] = hint_counts.get(tok["ner_hint"], 0) + 1
            out_f.write(json.dumps(record, ensure_ascii=False) + "\n")

    return {
        "raw_file": str(raw_csv_path),
        "output_file": str(output_jsonl_path),
        "total_documents": len(doc_ids),
        "total_sentences": sentence_count,
        "total_tokens": token_count,
        "hint_counts": hint_counts,
    }


def main() -> None:
    default_raw = Path(__file__).resolve().parents[3] / "auto_pos.csv"
    default_out = Path(__file__).resolve().parents[1] / "data" / "tokenized_ner.jsonl"

    parser = argparse.ArgumentParser(description="Tokenize raw Sanskrit NER corpus.")
    parser.add_argument("--input", type=Path, default=default_raw, help="Path to raw CSV file")
    parser.add_argument("--output", type=Path, default=default_out, help="Path to output JSONL")
    args = parser.parse_args()

    summary = run_tokenization(args.input, args.output)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
