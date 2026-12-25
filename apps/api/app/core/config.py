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
    db_pool_size: int = 20
    db_max_overflow: int = 20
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
    email_provider: Literal["development", "disabled", "ses"] = "development"
    ses_region: str = "ap-south-1"
    ses_access_key_id: str | None = None
    ses_secret_access_key: SecretStr | None = None
    ses_from_address: str | None = None  # an identity verified in SES
    ses_configuration_set: str | None = None
    ses_sns_topic_arn: str | None = None  # delivery and bounce events are accepted only from it

    # Also email academic notices (new assignment, results, …) to people with an email address.
    # Off by default: in-app notices always work without it.
    academic_emails: bool = False

    # --- WhatsApp Business Platform (Meta Cloud API) --------------------------------------
    whatsapp_provider: Literal["development", "disabled", "cloud"] = "development"
    whatsapp_api_version: str = Field(default="v24.0", pattern=r"^v\d{2}\.\d$")
    whatsapp_phone_number_id: str | None = Field(default=None, pattern=r"^\d{5,20}$")
    whatsapp_access_token: SecretStr | None = None
    whatsapp_app_secret: SecretStr | None = None
    whatsapp_verify_token: SecretStr | None = None
    # template_key -> {"name": approved template name, "language": "en"}
    whatsapp_templates: dict[str, dict[str, str]] = Field(default_factory=dict)
    whatsapp_hourly_budget: int = Field(default=500, ge=1)
    whatsapp_daily_budget: int = Field(default=3000, ge=1)
    # School notices by SMS get their own, smaller budget, so they can never use up the messages
    # that sign-in codes need.
    sms_notice_hourly_budget: int = Field(default=200, ge=1)
    sms_notice_daily_budget: int = Field(default=1000, ge=1)
    # MSG91 doesn't sign delivery reports: it sends this value in the X-SchoolOS-Webhook header.
    msg91_webhook_secret: SecretStr | None = None

    # --- Online payments --------------------------------------------------------------------
    # Schools connect their own gateway account. Test credentials only, unless this is set after
    # the provider has approved the account and the checks in docs/finance are done.
    payments_live_enabled: bool = False
    razorpay_base_url: str = "https://api.razorpay.com"
    # Public address of this API, shown to admins as the webhook URL to register.
    public_api_url: str = "http://localhost:8000"

    # --- M5: Secure attachment object storage & malware scanning ----------------------------
    storage_backend: Literal["local_encrypted", "s3"] = "local_encrypted"
    storage_local_dir: str = ".schoolos_objects"
    storage_s3_bucket: str | None = None
    storage_s3_region: str = "ap-south-1"
    storage_s3_endpoint: str | None = None
    storage_s3_access_key_id: str | None = None
    storage_s3_secret_access_key: SecretStr | None = None
    storage_kms_key_id: str | None = None
    storage_download_url_ttl_seconds: int = Field(default=300, ge=30, le=3600)

    malware_scanner: Literal["signature", "clamav"] = "signature"
    clamav_host: str = "127.0.0.1"
    clamav_port: int = Field(default=3310, ge=1, le=65535)
    clamav_timeout_seconds: float = 10.0

    # --- M5: Security hardening & observability ---------------------------------------------
    breached_password_check: bool = False
    reauth_window_minutes: int = Field(default=15, ge=1, le=120)
    metrics_token: SecretStr | None = None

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
            ("SCHOOLOS_RAZORPAY_BASE_URL", self.razorpay_base_url),
            ("SCHOOLOS_PUBLIC_API_URL", self.public_api_url),
            *(("SCHOOLOS_CORS_ORIGINS", o) for o in self.cors_origins if o != "*"),
        ):
            if not value.startswith("https://"):
                raise ValueError(f"{name} must use https:// in production.")

    def _require_complete_providers(self) -> None:
        if self.payments_live_enabled and self.environment != "production":
            raise ValueError("Live payments can only be enabled in production.")
        needed = {
            "ses": ("ses_access_key_id", "ses_secret_access_key", "ses_from_address"),
            "cloud": (
                "whatsapp_phone_number_id",
                "whatsapp_access_token",
                "whatsapp_app_secret",
                "whatsapp_verify_token",
            ),
        }
        for provider in (self.email_provider, self.whatsapp_provider):
            for name in needed.get(provider, ()):
                if not getattr(self, name):
                    raise ValueError(f"SCHOOLOS_{name.upper()} is required for this provider.")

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
            if self.whatsapp_provider == "development":
                raise ValueError("The development WhatsApp provider cannot be used in production.")
            if not self.cookie_secure:
                raise ValueError("Session cookies must be Secure in production.")
            self._require_encrypted_connections()
        self._require_complete_providers()
        if self.sms_provider == "msg91":
            if not self.msg91_auth_key or not self.msg91_auth_key.get_secret_value():
                raise ValueError("SCHOOLOS_MSG91_AUTH_KEY is required when sms_provider=msg91.")
            if "parent_login_otp" not in self.msg91_templates:
                raise ValueError(
                    "SCHOOLOS_MSG91_TEMPLATES must map 'parent_login_otp' to a template ID."
                )
            if self.environment in ("production", "staging") and not (
                self.msg91_sender_id and self.msg91_sender_id.strip()
            ):
                raise ValueError(
                    "SCHOOLOS_MSG91_SENDER_ID is required when sms_provider=msg91 in production."
                )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
