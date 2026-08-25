"""Application configuration loaded from environment / backend/.env.

Secrets never live in code; the API key stays on the backend only.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

# Load backend/.env when present (never committed to Git).
load_dotenv(Path(__file__).resolve().parents[2] / ".env")

import os  # noqa: E402


def _get_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


class Settings:
    def __init__(self) -> None:
        self.openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
        self.openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        self.llm_provider: str = os.getenv("LLM_PROVIDER", "mock").lower()

        self.gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
        self.gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-flash-latest")

        self.embedding_provider: str = os.getenv("EMBEDDING_PROVIDER", "mock").lower()

        self.embedding_model: str = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
        self.embedding_dimensions: int = _get_int("EMBEDDING_DIMENSIONS", 1536)

        self.retrieval_top_k: int = _get_int("RETRIEVAL_TOP_K", 5)
        self.retrieval_candidates: int = _get_int("RETRIEVAL_CANDIDATES", 25)
        self.chunk_size_lines: int = _get_int("CHUNK_SIZE_LINES", 80)
        self.chunk_overlap_lines: int = _get_int("CHUNK_OVERLAP_LINES", 10)
        self.repo_max_files: int = _get_int("REPO_MAX_FILES", 2000)

        self.database_url: str = os.getenv(
            "DATABASE_URL",
            # Default matches docker-compose.yml (host port 5433).
            "postgresql+psycopg://nexus:nexus_dev_password@localhost:5433/nexus_dev_ai",
        )

        cors_raw = os.getenv("CORS_ORIGINS", "http://localhost:5173")
        self.cors_origins: list[str] = [o.strip() for o in cors_raw.split(",") if o.strip()]

        self.log_level: str = os.getenv("LOG_LEVEL", "INFO")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
