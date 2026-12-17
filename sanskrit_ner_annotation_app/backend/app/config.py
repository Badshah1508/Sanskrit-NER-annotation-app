from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic_settings import BaseSettings, SettingsConfigDict

APP_DIR = Path(__file__).resolve().parent
BACKEND_DIR = APP_DIR.parent
DEFAULT_DB_PATH = BACKEND_DIR / "data" / "sanskrit_ner.db"


def _normalize_database_url(raw_url: str) -> str:
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://") and "+psycopg" not in url:
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def load_ner_tags() -> list[dict[str, Any]]:
    candidates = [
        APP_DIR / "ner_tags.json",
        BACKEND_DIR.parent / "shared" / "ner_tags.json",
    ]
    for path in candidates:
        if path.exists():
            with path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list) and len(data) == 10:
                return data
    raise RuntimeError("Approved NER tag definition file (ner_tags.json) not found or invalid.")


NER_TAGS: list[dict[str, Any]] = load_ner_tags()
APPROVED_NER_TAGS: tuple[str, ...] = tuple(item["tag"] for item in NER_TAGS)
APPROVED_NER_TAG_SET: frozenset[str] = frozenset(APPROVED_NER_TAGS)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Sanskrit NER Annotation & Verification Portal"
    DATABASE_URL: str = f"sqlite:///{DEFAULT_DB_PATH}"
    JWT_SECRET_KEY: str = "dev-sanskrit-ner-change-me-in-production-32chars"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 720
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def normalized_database_url(self) -> str:
        return _normalize_database_url(self.DATABASE_URL)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
