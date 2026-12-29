"""Runtime settings, read from environment variables (and a local .env file if present)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", override=False)


def _flag(name: str, default: str) -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    provider: str            # groq | gemini | offline
    groq_model: str
    gemini_model: str
    llm_rps: float           # client-side rate limit (requests per second)
    llm_fallback: bool       # fall back to rule-based parsing if the LLM keeps failing
    postgres_url: str
    mongo_url: str
    mongo_db: str
    db_fallback: bool        # use SQLite / in-memory Mongo if the real DBs are unreachable


def get_settings(**overrides) -> Settings:
    """Build settings from env. Keyword overrides win (used by the CLI and tests)."""
    s = dict(
        provider=os.getenv("LLM_PROVIDER", "offline").strip().lower(),
        groq_model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        llm_rps=float(os.getenv("LLM_RPS", "0.5")),
        llm_fallback=_flag("LLM_FALLBACK", "1"),
        postgres_url=os.getenv("POSTGRES_URL", "postgresql+psycopg://shramii:shramii@127.0.0.1:5432/shramii"),
        mongo_url=os.getenv("MONGO_URL", "mongodb://127.0.0.1:27017"),
        mongo_db=os.getenv("MONGO_DB", "shramii"),
        db_fallback=_flag("DB_FALLBACK", "1"),
    )
    s.update({k: v for k, v in overrides.items() if v is not None})
    return Settings(**s)
