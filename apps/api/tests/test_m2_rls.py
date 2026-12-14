"""M2 tenancy at the database level, under the non-owner runtime role (schoolos_app,
NOBYPASSRLS). These tests talk to PostgreSQL directly, bypassing the API, to prove the
database itself refuses cross-school access even if application code were wrong."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.db.session import scoped_session
from tests.helpers import make_client, owner_sql
from tests.m2_helpers import build_world

pytestmark = pytest.mark.db

M2_TABLES = (
    "school_settings",
    "academic_years",
    "terms",
    "calendar_events",
    "rooms",
    "subjects",
    "classes",
    "sections",
    "class_subjects",
    "staff_profiles",
    "teaching_assignments",
    "student_photos",
    "student_status_events",
    "enrollments",
    "periods",
    "timetable_versions",
    "timetable_slots",
    "attendance_sessions",
    "attendance_records",
    "attendance_corrections",
    "leave_requests",
    "import_batches",
)


async def test_every_m2_table_forces_rls_with_a_tenant_policy() -> None:
    rows = await owner_sql(
        "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity FROM pg_class c "
        "JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relname = ANY(:t)",
        {"t": list(M2_TABLES)},
    )
    found = {r[0]: (r[1], r[2]) for r in rows}
    assert set(found) == set(M2_TABLES)
    assert all(v == (True, True) for v in found.values()), found
    policies = await owner_sql(
        "SELECT tablename, qual, with_check FROM pg_policies WHERE tablename = ANY(:t)",
        {"t": list(M2_TABLES)},
    )
    assert {p[0] for p in policies} == set(M2_TABLES)
    for _, qual, check in policies:
        assert "current_school_id()" in qual and "current_school_id()" in check


async def test_runtime_role_privileges_are_minimal() -> None:
    rows = await owner_sql(
        "SELECT table_name, privilege_type FROM information_schema.role_table_grants "
        "WHERE grantee = 'schoolos_app' AND table_name = ANY(:t)",
        {"t": list(M2_TABLES)},
    )
    grants: dict[str, set[str]] = {}
    for t, p in rows:
        grants.setdefault(t, set()).add(p)
    for t in M2_TABLES:
        assert "TRUNCATE" not in grants[t], t
        if t == "timetable_slots":
            assert "DELETE" in grants[t]
        else:
            assert "DELETE" not in grants[t], t
    for append_only in ("student_status_events", "attendance_corrections"):
        assert grants[append_only] == {"SELECT", "INSERT"}, append_only


async def test_no_tenant_context_sees_nothing(app) -> None:
    async with make_client(app) as admin:
        await build_world(admin)
    async with scoped_session() as db:  # no school bound
        for t in M2_TABLES:
            assert (await db.execute(text(f"SELECT count(*) FROM {t}"))).scalar_one() == 0, t


async def test_other_school_rows_are_invisible_and_unwritable(app) -> None:
    async with make_client(app) as a1, make_client(app) as a2:
        w1 = await build_world(a1)
        w2 = await build_world(a2)
    async with scoped_session(school_id=w1.school) as db:
        visible = {str(r[0]) for r in (await db.execute(text("SELECT id FROM sections"))).all()}
        assert w1.section_a in visible and w2.section_a not in visible
        n = (
            await db.execute(
                text("UPDATE students SET full_name = 'hijack' WHERE id = :id"),
                {"id": w2.students[0]},
            )
        ).rowcount  # type: ignore[attr-defined]
        assert n == 0
    # Writing a row that claims another school's id violates the WITH CHECK clause.
    with pytest.raises(DBAPIError):
        async with scoped_session(school_id=w1.school) as db:
            await db.execute(
                text("INSERT INTO rooms (school_id, name) VALUES (:s, 'Hall')"),
                {"s": str(w2.school)},
            )


async def test_composite_keys_block_cross_school_references(app) -> None:
    """Even with a valid tenant context, a row cannot point at another school's rows:
    the (school_id, id) foreign keys don't match."""
    async with make_client(app) as a1, make_client(app) as a2:
        w1 = await build_world(a1)
        w2 = await build_world(a2)
    with pytest.raises(IntegrityError):
        async with scoped_session(school_id=w1.school) as db:
            await db.execute(
                text(
                    "INSERT INTO enrollments (school_id, student_id, academic_year_id, section_id) "
                    "VALUES (:s, :st, :y, :sec)"
                ),
                {
                    "s": str(w1.school),
                    "st": w1.students[0],
                    "y": w2.year["id"],
                    "sec": w2.section_a,
                },
            )
    with pytest.raises(IntegrityError):
        async with scoped_session(school_id=w1.school) as db:
            await db.execute(
                text(
                    "INSERT INTO teaching_assignments (school_id, academic_year_id, section_id, subject_id, "
                    "teacher_membership_id) VALUES (:s, :y, :sec, :sub, :t)"
                ),
                {
                    "s": str(w1.school),
                    "y": w1.year["id"],
                    "sec": w1.section_a,
                    "sub": w1.subjects[0],
                    "t": str(w2.teacher.memberships["teacher"]),
                },
            )


async def test_role_bound_foreign_keys(app) -> None:
    """A parent membership can never be a class teacher or timetabled teacher."""
    async with make_client(app) as a1:
        w = await build_world(a1)
    with pytest.raises(IntegrityError):
        async with scoped_session(school_id=w.school) as db:
            await db.execute(
                text(
                    "UPDATE sections SET class_teacher_membership_id = :m, class_teacher_role = 'teacher' "
                    "WHERE id = :s"
                ),
                {"m": str(w.parent.memberships["parent"]), "s": w.section_a},
            )


async def test_history_tables_are_append_only(app) -> None:
    async with make_client(app) as a1:
        w = await build_world(a1)
    with pytest.raises(DBAPIError):
        async with scoped_session(school_id=w.school) as db:
            await db.execute(text("UPDATE student_status_events SET reason = 'rewritten'"))
    with pytest.raises(DBAPIError):
        async with scoped_session(school_id=w.school) as db:
            await db.execute(
                text("DELETE FROM enrollments WHERE school_id = :s"), {"s": str(w.school)}
            )


async def test_settings_rows_are_per_school(app) -> None:
    async with make_client(app) as a1, make_client(app) as a2:
        w1 = await build_world(a1)
        await build_world(a2)
    async with scoped_session(school_id=w1.school) as db:
        rows = (await db.execute(text("SELECT school_id FROM school_settings"))).all()
    assert [uuid.UUID(str(r[0])) for r in rows] == [w1.school]
