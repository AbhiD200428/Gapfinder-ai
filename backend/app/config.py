"""Central configuration. Every tunable lives here and can be overridden via .env.

Keeping config in one place means nobody hunts through the codebase for a magic
number, and judges/testers can switch providers without touching code.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
load_dotenv(PROJECT_ROOT / ".env")


def _env(name: str, default: str | None = None) -> str | None:
    value = os.getenv(name)
    return value if value not in (None, "") else default


class Settings:
    # --- Storage -----------------------------------------------------------
    storage_dir: Path = Path(_env("STORAGE_DIR", str(PROJECT_ROOT / "storage"))).resolve()
    uploads_dir: Path = storage_dir / "uploads"
    chroma_dir: Path = storage_dir / "chroma_db"
    db_path: Path = storage_dir / "study_app.db"
    max_upload_mb: int = int(_env("MAX_UPLOAD_MB", "20"))

    # --- Auth --------------------------------------------------------------
    jwt_secret: str = _env("JWT_SECRET", "dev-only-secret-change-me-before-deploying")
    jwt_expiry_hours: int = int(_env("JWT_EXPIRY_HOURS", "72"))
    demo_email: str = "student@demo.com"
    demo_password: str = "demo123"

    # --- AI providers ------------------------------------------------------
    # "auto"  -> Gemini if GEMINI_API_KEY is set, otherwise offline mode
    # "gemini" -> force Gemini (fails loudly if no key)
    # "offline" -> no LLM calls at all; deterministic fallbacks everywhere
    llm_provider: str = (_env("LLM_PROVIDER", "auto") or "auto").lower()
    gemini_api_key: str | None = _env("GEMINI_API_KEY")
    gemini_model: str = _env("GEMINI_MODEL", "gemini-2.5-flash")
    gemini_embedding_model: str = _env("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
    embedding_dim: int = int(_env("EMBEDDING_DIM", "768"))

    # --- Chunking ----------------------------------------------------------
    chunk_size: int = int(_env("CHUNK_SIZE", "700"))
    chunk_overlap: int = int(_env("CHUNK_OVERLAP", "120"))

    # --- Retrieval ---------------------------------------------------------
    retrieval_top_k: int = int(_env("RETRIEVAL_TOP_K", "4"))

    # --- Diagnosis thresholds (from the problem statement) ------------------
    weak_below: float = 0.50
    strong_from: float = 0.80

    # --- CORS --------------------------------------------------------------
    cors_origins: list[str] = (_env("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173") or "").split(",")


settings = Settings()
