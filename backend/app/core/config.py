"""Application settings loaded from environment variables (never hardcoded).

Only the project URL and the public anon key are read. No secret keys.
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_name: str = "Typesetting Quality Analyzer"
    cors_origins: str = "http://localhost:5173"

    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_source_bucket: str = "source-documents"
    supabase_report_bucket: str = "reports"

    max_docx_size_mb: int = 50
    max_pdf_size_mb: int = 100
    job_retention_days: int = 7
    tmp_dir: Path = BACKEND_DIR / "tmp"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def max_docx_bytes(self) -> int:
        return self.max_docx_size_mb * 1024 * 1024

    @property
    def max_pdf_bytes(self) -> int:
        return self.max_pdf_size_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
