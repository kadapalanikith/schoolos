"""B. Multi-tenancy for P1 tables — PostgreSQL RLS under the non-owner runtime role, and
API-level cross-school attempts."""

import os
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

from app.db.session import scoped_session
from tests.helpers import login, make_client, seed_link, seed_member, seed_school, seed_student

pytestmark = pytest.mark.db

TENANT_TABLES = ("memberships", "invitations", "students", "guardian_links", "audit_events")


@pytest.fixture
async def world():  # type: ignore[no-untyped-def]
    a, b = await seed_school(), await seed_school()
    admin_a, admin_b = await seed_member(a, "school_admin"), await seed_member(b, "school_admin")
    parent_b = await seed_member(b, "parent")
    student_b = await seed_student(b)
    link_b = await seed_link(b, student_b, parent_b.memberships["parent"], verifier=admin_b.user_id)
    return {
        "a": a,
        "b": b,
        "admin_a": admin_a,
        "admin_b": admin_b,
        "parent_b": parent_b,
        "student_b": student_b,
        "link_b": link_b,
    }


async def test_runtime_role_is_not_owner_and_cannot_bypass_rls() -> None:
    engine = create_async_engine(os.environ["SCHOOLOS_DATABASE_URL"])
    try:
        async with engine.connect() as c:
            role = (await c.execute(text("SELECT current_user"))).scalar_one()
            bypass, superuser = (
                await c.execute(
                    text("SELECT rolbypassrls, rolsuper FROM pg_roles WHERE rolname = current_user")
                )
            ).one()
            owners = (
                await c.execute(
                    text(
                        "SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND tableowner = current_user"
                    )
                )
            ).scalar_one()
            forced = (
                await c.execute(
                    text(
                        "SELECT bool_and(relrowsecurity AND relforcerowsecurity) FROM pg_class WHERE relname = ANY(:t)"
                    ),
                    {
                        "t": [
                            *TENANT_TABLES,
                            "users",
                            "sessions",
                            "schools",
                            "school_applications",
                            "platform_audit_events",
                        ]
                    },
                )
            ).scalar_one()
    finally:
        await engine.dispose()
    assert role == "schoolos_app" and not bypass and not superuser and owners == 0 and forced


async def test_no_context_sees_no_rows_in_any_protected_table(world) -> None:
    async with scoped_session() as db:
        for table in (
            *TENANT_TABLES,
            "users",
            "sessions",
            "account_tokens",
            "school_applications",
            "platform_audit_events",
            "platform_role_assignments",
        ):
            assert (await db.execute(text(f"SELECT count(*) FROM {table}"))).scalar_one() == 0, (
                table
            )


async def test_tenant_reads_only_its_own_rows(world) -> None:
    async with scoped_session(school_id=world["a"]) as db:
        for table in TENANT_TABLES:
            other = (
                await db.execute(
                    text(f"SELECT count(*) FROM {table} WHERE school_id <> :a"), {"a": world["a"]}
                )
            ).scalar_one()
            assert other == 0, table
        assert (
            await db.execute(
                text("SELECT count(*) FROM students WHERE id = :s"), {"s": world["student_b"]}
            )
        ).scalar_one() == 0
        # Users are visible only when they belong to this school.
        assert (
            await db.execute(
                text("SELECT count(*) FROM users WHERE id = :u"), {"u": world["admin_b"].user_id}
            )
        ).scalar_one() == 0
        assert (
            await db.execute(
                text("SELECT count(*) FROM users WHERE id = :u"), {"u": world["admin_a"].user_id}
            )
        ).scalar_one() == 1


async def test_cross_tenant_insert_rejected(world) -> None:
    for sql, params in (
        (
            "INSERT INTO students (school_id, admission_number, full_name) VALUES (:b, 'X1', 'Intruder')",
            {},
        ),
        (
            "INSERT INTO memberships (school_id, user_id, role) VALUES (:b, :u, 'school_admin')",
            {"u": world["admin_a"].user_id},
        ),
        (
            "INSERT INTO audit_events (id, school_id, action, entity_type) VALUES (gen_random_uuid(), :b, 'x', 'y')",
            {},
        ),
    ):
        with pytest.raises(DBAPIError, match="row-level security"):
            async with scoped_session(school_id=world["a"]) as db:
                await db.execute(text(sql), {"b": world["b"], **params})


async def test_cross_tenant_update_and_delete_affect_nothing(world) -> None:
    async with scoped_session(school_id=world["a"]) as db:
        r1 = await db.execute(
            text("UPDATE students SET full_name = 'hacked' WHERE id = :s"),
            {"s": world["student_b"]},
        )
        r2 = await db.execute(
            text("UPDATE guardian_links SET status = 'revoked' WHERE id = :g"),
            {"g": world["link_b"]},
        )
        r3 = await db.execute(
            text("UPDATE memberships SET role = 'parent' WHERE school_id = :b"), {"b": world["b"]}
        )
        assert (r1.rowcount, r2.rowcount, r3.rowcount) == (0, 0, 0)
    # DELETE is not granted to the runtime role at all (records are revoked, never deleted).
    for table in ("guardian_links", "students", "memberships", "invitations", "users", "schools"):
        with pytest.raises(DBAPIError, match="permission denied"):
            async with scoped_session(school_id=world["a"]) as db:
                await db.execute(
                    text(
                        f"DELETE FROM {table} WHERE school_id = :b"
                        if table != "users" and table != "schools"
                        else f"DELETE FROM {table} WHERE false"
                    ),
                    {"b": world["b"]},
                )
    async with scoped_session(school_id=world["b"]) as db:
        name = (
            await db.execute(
                text("SELECT full_name FROM students WHERE id = :s"), {"s": world["student_b"]}
            )
        ).scalar_one()
        status = (
            await db.execute(
                text("SELECT status FROM guardian_links WHERE id = :g"), {"g": world["link_b"]}
            )
        ).scalar_one()
    assert name != "hacked" and status == "verified"


async def test_moving_a_row_to_another_tenant_is_rejected(world) -> None:
    with pytest.raises(DBAPIError, match="row-level security"):
        async with scoped_session(school_id=world["b"]) as db:
            await db.execute(
                text("UPDATE students SET school_id = :a WHERE id = :s"),
                {"a": world["a"], "s": world["student_b"]},
            )


async def test_guardian_link_cannot_span_schools(world) -> None:
    """Composite FKs: a link in school A cannot reference school B's student or parent."""
    student_a = await seed_student(world["a"])
    with pytest.raises(DBAPIError):
        async with scoped_session(school_id=world["a"]) as db:
            await db.execute(
                text(
                    "INSERT INTO guardian_links (school_id, student_id, parent_membership_id, relationship) VALUES (:a, :s, :p, 'mother')"
                ),
                {"a": world["a"], "s": student_a, "p": world["parent_b"].memberships["parent"]},
            )


async def test_pooled_connection_does_not_leak_context(world) -> None:
    """Fill the pool with tenant-A transactions, then check fresh transactions see nothing."""
    for _ in range(15):
        async with scoped_session(
            school_id=world["a"], scope="identity", user_id=world["admin_a"].user_id
        ) as db:
            await db.execute(text("SELECT 1"))
    for _ in range(15):
        async with scoped_session() as db:
            sid = (
                await db.execute(text("SELECT current_setting('app.current_school_id', true)"))
            ).scalar_one()
            scope = (await db.execute(text("SELECT app.scope()"))).scalar_one()
            assert sid in (None, "") and scope == "none"
            assert (await db.execute(text("SELECT count(*) FROM memberships"))).scalar_one() == 0


async def test_api_admin_cannot_touch_other_schools_records(app, world) -> None:
    async with make_client(app) as c:
        await login(c, world["admin_a"])
        mb = world["admin_b"].memberships["school_admin"]
        assert (await c.post(f"/api/v1/school/members/{mb}/suspend")).status_code == 404
        assert (await c.post(f"/api/v1/school/members/{mb}/invitation")).status_code == 404
        assert (
            await c.post(
                f"/api/v1/school/guardian-links/{world['link_b']}/revoke",
                json={"reason": "cross-school"},
            )
        ).status_code == 404
        assert (
            await c.post(f"/api/v1/school/students/{world['student_b']}/login")
        ).status_code == 404
        r = await c.post(
            "/api/v1/school/guardian-links",
            json={
                "student_id": str(world["student_b"]),
                "parent_membership_id": str(world["parent_b"].memberships["parent"]),
                "relationship": "father",
            },
        )
        assert r.status_code == 404
        members = (await c.get("/api/v1/school/members", params={"page_size": 100})).json()
        assert all(m["user_id"] != str(world["admin_b"].user_id) for m in members["items"])


async def test_client_supplied_school_id_is_rejected(app, world) -> None:
    async with make_client(app) as c:
        await login(c, world["admin_a"])
        r = await c.post(
            "/api/v1/school/students",
            json={"admission_number": "Z1", "full_name": "Sneaky", "school_id": str(world["b"])},
        )
        assert r.status_code == 422
        r = await c.post(
            "/api/v1/auth/session/context",
            json={
                "kind": "school",
                "membership_id": str(world["admin_b"].memberships["school_admin"]),
            },
        )
        assert r.status_code == 403
        r = await c.post(
            "/api/v1/auth/session/context",
            json={"kind": "school", "membership_id": str(uuid.uuid4())},
        )
        assert r.status_code == 403
