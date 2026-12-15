"""Tenant ↔ global-identity boundary (migration 0003).

`users` is global: one person can belong to several schools. These tests run real SQL
through the application's own non-owner role (`schoolos_app`, FORCE RLS) inside a school
(tenant) transaction — exactly what application code gets — and prove that a school
cannot modify a shared person, read or write their credentials, or tamper with
memberships beyond its own legitimate lifecycle actions. The final tests show that
legitimate multi-school membership still works end to end through the API.
"""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db.session import scoped_session
from tests.helpers import (
    PASSWORD,
    add_membership,
    login,
    make_client,
    owner_sql,
    rand_email,
    seed_member,
    seed_platform_admin,
    seed_school,
    seed_student,
    seed_user,
    use_school,
)

pytestmark = pytest.mark.db


@pytest.fixture
async def shared():  # type: ignore[no-untyped-def]
    """Schools A and B; a teacher who works at both; one admin per school."""
    a, b = await seed_school(), await seed_school()
    admin_a, admin_b = await seed_member(a, "school_admin"), await seed_member(b, "school_admin")
    teacher = await seed_user(email=rand_email("shared"))
    await add_membership(teacher, a, "teacher")
    m_a = teacher.memberships["teacher"]
    await add_membership(teacher, b, "teacher")
    m_b = teacher.memberships["teacher"]
    return {
        "a": a,
        "b": b,
        "admin_a": admin_a,
        "admin_b": admin_b,
        "teacher": teacher,
        "m_a": m_a,
        "m_b": m_b,
    }


def tenant_a(w):  # type: ignore[no-untyped-def]
    """A transaction exactly as school A's administrator gets it from `school.tenant()`."""
    return scoped_session(school_id=w["a"], user_id=w["admin_a"].user_id)


async def _user_row(user_id: uuid.UUID) -> tuple:
    rows = await owner_sql(
        "SELECT u.full_name, u.email, u.phone, u.status, c.password_hash, c.totp_secret_enc "
        "FROM users u LEFT JOIN user_credentials c ON c.user_id = u.id WHERE u.id = :u",
        {"u": user_id},
        scope="platform",
    )
    return tuple(rows[0])


# ---- global identity: a school can't modify a shared person ---------------------------------


async def test_school_cannot_update_any_identity_column_of_a_shared_member(shared) -> None:
    before = await _user_row(shared["teacher"].user_id)
    async with tenant_a(shared) as db:
        # The person is visible (they are a member of A) ...
        assert (
            await db.execute(
                text("SELECT count(*) FROM users WHERE id = :u"), {"u": shared["teacher"].user_id}
            )
        ).scalar_one() == 1
        # ... but no column of their global identity can be changed from a tenant transaction.
        for assignment in (
            "email = 'attacker@example.com'",
            "phone = '+919999999999'",
            "full_name = 'Hijacked'",
            "status = 'suspended'",
            "login_id = 'stolen'",
            "last_login_at = now()",
        ):
            r = await db.execute(
                text(f"UPDATE users SET {assignment} WHERE id = :u"),
                {"u": shared["teacher"].user_id},
            )
            assert r.rowcount == 0, assignment
        # Not even the acting administrator's own row (identity changes use identity scope).
        r = await db.execute(
            text("UPDATE users SET full_name = 'x' WHERE id = :u"),
            {"u": shared["admin_a"].user_id},
        )
        assert r.rowcount == 0
    assert await _user_row(shared["teacher"].user_id) == before


async def test_school_cannot_read_or_write_credentials(shared) -> None:
    uid = shared["teacher"].user_id
    async with tenant_a(shared) as db:
        assert (await db.execute(text("SELECT count(*) FROM user_credentials"))).scalar_one() == 0
        r = await db.execute(
            text("UPDATE user_credentials SET password_hash = 'x', totp_secret_enc = NULL"),
        )
        assert r.rowcount == 0
    # The secrets are no longer columns of the tenant-readable users table at all.
    for col in ("password_hash", "totp_secret_enc", "totp_enabled_at"):
        with pytest.raises(DBAPIError, match="does not exist"):
            async with tenant_a(shared) as db:
                await db.execute(text(f"SELECT {col} FROM users"))
    # Inserting a credential for anyone (e.g. a freshly created invitee) is refused.
    with pytest.raises(DBAPIError, match="row-level security"):
        async with tenant_a(shared) as db:
            await db.execute(
                text("INSERT INTO user_credentials (user_id, password_hash) VALUES (:u, 'x')"),
                {"u": uid},
            )
    assert (await _user_row(uid))[4] is not None


async def test_school_can_create_only_unactivated_invitees(shared) -> None:
    for extra_cols, extra_vals in (
        (", status", ", 'active'"),
        (", status", ", 'suspended'"),
        (", status, last_login_at", ", 'invited', now()"),
    ):
        with pytest.raises(DBAPIError, match="row-level security"):
            async with tenant_a(shared) as db:
                await db.execute(
                    text(
                        f"INSERT INTO users (id, full_name, email{extra_cols}) "
                        f"VALUES (gen_random_uuid(), 'X', :e{extra_vals})"
                    ),
                    {"e": rand_email("x")},
                )
    async with tenant_a(shared) as db:  # the legitimate path: a new, un-activated invitee
        await db.execute(
            text(
                "INSERT INTO users (id, full_name, email, status) "
                "VALUES (gen_random_uuid(), 'New Teacher', :e, 'invited')"
            ),
            {"e": rand_email("new")},
        )
    # Outside any school, a "tenant" insert is not possible at all.
    with pytest.raises(DBAPIError, match="row-level security"):
        async with scoped_session() as db:
            await db.execute(
                text(
                    "INSERT INTO users (id, full_name, email) VALUES (gen_random_uuid(), 'X', :e)"
                ),
                {"e": rand_email("x")},
            )


async def test_no_deletes_of_people_memberships_or_credentials(shared) -> None:
    for sql in (
        "DELETE FROM users WHERE id = :u",
        "DELETE FROM user_credentials WHERE user_id = :u",
        "DELETE FROM memberships WHERE user_id = :u",
    ):
        with pytest.raises(DBAPIError, match="permission denied"):
            async with tenant_a(shared) as db:
                await db.execute(text(sql), {"u": shared["teacher"].user_id})
        with pytest.raises(DBAPIError, match="permission denied"):  # also from identity scope
            async with scoped_session(scope="identity") as db:
                await db.execute(text(sql), {"u": shared["teacher"].user_id})


# ---- memberships: cross-school and in-school tampering --------------------------------------


async def test_school_cannot_touch_another_schools_membership_of_a_shared_person(shared) -> None:
    async with tenant_a(shared) as db:
        for sql in (
            "UPDATE memberships SET status = 'suspended' WHERE id = :m",
            "UPDATE memberships SET status = 'revoked' WHERE id = :m",
            "UPDATE memberships SET role = 'school_admin' WHERE id = :m",
            "UPDATE memberships SET accepted_at = NULL WHERE id = :m",
        ):
            assert (await db.execute(text(sql), {"m": shared["m_b"]})).rowcount == 0, sql
        assert (
            await db.execute(
                text("SELECT count(*) FROM memberships WHERE id = :m"), {"m": shared["m_b"]}
            )
        ).scalar_one() == 0
    rows = await owner_sql(
        "SELECT status, role FROM memberships WHERE id = :m", {"m": shared["m_b"]}, scope="platform"
    )
    assert tuple(rows[0]) == ("active", "teacher")


@pytest.mark.parametrize(
    ("assignment", "match"),
    [
        ("role = 'school_admin'", "immutable"),  # no in-place role escalation
        ("user_id = :other", "immutable"),  # no repointing at another person
        ("school_id = :b", "row-level security|immutable"),  # no moving to another school
        ("created_by = :other", "immutable"),
        ("accepted_at = now()", "cannot be changed"),  # acceptance is final
    ],
)
async def test_membership_identity_and_role_are_immutable(shared, assignment, match) -> None:
    with pytest.raises(DBAPIError, match=match):
        async with tenant_a(shared) as db:
            await db.execute(
                text(f"UPDATE memberships SET {assignment} WHERE id = :m"),
                {"m": shared["m_a"], "other": shared["admin_a"].user_id, "b": shared["b"]},
            )


async def test_school_cannot_accept_a_membership_on_the_persons_behalf(shared) -> None:
    """A school may invite an existing person from another school, but only that person can
    accept — so a school can never silently grant itself a shared person's account."""
    other = await seed_member(shared["b"], "teacher")  # has a password, member of B only
    mid = uuid.uuid4()
    for cols, vals in (("status", "'active'"), ("status, accepted_at", "'invited', now()")):
        with pytest.raises(DBAPIError):
            async with tenant_a(shared) as db:
                await db.execute(
                    text(
                        f"INSERT INTO memberships (id, school_id, user_id, role, {cols}) "
                        f"VALUES (:id, :a, :u, 'teacher', {vals})"
                    ),
                    {"id": mid, "a": shared["a"], "u": other.user_id},
                )
    async with tenant_a(shared) as db:  # legitimate: an invited membership
        await db.execute(
            text(
                "INSERT INTO memberships (id, school_id, user_id, role, status) "
                "VALUES (:id, :a, :u, 'teacher', 'invited')"
            ),
            {"id": mid, "a": shared["a"], "u": other.user_id},
        )
    for sql, match in (
        ("UPDATE memberships SET status = 'active' WHERE id = :m", "must be accepted"),
        ("UPDATE memberships SET accepted_at = now() WHERE id = :m", "only the member"),
        (
            "UPDATE memberships SET accepted_at = now(), status = 'active' WHERE id = :m",
            "only the member",
        ),
    ):
        with pytest.raises(DBAPIError, match=match):
            async with tenant_a(shared) as db:
                await db.execute(text(sql), {"m": mid})
    # The person themself (acceptance runs with app.current_user_id = the invitee) can.
    async with scoped_session(school_id=shared["a"], user_id=other.user_id) as db:
        r = await db.execute(
            text("UPDATE memberships SET accepted_at = now(), status = 'active' WHERE id = :m"),
            {"m": mid},
        )
        assert r.rowcount == 1


async def test_school_cannot_add_platform_staff(shared) -> None:
    ops = await seed_platform_admin()
    with pytest.raises(DBAPIError, match="platform staff"):
        async with tenant_a(shared) as db:
            await db.execute(
                text(
                    "INSERT INTO memberships (school_id, user_id, role, status) "
                    "VALUES (:a, :u, 'teacher', 'invited')"
                ),
                {"a": shared["a"], "u": ops.user_id},
            )


async def test_invitation_must_match_its_memberships_person_and_role(shared) -> None:
    """An invitation for membership M can't name a different person (accepting it would
    otherwise set that person's password) or a different role."""
    invitee = await seed_user(email=rand_email("inv"), password=None, status="invited")
    async with scoped_session(scope="platform") as db:
        mid = (
            await db.execute(
                text(
                    "INSERT INTO memberships (school_id, user_id, role, status) "
                    "VALUES (:a, :u, 'teacher', 'invited') RETURNING id"
                ),
                {"a": shared["a"], "u": invitee.user_id},
            )
        ).scalar_one()
    for user_id, role in (
        (shared["teacher"].user_id, "teacher"),  # someone else's account
        (invitee.user_id, "school_admin"),  # escalated role
    ):
        with pytest.raises(DBAPIError, match="foreign key"):
            async with tenant_a(shared) as db:
                await db.execute(
                    text(
                        "INSERT INTO invitations (school_id, membership_id, user_id, role, "
                        "token_hash, expires_at) VALUES (:a, :m, :u, :r, :h, now() + interval '1 day')"
                    ),
                    {
                        "a": shared["a"],
                        "m": mid,
                        "u": user_id,
                        "r": role,
                        "h": uuid.uuid4().hex + uuid.uuid4().hex,
                    },
                )


async def test_guardian_link_requires_a_parent_membership(shared) -> None:
    student = await seed_student(shared["a"])
    for params in (
        {"p": shared["m_a"]},  # teacher membership
        {"p": shared["admin_a"].memberships["school_admin"]},
    ):
        with pytest.raises(DBAPIError):
            async with tenant_a(shared) as db:
                await db.execute(
                    text(
                        "INSERT INTO guardian_links (school_id, student_id, parent_membership_id, "
                        "relationship) VALUES (:a, :s, :p, 'mother')"
                    ),
                    {"a": shared["a"], "s": student, **params},
                )
    with pytest.raises(DBAPIError, match="parent_role_valid"):
        async with tenant_a(shared) as db:
            await db.execute(
                text(
                    "INSERT INTO guardian_links (school_id, student_id, parent_membership_id, "
                    "parent_role, relationship) VALUES (:a, :s, :p, 'teacher', 'mother')"
                ),
                {"a": shared["a"], "s": student, "p": shared["m_a"]},
            )


async def test_identity_and_platform_scopes_cannot_bypass_membership_rules(shared) -> None:
    """The guard trigger applies in every scope: identity code sees only the user's own
    memberships, and even the platform scope can't change a membership's person or role."""
    async with scoped_session(scope="identity", user_id=shared["admin_a"].user_id) as db:
        r = await db.execute(
            text("UPDATE memberships SET status = 'suspended' WHERE id = :m"), {"m": shared["m_a"]}
        )
        assert r.rowcount == 0
    with pytest.raises(DBAPIError, match="immutable"):
        async with scoped_session(scope="platform") as db:
            await db.execute(
                text("UPDATE memberships SET role = 'school_admin' WHERE id = :m"),
                {"m": shared["m_a"]},
            )


# ---- legitimate multi-school use still works --------------------------------------------------


async def test_shared_teacher_joins_a_second_school_through_the_api(app) -> None:
    from app.integrations.email import read_outbox

    a, b = await seed_school(), await seed_school()
    admin_b = await seed_member(b, "school_admin")
    teacher = await seed_member(a, "teacher")
    assert teacher.email
    async with make_client(app) as c:
        await login(c, admin_b)
        await use_school(c, admin_b.memberships["school_admin"])
        r = await c.post(
            "/api/v1/school/members",
            json={"role": "teacher", "full_name": "Someone Else", "email": teacher.email},
        )
        assert r.status_code == 201, r.text
        member = r.json()["member"]
        # The existing person is reused, not duplicated, and their name is not overwritten.
        assert member["user_id"] == str(teacher.user_id) and member["status"] == "invited"
        assert member["full_name"] == teacher.full_name
        mid = member["membership_id"]
        # Suspending and reactivating before acceptance must not activate the membership,
        # even though the person already has a password (from school A).
        assert (await c.post(f"/api/v1/school/members/{mid}/suspend")).status_code == 200
        r = await c.post(f"/api/v1/school/members/{mid}/reactivate")
        assert r.json()["status"] == "invited"
        assert (await c.post(f"/api/v1/school/members/{mid}/invitation")).status_code == 200
        # Recovery by school B is refused (shared person; school B can't reset it).
        assert (await c.post(f"/api/v1/school/members/{mid}/recovery")).status_code == 409
    token = str((await read_outbox(teacher.email))[0]["body"]).split("#token=")[1].split()[0]
    async with make_client(app) as anon:
        preview = (
            await anon.post("/api/v1/auth/invitations/preview", json={"token": token})
        ).json()
        assert preview["requires_new_password"] is False
        # Accepting needs the existing password — the invitation can't reset it.
        bad = await anon.post(
            "/api/v1/auth/invitations/accept", json={"token": token, "password": "x" * 16}
        )
        assert bad.status_code == 401
        ok = await anon.post(
            "/api/v1/auth/invitations/accept", json={"token": token, "password": PASSWORD}
        )
        assert ok.status_code == 200, ok.text
    rows = await owner_sql(
        "SELECT status, accepted_at IS NOT NULL FROM memberships WHERE id = :m",
        {"m": mid},
        scope="platform",
    )
    assert tuple(rows[0]) == ("active", True)
    async with make_client(app) as c:
        body = await login(c, teacher)
        schools = {o["school_id"] for o in body["session"]["contexts"] if o["kind"] == "school"}
        assert schools == {str(a), str(b)}


async def test_school_cannot_rename_an_existing_person_it_invites(app, shared) -> None:
    async with make_client(app) as c:
        await login(c, shared["admin_a"])
        await use_school(c, shared["admin_a"].memberships["school_admin"])
        other = await seed_member(shared["b"], "teacher")
        r = await c.post(
            "/api/v1/school/members",
            json={"role": "teacher", "full_name": "Renamed By A", "email": other.email},
        )
        assert r.status_code == 201
    assert (await _user_row(other.user_id))[0] == other.full_name


async def test_api_refuses_to_add_platform_staff_without_leaking_a_500(app, shared) -> None:
    ops = await seed_platform_admin()
    async with make_client(app) as c:
        await login(c, shared["admin_a"])
        await use_school(c, shared["admin_a"].memberships["school_admin"])
        r = await c.post(
            "/api/v1/school/members",
            json={"role": "teacher", "full_name": "Ops", "email": ops.email},
        )
        assert r.status_code == 409 and r.json()["error"]["code"] == "member_not_allowed"


async def test_credential_row_must_be_consistent() -> None:
    """A TOTP secret without an enrolment time (or vice versa) is rejected."""
    u = await seed_user(email=rand_email("c"), password=None)
    with pytest.raises(DBAPIError, match="totp_consistent"):
        async with scoped_session(scope="platform") as db:
            await db.execute(
                text("INSERT INTO user_credentials (user_id, totp_secret_enc) VALUES (:u, 'x')"),
                {"u": u.user_id},
            )
