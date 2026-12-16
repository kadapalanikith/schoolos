"""Safety checks for the E2E scripts that write accounts straight into a database.

They fail closed: nothing is written unless every check passes. Refusals name the setting that is
wrong, never its value. Run as a script to check the target without writing anything:
    SCHOOLOS_E2E_SEED=1 uv run --no-sync python ../../tests/e2e/seed_guard.py
"""

import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from sqlalchemy.engine import make_url

from app.core.config import Settings, get_settings
from app.core.security import password_problem

ENABLE_FLAG = "SCHOOLOS_E2E_SEED"
PASSWORD_VARIABLE = "SCHOOLOS_E2E_PASSWORD"  # noqa: S105 - a variable's name, not a password
MIN_PASSWORD_LENGTH = 24
LOOPBACK = {"localhost", "127.0.0.1", "::1"}
COMPOSE_PORT = 5442
THROWAWAY_DATABASE = re.compile(r"schoolos_(e2e|test)(_[a-z0-9_]+)?")


class SeedRefusedError(SystemExit):
    """Ends the script with a message on stderr and exit status 1."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"E2E seeding refused: {reason}")


def check_target(settings: Settings) -> None:
    """Only a local development or test database may receive E2E accounts."""
    if "environment" not in settings.model_fields_set:
        raise SeedRefusedError("set SCHOOLOS_ENVIRONMENT explicitly to development or test.")
    if settings.environment not in ("development", "test"):
        raise SeedRefusedError("SCHOOLOS_ENVIRONMENT must be development or test.")
    if settings.sms_provider != "development":
        raise SeedRefusedError("the SMS provider must be the development outbox.")

    url = make_url(str(settings.database_url))
    if url.query:  # ?host= and similar parameters can redirect the connection
        raise SeedRefusedError("the database URL must not have query parameters.")
    if url.host not in LOOPBACK:
        raise SeedRefusedError("the database must be on this machine.")
    local_default = url.database == "schoolos" and (
        url.port == COMPOSE_PORT or settings.environment == "test"
    )
    if not local_default and not THROWAWAY_DATABASE.fullmatch(url.database or ""):
        raise SeedRefusedError("the database is not an approved local or test database.")
    if (settings.redis_url.host or "").strip("[]") not in LOOPBACK or settings.redis_url.query:
        raise SeedRefusedError("Redis must be on this machine, without query parameters.")


def require_safe_target() -> None:
    if os.environ.get(ENABLE_FLAG) != "1":
        raise SeedRefusedError(f"set {ENABLE_FLAG}=1 to allow it.")
    try:
        settings = get_settings()
    except ValueError:
        raise SeedRefusedError("the SCHOOLOS_ settings are not valid.") from None
    check_target(settings)


def require_seed_password() -> str:
    """The run's password, checked together with the target. It is never printed."""
    require_safe_target()
    if sys.stdout.isatty():  # the output has authenticator secrets: for the runner only
        raise SeedRefusedError("run this through the E2E runner, not in a terminal.")
    password = os.environ.get(PASSWORD_VARIABLE, "")
    if len(password) < MIN_PASSWORD_LENGTH or password_problem(password):
        raise SeedRefusedError(f"{PASSWORD_VARIABLE} must be a fresh random password.")
    return password


if __name__ == "__main__":
    require_safe_target()
