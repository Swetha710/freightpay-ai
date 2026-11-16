from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    database_url: str = "sqlite:///./storage/freightpay.db"
    storage_dir: Path = Path("storage")
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.1-flash-lite"
    ai_timeout_seconds: int = 60
    invoice_processing_concurrency: int = Field(default=2, ge=1, le=10)
    max_upload_mb: int = 10
    max_pages: int = 3
    cors_origins: str = "http://localhost:5173"
    access_token: str = ""
    demo_reset_enabled: bool = False
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
