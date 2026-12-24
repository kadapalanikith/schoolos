"""Operator commands. Run with the application database role, e.g.

    python -m app.cli create-platform-admin --email ops@example.org --name "Ops Lead"

Prints a one-time activation link (valid 24 hours). The person sets a password, then
enrols TOTP at first sign-in. There is no default or shared super admin account.
"""

import argparse
import asyncio
import sys
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.auth import credentials
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.security import new_token, token_hash
from app.db.session import dispose_engine, scoped_session
from app.models import AccountToken, PlatformRoleAssignment, User
from app.services import jobs, retention
from app.services.audit import Actor, record_platform


async def create_platform_admin(email: str, name: str) -> str:
    email = email.strip().lower()
    token = new_token()
    async with scoped_session(scope="platform") as db:
        user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if user is None:
            user = User(full_name=name, email=email, status="invited")
            db.add(user)
            await db.flush()
        exists = (
            await db.execute(
                select(PlatformRoleAssignment).where(
                    PlatformRoleAssignment.user_id == user.id,
                    PlatformRoleAssignment.role == "platform_super_admin",
                )
            )
        ).scalar_one_or_none()
        if exists is None:
            db.add(PlatformRoleAssignment(user_id=user.id, role="platform_super_admin"))
        purpose = "password_reset" if await credentials.has_password(db, user.id) else "activation"
        db.add(
            AccountToken(
                user_id=user.id,
                purpose=purpose,
                token_hash=token_hash(token),
                expires_at=datetime.now(UTC) + timedelta(hours=24),
            )
        )
        record_platform(
            db,
            actor=Actor(user_id=None, ip=None),
            action="platform_admin.provisioned",
            entity_type="user",
            entity_id=user.id,
            summary="Provisioned via operator CLI",
        )
    await dispose_engine()
    path = "activate" if purpose == "activation" else "reset-password"
    return f"{get_settings().web_app_url}/{path}#token={token}"


async def purge_expired() -> dict[str, int]:
    result = await retention.purge_expired()
    await dispose_engine()
    return result


async def work(*, once: bool) -> str:
    from app.services import reminders
    from app.services.handlers import register

    register()
    if not once:
        await reminders.run_worker()
    await reminders.schedule()
    done = await jobs.run_due_jobs()
    await dispose_engine()
    return f"jobs done: {done}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser(
        "create-platform-admin",
        help="Provision a platform super admin and print a one-time activation link",
    )
    p.add_argument("--email", required=True)
    p.add_argument("--name", required=True)
    sub.add_parser(
        "purge-expired",
        help="Erase data past its retention period (run daily from a scheduler)",
    )
    w = sub.add_parser("run-worker", help="Deliver notifications and run other background jobs")
    w.add_argument("--once", action="store_true", help="Run what is due now, then stop")
    args = parser.parse_args(argv)
    if args.command == "run-worker":
        configure_logging(get_settings().log_level)
        try:
            print(asyncio.run(work(once=args.once)))
        except KeyboardInterrupt:
            print("worker stopped")
    if args.command == "purge-expired":
        for name, count in asyncio.run(purge_expired()).items():
            print(f"{name}: {count}")
    if args.command == "create-platform-admin":
        url = asyncio.run(create_platform_admin(args.email, args.name))
        print("One-time activation link (expires in 24 hours; share it only with this person):")
        print(url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
