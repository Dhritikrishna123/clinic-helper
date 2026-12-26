from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    environment: Literal["development", "test", "staging", "production"] = "development"
    app_name: str = "clinic-management-api"
    log_level: str = "INFO"

    database_url: str = Field(
        default="postgresql+psycopg://clinic_app:local_dev_only@127.0.0.1:5432/clinic_dev"
    )
    test_database_url: str | None = None
    migration_database_url: str | None = None

    public_origin: str = "http://localhost:3000"
    oidc_issuer: str = ""
    oidc_client_id: str = ""
    oidc_client_secret: str = Field(default="", repr=False)
    platform_issuer: str = ""
    platform_client_id: str = ""
    platform_client_secret: str = Field(default="", repr=False)

    cors_allowed_origins: str = "http://localhost:3000"

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def allowed_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
