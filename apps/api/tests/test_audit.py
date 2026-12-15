"""F. Audit: required events are recorded, records are append-only, secrets never stored."""

import json

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.db.session import scoped_session
from app.models import AuditEvent, PlatformAuditEvent
from app.services.audit import clean_metadata
from tests.helpers import (
    PASSWORD,
    login,
    make_client,
    otp_code,
    owner_sql,
    seed_link,
    seed_member,
    seed_platform_admin,
    seed_school,
    seed_student,
)

pytestmark = pytest.mark.db


async def _platform_actions(user_id) -> list[tuple[str, str]]:  # type: ignore[no-untyped-def]
    async with scoped_session(scope="platform") as db:
        rows = await db.execute(
            select(PlatformAuditEvent.action, PlatformAuditEvent.outcome).where(
                (PlatformAuditEvent.actor_user_id == user_id)
                | (PlatformAuditEvent.entity_id == str(user_id))
            )
        )
        return [(a, o) for a, o in rows]


async def _tenant_actions(school_id) -> list[str]:  # type: ignore[no-untyped-def]
    async with scoped_session(school_id=school_id) as db:
        return list(
            (
                await db.execute(select(AuditEvent.action).where(AuditEvent.school_id == school_id))
            ).scalars()
        )


async def test_authentication_events_recorded(app) -> None:
    school = await seed_school()
    teacher = await seed_member(school, "teacher")
    async with make_client(app) as c:
        await c.post(
            "/api/v1/auth/login",
            json={"identifier": teacher.email, "password": "wrong wrong wrong"},
        )
        await login(c, teacher)
        await c.post("/api/v1/auth/logout")
    actions = await _platform_actions(teacher.user_id)
    assert ("auth.login", "failure") in actions
    assert ("auth.login", "success") in actions
    assert ("auth.logout", "success") in actions


async def test_admin_operations_recorded_with_actor_and_outcome(app) -> None:
    school = await seed_school()
    admin = await seed_member(school, "school_admin")
    parent = await seed_member(school, "parent")
    student = await seed_student(school)
    async with make_client(app) as c:
        await login(c, admin)
        r = await c.post(
            "/api/v1/school/members",
            json={"role": "teacher", "full_name": "Audit Me", "email": "audit.me@example.com"},
        )
        teacher_mid = r.json()["member"]["membership_id"]
        link = (
            await c.post(
                "/api/v1/school/guardian-links",
                json={
                    "student_id": str(student),
                    "parent_membership_id": str(parent.memberships["parent"]),
                    "relationship": "father",
                },
            )
        ).json()["id"]
        await c.post(f"/api/v1/school/guardian-links/{link}/verify")
        await c.post(f"/api/v1/school/members/{teacher_mid}/suspend")
        await c.post(f"/api/v1/school/members/{teacher_mid}/invitation")
        events = (await c.get("/api/v1/school/audit")).json()["items"]
    actions = {e["action"] for e in events}
    assert {
        "member.added",
        "guardian_link.created",
        "guardian_link.verified",
        "member.suspended",
    } <= actions
    verified = next(e for e in events if e["action"] == "guardian_link.verified")
    assert (
        verified["actor_user_id"] == str(admin.user_id)
        and verified["actor_role"] == "school_admin"
        and verified["outcome"] == "success"
    )


async def test_platform_decisions_recorded(app) -> None:
    school = await seed_school()
    ops = await seed_platform_admin()
    async with make_client(app) as c:
        await login(c, ops)
        await c.post(f"/api/v1/platform/schools/{school}/suspend", json={"reason": "Audit test"})
        await c.post(f"/api/v1/platform/schools/{school}/reactivate", json={})
        page = (await c.get("/api/v1/platform/audit", params={"school_id": str(school)})).json()
    assert {"school.suspended", "school.reactivated"} <= {e["action"] for e in page["items"]}
    assert {"school.suspended", "school.reactivated"} <= set(await _tenant_actions(school))


async def test_audit_is_append_only_for_app_role_and_owner() -> None:
    school = await seed_school()
    from app.services.audit import Actor, record_platform, record_tenant

    async with scoped_session(school_id=school, scope="platform") as db:
        record_tenant(
            db,
            school_id=school,
            actor=Actor(user_id=None),
            action="test.seed",
            entity_type="school",
        )
        record_platform(
            db,
            actor=Actor(user_id=None),
            action="test.seed",
            entity_type="school",
            school_id=school,
        )
    for sql in (
        "UPDATE audit_events SET action = 'tampered'",
        "DELETE FROM audit_events",
        "UPDATE platform_audit_events SET action = 'x'",
        "DELETE FROM platform_audit_events",
    ):
        with pytest.raises(DBAPIError, match="permission denied"):
            async with scoped_session(school_id=school, scope="platform") as db:
                await db.execute(text(sql))
    # Even the table owner (a superuser in local docker) cannot change history: triggers fire
    # for every role.
    for sql in (
        "UPDATE audit_events SET action = 'tampered' WHERE school_id = :s",
        "DELETE FROM audit_events WHERE school_id = :s",
        "UPDATE platform_audit_events SET action = 'tampered' WHERE school_id = :s",
        "DELETE FROM platform_audit_events WHERE school_id = :s",
    ):
        try:
            await owner_sql(sql, {"s": school}, scope="platform")
        except DBAPIError as exc:
            assert "append-only" in str(exc)
        # else: the owner isn't a superuser (managed PostgreSQL), so row-level security offered
        # it no rows to change. Either way history must be exactly as written:
    for table in ("audit_events", "platform_audit_events"):
        kept = await owner_sql(
            f"SELECT action FROM {table} WHERE school_id = :s", {"s": school}, scope="platform"
        )
        assert [r[0] for r in kept] == ["test.seed"], table
    for sql in ("TRUNCATE audit_events", "TRUNCATE platform_audit_events"):
        with pytest.raises(DBAPIError, match="append-only"):
            await owner_sql(sql, scope="platform")


async def test_ordinary_users_cannot_read_other_audit_scopes(app) -> None:
    school = await seed_school()
    teacher = await seed_member(school, "teacher")
    async with make_client(app) as c:
        await login(c, teacher)
        assert (await c.get("/api/v1/school/audit")).status_code == 403
        assert (await c.get("/api/v1/platform/audit")).status_code == 403


async def test_no_secrets_in_audit_records(app) -> None:
    school = await seed_school()
    admin = await seed_member(school, "school_admin")
    parent = await seed_member(school, "parent")
    await seed_link(
        school, await seed_student(school), parent.memberships["parent"], verifier=admin.user_id
    )
    secrets_seen: list[str] = [PASSWORD]
    async with make_client(app) as p:
        await p.post("/api/v1/auth/otp/request", json={"phone": parent.phone})
        code = await otp_code(parent.phone)
        secrets_seen.append(code or "")
        body = (
            await p.post(
                "/api/v1/auth/otp/verify",
                json={"phone": parent.phone, "code": code, "client": "mobile"},
            )
        ).json()
        secrets_seen += [body["tokens"]["access_token"], body["tokens"]["refresh_token"]]
    async with make_client(app) as c:
        await login(c, admin)
        secrets_seen.append(c.cookies["__Host-schoolos_session"])
        r = await c.post(
            "/api/v1/school/members",
            json={"role": "teacher", "full_name": "Token Check", "email": "tok.check@example.com"},
        )
        assert r.status_code == 201
    async with scoped_session(scope="platform") as db:
        platform_rows = (
            await db.execute(
                text(
                    "SELECT metadata::text, coalesce(summary,'') FROM platform_audit_events ORDER BY created_at DESC LIMIT 200"
                )
            )
        ).all()
        tenant_rows = (
            await db.execute(
                text(
                    "SELECT metadata::text, coalesce(summary,'') FROM audit_events WHERE school_id = :s"
                ),
                {"s": school},
            )
        ).all()
    blob = json.dumps([list(r) for r in platform_rows + tenant_rows])
    for secret in secrets_seen:
        assert secret and secret not in blob
    assert parent.phone not in blob


def test_metadata_guard_strips_sensitive_keys() -> None:
    cleaned = clean_metadata(
        {
            "role": "teacher",
            "password": "x",
            "otp": "123456",
            "access_token": "t",
            "nested": {"api_key": "k", "ok": 1},
            "code": "1",
        }
    )
    assert cleaned == {"role": "teacher", "nested": {"ok": 1}}
