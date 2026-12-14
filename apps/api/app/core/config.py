"""Environment-based configuration. All settings are prefixed SCHOOLOS_."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, PostgresDsn, RedisDsn, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SCHOOLOS_", env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    environment: Literal["development", "test", "staging", "production"] = "development"
    service_name: str = "schoolos-api"
    log_level: str = "INFO"

    # Application role: must NOT own tables, so PostgreSQL RLS is enforced.
    database_url: PostgresDsn = Field(
        default=PostgresDsn(
            "postgresql+asyncpg://schoolos_app:schoolos_app_dev@localhost:5442/schoolos"
        )
    )
    # Owner role used only by Alembic.
    migration_database_url: PostgresDsn | None = None
    redis_url: RedisDsn = Field(default=RedisDsn("redis://localhost:6389/0"))

    cors_origins: list[str] = Field(default_factory=list)
    db_pool_size: int = 10
    db_statement_timeout_ms: int = 15_000

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @model_validator(mode="after")
    def _no_dev_credentials_in_production(self) -> "Settings":
        if self.is_production:
            for url in (str(self.database_url), str(self.migration_database_url or "")):
                if "_dev@" in url:
                    raise ValueError(
                        "Development database credentials are not allowed in production."
                    )
            if any(o == "*" for o in self.cors_origins):
                raise ValueError("Wildcard CORS is not allowed in production.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
