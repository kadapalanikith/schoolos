"""Ends access for every account an E2E run created. The runners call it when they finish.

Takes the emails of the run's accounts and includes everyone in the same schools. School records
stay, because results and audit entries can't be deleted, but nobody can sign in any more.

Run from apps/api:
    SCHOOLOS_E2E_SEED=1 uv run --no-sync python ../../tests/e2e/retire_accounts.py EMAIL...
"""

import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from seed_guard import SeedRefusedError, require_safe_target
from sqlalchemy import or_, select, update

from app.db.session import dispose_engine, scoped_session
from app.models import AccountToken, AuthSession, Membership, User, UserCredential

SYNTHETIC_DOMAIN = "@example.com"  # reserved by RFC 2606: never a real person's address


async def retire(emails: list[str]) -> int:
    now = datetime.now(UTC)
    async with scoped_session(scope="platform") as db:
        named = select(User.id).where(User.email.in_(emails))
        schools = select(Membership.school_id).where(Membership.user_id.in_(named))
        members = select(Membership.user_id).where(Membership.school_id.in_(schools))
        users = (
            await db.execute(
                select(User.id, User.email).where(or_(User.id.in_(named), User.id.in_(members)))
            )
        ).all()
        if any(u.email and not u.email.endswith(SYNTHETIC_DOMAIN) for u in users):
            raise SeedRefusedError("a school of this run has an account that isn't synthetic.")
        ids = [u.id for u in users]
        await db.execute(update(User).where(User.id.in_(ids)).values(status="suspended"))
        await db.execute(
            update(UserCredential)
            .where(UserCredential.user_id.in_(ids))
            .values(password_hash=None, totp_secret_enc=None, totp_enabled_at=None)
        )
        await db.execute(
            update(AccountToken)
            .where(AccountToken.user_id.in_(ids), AccountToken.used_at.is_(None))
            .values(used_at=now)
        )
        await db.execute(
            update(AuthSession)
            .where(AuthSession.user_id.in_(ids), AuthSession.revoked_at.is_(None))
            .values(revoked_at=now, revoked_reason="e2e_finished")
        )
    await dispose_engine()
    return len(ids)


if __name__ == "__main__":
    require_safe_target()
    addresses = sys.argv[1:]
    if not addresses or not all(a.endswith(SYNTHETIC_DOMAIN) for a in addresses):
        raise SeedRefusedError("only accounts at example.com can be retired.")
    print(f"accounts retired: {asyncio.run(retire(addresses))}")
