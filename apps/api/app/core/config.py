"""Environment-based configuration. All settings are prefixed SCHOOLOS_.

Every secret has a development default that production refuses (see validator).
"""

import ipaddress
import re
from functools import lru_cache
from typing import Literal

from pydantic import Field, PostgresDsn, RedisDsn, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Development placeholder only: the production validator refuses it.
DEV_SECRET = "dev-insecure-secret-key-change-me-0000000000000000"  # noqa: S105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SCHOOLOS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,  # a startup error must not print passwords and keys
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

    # --- Secrets -----------------------------------------------------------------------
    # Root secret. Purpose-specific keys (token hashing, OTP MACs, CSRF, MFA encryption)
    # are derived from it with HMAC-based key derivation. >= 32 characters in production.
    secret_key: SecretStr = SecretStr(DEV_SECRET)

    # --- Public URLs (used to build activation / reset links) -------------------------
    web_app_url: str = "http://localhost:3200"

    # --- Sessions ------------------------------------------------------------------------
    cookie_secure: bool = True
    cookie_domain: str | None = None
    web_session_idle_minutes: int = 120
    web_session_absolute_hours: int = 12
    mobile_session_idle_days: int = 30
    mobile_session_absolute_days: int = 90
    mobile_access_token_minutes: int = 15

    # --- Proxies (client IP for rate limiting / audit) ------------------------------------
    # Only X-Forwarded-For hops added by these addresses or CIDR ranges are trusted. Behind a
    # load balancer use its subnets (its own addresses change), never a range users can be in.
    trusted_proxies: list[str] = Field(default_factory=lambda: ["127.0.0.1", "::1"])

    # --- SMS ---------------------------------------------------------------------------
    sms_provider: Literal["development", "msg91"] = "development"
    msg91_auth_key: SecretStr | None = None
    msg91_base_url: str = "https://control.msg91.com"
    msg91_sender_id: str | None = None
    # template_key -> MSG91 SMS template ID (the DLT-mapped template in the MSG91 panel).
    msg91_templates: dict[str, str] = Field(default_factory=dict)
    msg91_timeout_seconds: float = 8.0
    # Spend protection for every SMS (app/integrations/sms/guard.py).
    sms_allowed_country_codes: list[str] = Field(default_factory=lambda: ["91"])
    sms_hourly_budget: int = Field(default=500, ge=1)
    sms_daily_budget: int = Field(default=3000, ge=1)

    # --- Email -------------------------------------------------------------------------
    # "development": messages go to a Redis outbox; "disabled": nothing is sent and
    # flows fall back to one-time links shown to an authorised administrator.
    email_provider: Literal["development", "disabled"] = "development"

    # Also email academic notices (new assignment, results, …) to people with an email address.
    # Off by default: in-app notices always work without it.
    academic_emails: bool = False

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def dev_tools_enabled(self) -> bool:
        """Development outboxes and their read endpoints exist only here."""
        return self.environment in ("development", "test")

    def _require_encrypted_connections(self) -> None:
        """Children's data and session state must not cross a network in clear text."""
        local = {"localhost", "127.0.0.1", "[::1]"}
        for url in (self.database_url, self.migration_database_url):
            if url is None or all(h["host"] in local for h in url.hosts()):
                continue
            if not re.search(r"[?&]ssl=(require|verify-ca|verify-full)\b", str(url)):
                raise ValueError("Remote PostgreSQL connections need ?ssl=require or stricter.")
        if self.redis_url.scheme != "rediss" and self.redis_url.host not in local:
            raise ValueError("Remote Redis connections must use rediss:// (TLS).")
        for name, value in (
            ("SCHOOLOS_WEB_APP_URL", self.web_app_url),
            ("SCHOOLOS_MSG91_BASE_URL", self.msg91_base_url),
            *(("SCHOOLOS_CORS_ORIGINS", o) for o in self.cors_origins if o != "*"),
        ):
            if not value.startswith("https://"):
                raise ValueError(f"{name} must use https:// in production.")

    @model_validator(mode="after")
    def _production_safety(self) -> "Settings":
        networks = [ipaddress.ip_network(p) for p in self.trusted_proxies]
        if self.environment in ("production", "staging"):
            if any(n.prefixlen < 8 for n in networks):
                raise ValueError("SCHOOLOS_TRUSTED_PROXIES must not trust the whole internet.")
            for url in (str(self.database_url), str(self.migration_database_url or "")):
                if "_dev@" in url:
                    raise ValueError(
                        "Development database credentials are not allowed in production."
                    )
            if any(o == "*" for o in self.cors_origins):
                raise ValueError("Wildcard CORS is not allowed in production.")
            secret = self.secret_key.get_secret_value()
            if secret == DEV_SECRET or len(secret) < 32:
                raise ValueError(
                    "SCHOOLOS_SECRET_KEY must be a unique value of at least 32 characters."
                )
            if self.sms_provider == "development":
                raise ValueError("The development SMS provider cannot be used in production.")
            if self.email_provider == "development":
                raise ValueError("The development email provider cannot be used in production.")
            if not self.cookie_secure:
                raise ValueError("Session cookies must be Secure in production.")
            self._require_encrypted_connections()
        if self.sms_provider == "msg91":
            if not self.msg91_auth_key or not self.msg91_auth_key.get_secret_value():
                raise ValueError("SCHOOLOS_MSG91_AUTH_KEY is required when sms_provider=msg91.")
            if "parent_login_otp" not in self.msg91_templates:
                raise ValueError(
                    "SCHOOLOS_MSG91_TEMPLATES must map 'parent_login_otp' to a template ID."
                )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
