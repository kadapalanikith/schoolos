"""Every module that handles background jobs. Importing them registers their handlers."""

from app.services import announcements, checkout, fee_notices, notices, outbound, reminders
from app.services.jobs import HANDLERS

MODULES = (announcements, checkout, fee_notices, notices, outbound, reminders)


def register() -> int:
    """The worker, and tests that run jobs, call this first."""
    return len(HANDLERS)
