"""Invitation issue/resend. Tokens are single-use and stored only as hashes.

Delivery: by email when the user has an address and an email channel is configured.
Otherwise the one-time activation link is returned once to the authorised administrator,
who hands it over (P1 has no production email provider yet; see TECHNICAL_DECISIONS TD-025).
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import new_token, token_hash
from app.integrations import email as email_delivery
from app.models import Invitation

INVITATION_TTL = timedelta(days=7)


@dataclass(frozen=True)
class IssuedInvitation:
    invitation_id: uuid.UUID
    token: str
    expires_at: datetime

    @property
    def url(self) -> str:
        # Fragment, not query: never sent to servers or written to access logs.
        return f"{get_settings().web_app_url}/invite#token={self.token}"


async def issue(
    db: AsyncSession,
    *,
    school_id: uuid.UUID,
    membership_id: uuid.UUID,
    user_id: uuid.UUID,
    role: str,
    created_by: uuid.UUID | None,
    sent_count: int = 1,
) -> IssuedInvitation:
    """Supersede any open invitation for the membership, then create a new one."""
    now = datetime.now(UTC)
    await db.execute(
        update(Invitation)
        .where(
            Invitation.membership_id == membership_id,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
            Invitation.superseded_at.is_(None),
        )
        .values(superseded_at=now)
    )
    token = new_token()
    inv = Invitation(
        school_id=school_id,
        membership_id=membership_id,
        user_id=user_id,
        role=role,
        token_hash=token_hash(token),
        expires_at=now + INVITATION_TTL,
        created_by=created_by,
        sent_count=sent_count,
    )
    db.add(inv)
    await db.flush()
    return IssuedInvitation(inv.id, token, inv.expires_at)


async def deliver(
    issued: IssuedInvitation,
    *,
    email: str | None,
    full_name: str,
    school_name: str,
    role_label: str,
) -> bool:
    if not email:
        return False
    return await email_delivery.send_email(
        email,
        f"You're invited to {school_name} on SchoolOS",
        f"Hello {full_name},\n\n{school_name} invited you to join SchoolOS as {role_label}.\n"
        f"Accept the invitation: {issued.url}\nThis link expires in 7 days and works once.",
    )
