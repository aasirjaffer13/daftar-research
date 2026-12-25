"""Application configuration (environment-driven, no hardcoded secrets)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    """All runtime settings. Every field can be overridden with a DAFTAR_* env var."""

    model_config = SettingsConfigDict(
        env_prefix="DAFTAR_",
        env_file=(str(REPO_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    app_name: str = "DAFTAR"
    env: str = "development"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:3000"
    api_prefix: str = "/api/v1"

    # Storage
    data_dir: Path = Field(default_factory=lambda: BACKEND_DIR / "data")
    database_url: str = Field(
        default_factory=lambda: f"sqlite:///{(BACKEND_DIR / 'data' / 'daftar.db').as_posix()}"
    )
    experiments_dir: Path = Field(default_factory=lambda: REPO_ROOT / "experiments")

    # Uploads / parsing
    max_upload_mb: float = 25.0
    max_pdf_pages: int = 80
    max_import_batch: int = 20

    # Embeddings
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_device: str = "auto"  # auto | cuda | cpu
    embedding_backend: str = "auto"  # auto | sentence_transformers | hash
    embedding_batch_size: int = 16
    embedding_max_seq_length: int = 384

    # Reranker
    enable_reranker: bool = False
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    rerank_top_n: int = 20

    # Metadata APIs
    crossref_mailto: str = ""
    openalex_mailto: str = ""
    s2_api_key: str = ""
    unpaywall_email: str = ""
    oa_pdf_download: bool = False
    http_timeout_seconds: float = 12.0

    # LLM (optional)
    llm_provider: str = "none"  # none | openai_compatible | ollama
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout_seconds: float = 60.0

    # One-off library import (POST /admin/seed). Empty disables the route.
    seed_token: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def max_upload_bytes(self) -> int:
        return int(self.max_upload_mb * 1024 * 1024)

    @property
    def llm_enabled(self) -> bool:
        if self.llm_provider == "none":
            return False
        if self.llm_provider == "ollama":
            return bool(self.llm_model)
        return bool(self.llm_api_key and self.llm_model)

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.upload_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
