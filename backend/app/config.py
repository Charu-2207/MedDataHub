"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized configuration for MedDataHub API and worker processes."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "MedDataHub"
    environment: str = "development"
    debug: bool = True
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"

    secret_key: str = "dev-only-change-this-secret-key-to-32-plus-chars"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30

    # Supplied via environment variables (.env); placeholders only in defaults.
    database_url: str = "mysql+pymysql://DB_USER:DB_PASSWORD@localhost:3306/meddatahub?charset=utf8mb4"
    test_database_url: str = (
        "mysql+pymysql://DB_USER:DB_PASSWORD@localhost:3306/meddatahub_test?charset=utf8mb4"
    )

    storage_root: Path = Path("./data_storage")
    max_upload_size_mb: int = 100
    preview_default_rows: int = 25
    preview_max_rows: int = 100

    worker_poll_interval_seconds: float = 2.0
    worker_job_lease_seconds: int = 600

    synthmed_max_rows: int = 25000
    synthmed_max_cols: int = 50
    synthmed_max_epochs: int = 300

    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
