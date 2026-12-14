"""Audit trail writers. Callers pass only non-sensitive metadata; a guard strips any key
that looks like a secret (passwords, OTPs, tokens, API keys) before it is stored."""

import uuid
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import is_sensitive_key, request_id_var
from app.db.session import scoped_session
from app.models import AuditEvent, PlatformAuditEvent

Outcome = Literal["success", "denied", "failure"]


@dataclass(frozen=True)
class Actor:
    user_id: uuid.UUID | None
    membership_id: uuid.UUID | None = None
    role: str | None = None
    ip: str | None = None


def clean_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
    if not metadata:
        return {}
    out: dict[str, Any] = {}
    for key, value in metadata.items():
        if is_sensitive_key(key):
            continue
        out[key] = clean_metadata(value) if isinstance(value, dict) else value
    return out


def record_tenant(
    session: AsyncSession,
    *,
    school_id: uuid.UUID,
    actor: Actor,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | str | None = None,
    outcome: Outcome = "success",
    summary: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Add a tenant audit event to the caller's transaction (commits atomically with the change)."""
    session.add(
        AuditEvent(
            school_id=school_id,
            actor_user_id=actor.user_id,
            actor_membership_id=actor.membership_id,
            actor_role=actor.role,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            outcome=outcome,
            ip_address=actor.ip,
            request_id=request_id_var.get(),
            summary=summary,
            metadata_=clean_metadata(metadata),
        )
    )


def record_platform(
    session: AsyncSession,
    *,
    actor: Actor,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | str | None = None,
    school_id: uuid.UUID | None = None,
    outcome: Outcome = "success",
    summary: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    session.add(
        PlatformAuditEvent(
            actor_user_id=actor.user_id,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            school_id=school_id,
            outcome=outcome,
            ip_address=actor.ip,
            request_id=request_id_var.get(),
            summary=summary,
            metadata_=clean_metadata(metadata),
        )
    )


async def record_platform_now(**kwargs: Any) -> None:
    """Write a platform audit event in its own transaction (used for failures and denials,
    which must persist even though the triggering request is rolled back)."""
    async with scoped_session() as session:
        record_platform(session, **kwargs)


async def record_tenant_now(**kwargs: Any) -> None:
    """Write a tenant audit event in its own transaction (for denials and failures, which
    must persist even though the triggering request is rolled back)."""
    async with scoped_session(school_id=kwargs["school_id"]) as session:
        record_tenant(session, **kwargs)
