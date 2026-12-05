"""Application configuration.

All values can be overridden with environment variables or a local ``.env``
file (see ``.env.example``). The same settings object is shared by the API,
the database layer and the ML services.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "SmartReceipt AI"
    environment: str = "development"

    # Storage -----------------------------------------------------------------
    database_url: str = "sqlite:///./data/smartreceipt.db"
    data_dir: Path = Path("./data")
    max_upload_mb: int = 10

    # ML ----------------------------------------------------------------------
    ocr_backend: str = "auto"  # auto | paddle | mock
    ocr_lang: str = "ru"
    categorizer_backend: str = "auto"  # auto | keyword | sentence-transformer
    categorizer_threshold: float = 0.35

    # Web ---------------------------------------------------------------------
    cors_origins: str = "*"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def allowed_origins(self) -> list[str]:
        raw = self.cors_origins.strip()
        if raw == "*":
            return ["*"]
        return [item.strip() for item in raw.split(",") if item.strip()]

    def ensure_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.uploads_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
