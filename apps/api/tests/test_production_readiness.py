"""Regression tests for the M2 post-merge audit (docs/PHASE_M2_PRODUCTION_READINESS_REPORT.md).

Each test reproduces one confirmed finding; the finding id (F-xx) is in the docstring. They
were written against the merged M2 code first, where they failed, and pass after the fix."""

import asyncio
import base64
import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from app.core import ratelimit
from app.core.config import Settings, get_settings
from app.core.logging import JsonFormatter
from app.core.security import new_token, token_hash
from app.db.session import scoped_session
from app.models import AccountToken
from app.services import images
from tests.helpers import (
    PASSWORD,
    add_membership,
    login,
    make_client,
    rand_email,
    seed_member,
    seed_school,
    seed_user,
    use_school,
)
from tests.m2_helpers import as_parent, as_student, as_teacher, build_world, ok, school_today

pytestmark = pytest.mark.db
V1 = "/api/v1"


# ---- authentication ------------------------------------------------------------------------


async def test_mfa_guesses_are_limited_per_account_not_per_sign_in(app) -> None:
    """F-01: someone who knows the password must not get fresh TOTP attempts by signing in again."""
    school = await seed_school()
    admin = await seed_member(school, "school_admin")
    wrong = 0
    for _ in range(6):
        async with make_client(app) as c:  # a new IP address every time
            r = await c.post(
                f"{V1}/auth/login",
                json={"identifier": admin.email, "password": PASSWORD, "client": "web"},
            )
            if r.status_code == 429:
                break
            mfa_token = r.json()["mfa_token"]
            for _ in range(4):
                r = await c.post(
                    f"{V1}/auth/mfa/verify", json={"mfa_token": mfa_token, "code": "000000"}
                )
                if r.status_code == 429:
                    break
                wrong += 1
        if r.status_code == 429:
            break
    assert r.status_code == 429, f"{wrong} wrong codes were accepted without a lockout"
    assert wrong <= 10


async def test_invitation_token_never_reaches_a_url_or_log(app, caplog) -> None:
    """F-02: the invitation token is a credential; it must travel in a body, not a path."""
    paths = app.openapi()["paths"]
    assert "/api/v1/auth/invitations/preview" in paths  # the table really lists routes
    assert not [p for p in paths if "token}" in p]
    async with make_client(app) as admin, make_client(app) as anon:
        w = await build_world(admin)
        out = await ok(await admin.post(f"{V1}/school/students/{w.students[1]}/login"), 201)
        token = out["activation_url"].split("#token=")[1]
        with caplog.at_level(logging.DEBUG):
            preview = await ok(
                await anon.post(f"{V1}/auth/invitations/preview", json={"token": token})
            )
        assert preview["requires_new_password"] is True
        assert token not in caplog.text
        assert all(token not in str(getattr(r, "ctx", "")) for r in caplog.records)


async def test_invitation_accept_cannot_be_used_to_guess_a_password(app) -> None:
    """F-03: a school can invite any email, so accepting must not bypass the sign-in limit."""
    victim = await seed_user(email=rand_email("victim"))
    async with make_client(app) as admin:
        await build_world(admin)
        r = await admin.post(
            f"{V1}/school/members",
            json={"full_name": "Any Name", "role": "teacher", "email": victim.email},
        )
        assert r.status_code == 201, r.text
    async with make_client(app) as dev:
        box = (await dev.get(f"{V1}/dev/outbox/email", params={"email": victim.email})).json()
    token = box[0]["body"].split("#token=")[1].split()[0]
    codes = []
    for i in range(12):
        async with make_client(app) as c:  # a new IP address every time
            r = await c.post(
                f"{V1}/auth/invitations/accept",
                json={"token": token, "password": f"guess-{i}-xxxx"},
            )
            codes.append(r.status_code)
    assert codes[-1] == 429, codes


async def test_password_reset_invalidates_every_other_reset_link(app) -> None:
    """F-04"""
    u = await seed_user(email=rand_email("reset"))
    first, second = new_token(), new_token()
    async with scoped_session(scope="identity") as db:
        for t in (first, second):
            db.add(
                AccountToken(
                    user_id=u.user_id,
                    purpose="password_reset",
                    token_hash=token_hash(t),
                    expires_at=datetime.now(UTC) + timedelta(minutes=30),
                )
            )
    async with make_client(app) as c:
        good = {"token": second, "password": "a brand new passphrase"}
        assert (await c.post(f"{V1}/auth/password/reset", json=good)).status_code == 200
        replay = {"token": first, "password": "attacker passphrase 1"}
        assert (await c.post(f"{V1}/auth/password/reset", json=replay)).status_code == 404


async def test_a_whole_school_can_sign_in_from_one_address(app) -> None:
    """F-05: schools and Indian mobile carriers put many people behind one IP address.
    Successful sign-ins and refreshes must not use up the per-IP abuse budget."""
    u = await seed_user(email=rand_email("nat"))
    school = await seed_school()
    await add_membership(u, school, "teacher")
    async with make_client(app) as c:
        for i in range(34):
            r = await c.post(
                f"{V1}/auth/login",
                json={"identifier": u.email, "password": PASSWORD, "client": "mobile"},
            )
            assert r.status_code == 200, f"sign-in {i + 1} from one address: {r.status_code}"
        refresh = r.json()["tokens"]["refresh_token"]
        for i in range(130):
            r = await c.post(f"{V1}/auth/refresh", json={"refresh_token": refresh})
            assert r.status_code == 200, f"refresh {i + 1} from one address: {r.status_code}"
            refresh = r.json()["tokens"]["refresh_token"]


async def test_bad_refresh_tokens_are_still_limited_per_address(app) -> None:
    """F-05 (the other half): guessing stays limited."""
    async with make_client(app) as c:
        codes = [
            (await c.post(f"{V1}/auth/refresh", json={"refresh_token": new_token()})).status_code
            for _ in range(125)
        ]
    assert codes[0] == 401 and codes[-1] == 429


async def test_non_ascii_csrf_header_is_refused_cleanly(app) -> None:
    """F-06"""
    async with make_client(app) as admin:
        await build_world(admin)
        r = await admin.post(f"{V1}/auth/logout-all", headers={"x-csrf-token": b"\xe9\xe9"})
        assert r.status_code == 403


async def test_denied_requests_are_audited(app) -> None:
    """F-07: a signed-in person trying something they may not do leaves an audit record."""
    async with make_client(app) as admin, make_client(app) as t, make_client(app) as o:
        w = await build_world(admin)
        await as_teacher(t, w.teacher)
        assert (await t.get(f"{V1}/school/students")).status_code == 403
        await as_teacher(o, w.outsider_teacher)
        assert (await o.get(f"{V1}/reports/class-list?section_id={w.section_a}")).status_code == 403
        rows = (await ok(await admin.get(f"{V1}/school/audit?action=authz.denied")))["items"]
    assert {r["outcome"] for r in rows} == {"denied"}
    assert {str(w.teacher.user_id), str(w.outsider_teacher.user_id)} <= {
        r["actor_user_id"] for r in rows
    }
    assert any(r["metadata"].get("route") == "GET /api/v1/school/students" for r in rows)


# ---- logging and malformed input -----------------------------------------------------------


async def test_database_errors_never_log_personal_data(app) -> None:
    """F-08: exception text from the driver contains bound parameters and key values."""
    record = None
    try:
        async with scoped_session(scope="platform") as db:
            await db.execute(
                text("INSERT INTO users (full_name, phone, status) VALUES (:n, :p, 'nope')"),
                {"n": "Secret Child Name", "p": "+919812345678"},
            )
    except Exception as exc:
        record = logging.LogRecord(
            "t", logging.ERROR, "f", 1, "unhandled_error", (), (type(exc), exc, exc.__traceback__)
        )
    assert record is not None
    line = JsonFormatter().format(record)
    assert "Secret Child Name" not in line and "9812345678" not in line
    assert "ck_users_status_valid" in line  # still diagnosable


async def test_malformed_input_is_a_client_error_not_a_crash(app) -> None:
    """F-09"""
    async with make_client(app) as admin, make_client(app) as st:
        w = await build_world(admin)
        nul = await admin.post(
            f"{V1}/school/students", json={"full_name": "Ravi Teja", "address": "a\x00b"}
        )
        assert nul.status_code == 422, nul.status_code
        head = "full_name,class,section,roll_number,address\n"
        for label, body in {
            "nul byte": head + "Ravi Teja,,,,x\x00y\n",
            "superscript digit": head + "Ravi Teja,Class 6,A,²,\n",
            "huge field": head + "Ravi Teja,,,," + "x" * 140_000 + "\n",
            "unclosed quote": head + '"Ravi Teja,,,,\n' + "Another Name,,,,\n" * 9000,
        }.items():
            r = await admin.post(f"{V1}/school/students/import/preview", json={"csv_text": body})
            assert r.status_code in (201, 422), f"{label}: {r.status_code}"
            if r.status_code == 201:
                assert r.json()["valid_rows"] == 0, label
        for path in (
            f"{V1}/reports/attendance/monthly?section_id={w.section_a}&month=0000-01",
            f"{V1}/reports/attendance/class-summary?to=0001-01-01",
            f"{V1}/attendance/sections/{w.section_a}/summary?to=0001-01-01",
        ):
            assert (await admin.get(path)).status_code == 422, path
        await as_student(st, w)
        r = await st.post(
            f"{V1}/attendance/qr/check-in",
            json={"token": f"SOSQR1.{uuid.uuid4().hex}.1.é"},
        )
        assert r.status_code == 400
        s = await ok(
            await admin.post(
                f"{V1}/attendance/sessions", json={"section_id": w.section_a, "mode": "qr"}
            )
        )
        r = await st.post(
            f"{V1}/attendance/qr/check-in",
            json={"token": f"SOSQR1.{uuid.UUID(s['id']).hex}.1.ééé"},
        )
        assert r.status_code == 400


async def test_oversized_bodies_are_refused_before_parsing(app) -> None:
    """F-10: including chunked bodies that declare no length."""

    async def chunks():  # type: ignore[no-untyped-def]
        for _ in range(40):
            yield b"x" * 100_000

    async with make_client(app) as c:
        r = await c.post(f"{V1}/auth/login", content=b'{"identifier":"' + b"x" * 3_000_000)
        assert r.status_code == 413
        r = await c.post(f"{V1}/auth/login", content=chunks())
        assert r.status_code == 413


async def test_a_trusted_proxy_range_yields_the_real_client_address(app, monkeypatch) -> None:
    """F-11: load balancers have changing addresses inside a subnet, not one fixed IP."""
    from types import SimpleNamespace

    from app.core import net

    s = get_settings().model_copy(update={"trusted_proxies": ["10.0.0.0/16", "127.0.0.1"]})
    monkeypatch.setattr(net, "get_settings", lambda: s)

    def req(peer: str, xff: str):  # type: ignore[no-untyped-def]
        return SimpleNamespace(
            client=SimpleNamespace(host=peer), headers={"x-forwarded-for": xff} if xff else {}
        )

    assert net.client_ip(req("10.0.3.7", "203.0.113.9, 10.0.1.2")) == "203.0.113.9"
    assert net.client_ip(req("10.0.3.7", "1.1.1.1, 203.0.113.9")) == "203.0.113.9"  # no spoofing
    assert net.client_ip(req("198.51.100.1", "203.0.113.9")) == "198.51.100.1"
    assert net.client_ip(req("10.0.3.7", "not-an-address")) == "10.0.3.7"


def test_production_refuses_unsafe_configuration() -> None:
    """F-12"""
    good = {
        "environment": "production",
        "database_url": "postgresql+asyncpg://schoolos_app:x@db.internal/schoolos?ssl=require",
        "migration_database_url": None,
        "redis_url": "rediss://:pw@cache.internal:6379/0",
        "secret_key": secrets.token_urlsafe(48),
        "web_app_url": "https://app.example.org",
        "sms_provider": "msg91",
        "msg91_auth_key": "k",
        "msg91_sender_id": "SCHLOS",
        "msg91_templates": {"parent_login_otp": "t"},
        "email_provider": "disabled",
        "whatsapp_provider": "disabled",
        "public_api_url": "https://api.example.org",
        "cors_origins": [],
    }
    Settings(_env_file=None, **good)  # type: ignore[arg-type]
    for bad in (
        {"web_app_url": "http://app.example.org"},
        {"public_api_url": "http://api.example.org"},
        {"whatsapp_provider": "development"},
        {"email_provider": "development"},
        {"redis_url": "redis://cache.internal:6379/0"},
        {"cors_origins": ["http://app.example.org"]},
        {"trusted_proxies": ["0.0.0.0/0"]},
        {"trusted_proxies": ["alb"]},
    ):
        with pytest.raises(ValueError):
            Settings(_env_file=None, **{**good, **bad})  # type: ignore[arg-type]


def test_configuration_errors_never_print_secrets() -> None:
    """F-24: a failed start is logged, so the message must not contain the configuration."""
    with pytest.raises(ValueError) as caught:
        Settings(
            _env_file=None,  # type: ignore[call-arg]
            environment="production",
            database_url="postgresql+asyncpg://u:hunter2-db-password@db/x",  # type: ignore[arg-type]
            secret_key="short-secret-value",  # type: ignore[arg-type]
        )
    assert "hunter2" not in str(caught.value) and "short-secret" not in str(caught.value)


# ---- tenancy and privacy -------------------------------------------------------------------


async def test_a_revoked_guardian_sees_nothing_about_the_child(app) -> None:
    """F-13: old leave requests must not reveal the child's current class to a revoked guardian."""
    async with make_client(app) as admin, make_client(app) as p:
        w = await build_world(admin)
        await as_parent(p, w)
        day = str(school_today() + timedelta(days=3))
        lr = await ok(
            await p.post(
                f"{V1}/leave",
                json={
                    "kind": "student",
                    "student_id": w.students[0],
                    "category": "family",
                    "starts_on": day,
                    "ends_on": day,
                    "reason": "Family function",
                },
            ),
            201,
        )
        links = await ok(await admin.get(f"{V1}/school/guardian-links?student_id={w.students[0]}"))
        await ok(
            await admin.post(
                f"{V1}/school/guardian-links/{links[0]['id']}/revoke",
                json={"reason": "Court order"},
            )
        )
        assert await ok(await p.get(f"{V1}/leave")) == []
        assert await ok(await p.get(f"{V1}/leave?mine=true")) == []
        assert (await p.post(f"{V1}/leave/{lr['id']}/cancel")).status_code == 404


async def test_abandoned_import_previews_are_erased(app) -> None:
    """F-14: a preview holds a full copy of children's data and must not outlive its expiry."""
    async with make_client(app) as admin:
        w = await build_world(admin)
        body = {"csv_text": "full_name,address\nRavi Teja,12 Temple Street\n"}
        b = await ok(await admin.post(f"{V1}/school/students/import/preview", json=body), 201)
        async with scoped_session(school_id=w.school) as db:
            await db.execute(
                text("UPDATE import_batches SET expires_at = now() - interval '1 hour'")
            )
        await ok(await admin.post(f"{V1}/school/students/import/preview", json=body), 201)
        async with scoped_session(school_id=w.school) as db:
            row = (
                await db.execute(
                    text("SELECT status, rows IS NULL FROM import_batches WHERE id = :i"),
                    {"i": b["id"]},
                )
            ).one()
    assert tuple(row) == ("discarded", True)


def test_photo_stripping_drops_data_after_the_image() -> None:
    """F-15: phones append a second image or video, with its own GPS EXIF, after the JPEG ends."""
    sos = b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00"
    scan = b"\x12\x34\xff\x00\x56\xff\xd0\x78"
    jpeg = b"\xff\xd8\xff\xdb\x00\x04\x00\x01" + sos + scan
    second_scan = b"\xff\xe1\x00\x08Exif\x00\x00" + sos + b"\x01\x02"
    trailer = b"\xff\xd8\xff\xe1\x00\x0eExif\x00\x00GPS!" + b"\xff\xd9" + b"MotionPhoto_Data"
    out = images.strip_metadata(jpeg + second_scan + b"\xff\xd9" + trailer, "image/jpeg")
    assert out == jpeg + sos + b"\x01\x02" + b"\xff\xd9"
    with pytest.raises(images.ImageMetadataError):
        images.strip_metadata(jpeg, "image/jpeg")  # truncated: no end marker


# ---- integrity under concurrency -------------------------------------------------------------


async def test_two_admins_cannot_remove_each_other_at_once(app) -> None:
    """F-16: the last-administrator rule must hold under concurrency."""
    for _ in range(6):
        school = await seed_school()
        a, b = await seed_member(school, "school_admin"), await seed_member(school, "school_admin")
        ma, mb = a.memberships["school_admin"], b.memberships["school_admin"]
        async with make_client(app) as ca, make_client(app) as cb:
            await login(ca, a)
            await use_school(ca, ma)
            await login(cb, b)
            await use_school(cb, mb)
            await asyncio.gather(
                ca.post(f"{V1}/school/members/{mb}/suspend"),
                cb.post(f"{V1}/school/members/{ma}/suspend"),
            )
        async with scoped_session(school_id=school) as db:
            left = (
                await db.execute(
                    text(
                        "SELECT count(*) FROM memberships "
                        "WHERE role = 'school_admin' AND status = 'active'"
                    )
                )
            ).scalar_one()
        assert left >= 1, "the school was left without an administrator"


async def _draft_with_slot(admin, w) -> tuple[str, str]:  # type: ignore[no-untyped-def]
    period = await ok(
        await admin.post(
            f"{V1}/school/timetable/periods",
            json={"sequence": 1, "name": "P1", "starts_at": "09:00", "ends_at": "09:40"},
        ),
        201,
    )
    v = await ok(await admin.post(f"{V1}/school/timetable/versions", json={"name": "Draft"}), 201)
    slots = [
        await ok(
            await admin.post(
                f"{V1}/school/timetable/versions/{v['id']}/slots",
                json={
                    "weekday": day,
                    "period_id": period["id"],
                    "section_id": w.section_a,
                    "subject_id": w.subjects[0],
                    "teacher_membership_id": str(w.teacher.memberships["teacher"]),
                },
            ),
            201,
        )
        for day in (1, 2)
    ]
    return v["id"], slots[0]["id"]


@pytest.mark.parametrize("via", ["api", "sql"])
async def test_a_lesson_cannot_change_while_its_timetable_is_being_published(app, via) -> None:
    """F-17: publishing and editing at the same moment must not alter the published version."""
    async with make_client(app) as admin:
        w = await build_world(admin)
        version, slot = await _draft_with_slot(admin, w)

        async def delete_sql() -> None:
            async with scoped_session(school_id=w.school) as db:
                await db.execute(text("DELETE FROM timetable_slots WHERE id = :i"), {"i": slot})

        async with scoped_session(school_id=w.school) as publishing:
            await publishing.execute(
                text(
                    "UPDATE timetable_versions SET status = 'published', published_at = now(), "
                    "published_by = :u WHERE id = :v"
                ),
                {"u": str(w.admin.user_id), "v": version},
            )
            task = asyncio.create_task(
                admin.delete(f"{V1}/school/timetable/slots/{slot}")
                if via == "api"
                else delete_sql()  # type: ignore[arg-type]
            )
            await asyncio.sleep(0.7)
        result = (await asyncio.gather(task, return_exceptions=True))[0]
        if via == "api":
            assert result.status_code == 409, result.status_code
        async with scoped_session(school_id=w.school) as db:
            n = (
                await db.execute(
                    text("SELECT count(*) FROM timetable_slots WHERE version_id = :v"),
                    {"v": version},
                )
            ).scalar_one()
        assert n == 2, "a published timetable lost a lesson"


async def test_a_published_timetable_cannot_return_to_draft(app) -> None:
    """F-17 (database): otherwise the slot guard could be bypassed by reopening the version."""
    async with make_client(app) as admin:
        w = await build_world(admin)
        version, _ = await _draft_with_slot(admin, w)
        await ok(await admin.post(f"{V1}/school/timetable/versions/{version}/publish", json={}))
    with pytest.raises(Exception, match="timetable version"):
        async with scoped_session(school_id=w.school) as db:
            await db.execute(
                text("UPDATE timetable_versions SET status = 'draft' WHERE id = :v"),
                {"v": version},
            )


async def test_section_capacity_holds_for_promotion_and_concurrent_enrolment(app) -> None:
    """F-18"""
    async with make_client(app) as admin:
        w = await build_world(admin)
        small = await ok(
            await admin.post(
                f"{V1}/school/sections", json={"class_id": w.class_id, "name": "C", "capacity": 1}
            ),
            201,
        )
        rs = await asyncio.gather(
            *(
                admin.post(
                    f"{V1}/school/students",
                    json={
                        "full_name": f"Seat Seeker {c}",
                        "section_id": small["id"],
                        "admission_number": f"SEAT-{c}",
                    },
                )
                for c in "ABCDEF"
            )
        )
        assert sorted(r.status_code for r in rs) == [201] + [409] * 5
        nxt = await ok(
            await admin.post(
                f"{V1}/school/academic-years",
                json={
                    "name": "Next",
                    "starts_on": str(school_today() + timedelta(days=210)),
                    "ends_on": str(school_today() + timedelta(days=500)),
                },
            ),
            201,
        )
        tiny = await ok(
            await admin.post(
                f"{V1}/school/sections",
                json={
                    "class_id": w.class_id,
                    "name": "A",
                    "capacity": 2,
                    "academic_year_id": nxt["id"],
                },
            ),
            201,
        )
        body = {
            "from_section_id": w.section_a,
            "to_section_id": tiny["id"],
            "student_ids": w.students[:3],
            "outcome": "promoted",
        }
        r = await admin.post(f"{V1}/school/students/promote", json=body)
        assert r.status_code == 409 and r.json()["error"]["code"] == "section_full"
        out = await ok(
            await admin.post(
                f"{V1}/school/students/promote", json={**body, "student_ids": w.students[:2]}
            )
        )
        assert out["moved"] == 2


async def test_teachers_cannot_rewrite_an_old_register_left_open(app) -> None:
    """F-19: the 7-day limit must not be avoided by never closing a register."""
    old = str(school_today() - timedelta(days=30))
    async with make_client(app) as admin, make_client(app) as t:
        w = await build_world(admin)
        s = await ok(
            await admin.post(
                f"{V1}/attendance/sessions", json={"section_id": w.section_a, "session_date": old}
            )
        )
        marks = {"records": [{"student_id": w.students[0], "status": "absent"}]}
        await ok(await admin.put(f"{V1}/attendance/sessions/{s['id']}/records", json=marks))
        await as_teacher(t, w.teacher)
        detail = await ok(await t.get(f"{V1}/attendance/sessions/{s['id']}"))
        assert detail["can_edit"] is False
        marks["records"][0]["status"] = "present"
        r = await t.put(f"{V1}/attendance/sessions/{s['id']}/records", json=marks)
        assert r.status_code == 403
        r = await t.post(f"{V1}/attendance/sessions/{s['id']}/close", json={})
        assert r.status_code == 403
        await ok(await admin.post(f"{V1}/attendance/sessions/{s['id']}/close", json={}))


async def test_every_change_to_a_closed_register_keeps_its_reason(app) -> None:
    """F-20: adding a missing mark or editing a note asked for a reason, then discarded it."""
    async with make_client(app) as admin:
        w = await build_world(admin)
        s = await ok(
            await admin.post(f"{V1}/attendance/sessions", json={"section_id": w.section_a})
        )
        await ok(
            await admin.post(
                f"{V1}/attendance/sessions/{s['id']}/close", json={"mark_unmarked_absent": False}
            )
        )
        await ok(
            await admin.put(
                f"{V1}/attendance/sessions/{s['id']}/records",
                json={
                    "records": [{"student_id": w.students[0], "status": "present"}],
                    "reason": "Was at the office",
                },
            )
        )
        rows = (await ok(await admin.get(f"{V1}/school/audit?action=attendance.marked")))["items"]
    assert rows[0]["metadata"]["reason"] == "Was at the office"
    assert rows[0]["metadata"]["added"] == 1


async def test_concurrent_leave_requests_cannot_overlap(app) -> None:
    """F-21"""
    async with make_client(app) as admin, make_client(app) as p:
        w = await build_world(admin)
        await as_parent(p, w)
        day = str(school_today() + timedelta(days=5))
        body = {
            "kind": "student",
            "student_id": w.students[0],
            "category": "sick",
            "starts_on": day,
            "ends_on": day,
            "reason": "Fever",
        }
        rs = await asyncio.gather(*(p.post(f"{V1}/leave", json=body) for _ in range(6)))
    assert sorted(r.status_code for r in rs) == [201] + [409] * 5


async def test_one_sign_in_maps_to_one_student(app) -> None:
    """F-22 (database)"""
    async with make_client(app) as admin:
        w = await build_world(admin)
    with pytest.raises(Exception, match="uq_students_user"):
        async with scoped_session(school_id=w.school) as db:
            await db.execute(
                text("UPDATE students SET user_id = :u WHERE id = :s"),
                {"u": str(w.student_person.user_id), "s": w.students[1]},
            )


async def test_a_school_cannot_lift_its_own_suspension(app) -> None:
    """F-23 (database): school status belongs to the platform, whatever the code does."""
    school = await seed_school(status="suspended")
    with pytest.raises(Exception, match="school status"):
        async with scoped_session(school_id=school) as db:
            await db.execute(
                text("UPDATE schools SET status = 'active' WHERE id = :s"), {"s": str(school)}
            )


async def test_photo_upload_still_round_trips(app) -> None:
    """Guards F-15's stricter parser against rejecting an ordinary JPEG."""
    jpeg = (
        b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00\x12\x34\xff\xd9"
    )
    async with make_client(app) as admin:
        w = await build_world(admin)
        body = {"content_base64": base64.b64encode(jpeg).decode()}
        await ok(await admin.put(f"{V1}/school/students/{w.students[0]}/photo", json=body))
        r = await admin.get(f"{V1}/school/students/{w.students[0]}/photo")
        assert r.content == jpeg


async def test_rate_limit_refund_never_goes_below_zero() -> None:
    name, who = "t_refund", secrets.token_hex(4)
    await ratelimit.refund(name, who)
    assert (await ratelimit.hit(name, who, 1, 60)).count == 1


async def test_leave_approved_while_a_register_is_closing_still_excuses(app) -> None:
    """F-25: approving leave and closing the register at the same moment must agree."""
    async with make_client(app) as admin, make_client(app) as p:
        w = await build_world(admin)
        await as_parent(p, w)
        day = school_today()
        s = await ok(
            await admin.post(f"{V1}/attendance/sessions", json={"section_id": w.section_a})
        )
        lr = await ok(
            await p.post(
                f"{V1}/leave",
                json={
                    "kind": "student",
                    "student_id": w.students[0],
                    "category": "sick",
                    "starts_on": str(day),
                    "ends_on": str(day),
                    "reason": "Fever",
                },
            ),
            201,
        )
        async with scoped_session(school_id=w.school) as closing:  # as close_session does
            await closing.execute(
                text("SELECT 1 FROM attendance_sessions WHERE id = :i FOR UPDATE"), {"i": s["id"]}
            )
            await closing.execute(
                text(
                    "INSERT INTO attendance_records (school_id, session_id, student_id, status, "
                    "source, marked_by_user_id) VALUES (:s, :i, :st, 'absent', 'auto_absent', :u)"
                ),
                {
                    "s": str(w.school),
                    "i": s["id"],
                    "st": w.students[0],
                    "u": str(w.admin.user_id),
                },
            )
            task = asyncio.create_task(
                admin.post(f"{V1}/leave/{lr['id']}/decide", json={"decision": "approve"})
            )
            await asyncio.sleep(0.5)
        await ok(await task)
        detail = await ok(await admin.get(f"{V1}/attendance/sessions/{s['id']}"))
    mark = next(e for e in detail["roster"] if e["student_id"] == w.students[0])
    assert mark["record"]["status"] == "excused"


async def test_query_counts_do_not_grow_with_the_school(app) -> None:
    """F-26: these screens ran one or more queries per section, per request or per row."""
    from sqlalchemy import event

    from app.db.session import get_engine

    statements = [0]

    def count(*_: object) -> None:
        statements[0] += 1

    async with make_client(app) as admin:
        w = await build_world(admin)
        for i in range(12):
            await ok(
                await admin.post(
                    f"{V1}/school/sections", json={"class_id": w.class_id, "name": f"X{i}"}
                ),
                201,
            )
        rows = "".join(f"Bulk Child {i},Class 6,X{i % 12}\n" for i in range(120))
        b = await ok(
            await admin.post(
                f"{V1}/school/students/import/preview",
                json={"csv_text": "full_name,class,section\n" + rows},
            ),
            201,
        )
        engine = get_engine().sync_engine
        event.listen(engine, "before_cursor_execute", count)
        try:
            for method, path in (
                ("POST", f"/school/students/import/{b['id']}/commit"),
                ("GET", "/dashboard/admin"),
                ("GET", "/attendance/overview"),
                ("GET", "/reports/attendance/daily"),
                ("GET", "/reports/attendance/class-summary"),
                ("GET", "/reports/attendance/absence"),
                ("GET", "/school/classes"),
            ):
                statements[0] = 0
                out = await ok(await admin.request(method, V1 + path))
                assert statements[0] <= 45, f"{path}: {statements[0]} statements"
                if method == "POST":
                    assert out["summary"]["created"] == out["summary"]["enrolled"] == 120
        finally:
            event.remove(engine, "before_cursor_execute", count)


async def test_automatic_numbers_avoid_numbers_given_in_the_same_file(app) -> None:
    """Batch allocation must not collide with explicit numbers further down the file."""
    async with make_client(app) as admin:
        await build_world(admin)
        one = await ok(
            await admin.post(f"{V1}/school/students", json={"full_name": "Probe Child"}), 201
        )
        prefix = one["admission_number"].rstrip("0123456789")
        digits = one["admission_number"][len(prefix) :]
        taken = f"{prefix}{str(int(digits) + 1).zfill(len(digits))}"
        csv = f"admission_number,full_name\n,First Child\n,Second Child\n{taken},Third Child\n"
        b = await ok(
            await admin.post(f"{V1}/school/students/import/preview", json={"csv_text": csv}), 201
        )
        out = await ok(await admin.post(f"{V1}/school/students/import/{b['id']}/commit"))
        assert out["summary"]["created"] == 3


async def test_retention_job_erases_only_expired_data(app) -> None:
    from app.services.retention import purge_expired

    async with make_client(app) as admin:
        w = await build_world(admin)
        body = {"csv_text": "full_name,address\nRavi Teja,12 Temple Street\n"}
        old = await ok(await admin.post(f"{V1}/school/students/import/preview", json=body), 201)
        new = await ok(await admin.post(f"{V1}/school/students/import/preview", json=body), 201)
        async with scoped_session(school_id=w.school) as db:
            await db.execute(
                text(
                    "UPDATE import_batches SET expires_at = now() - interval '1 hour' WHERE id = :i"
                ),
                {"i": old["id"]},
            )
        assert (await purge_expired())["import_previews"] >= 1
        async with scoped_session(school_id=w.school) as db:
            rows = dict(
                (await db.execute(text("SELECT id::text, rows IS NULL FROM import_batches"))).all()
            )
    assert rows == {old["id"]: True, new["id"]: False}


async def test_every_tenant_table_is_isolated_in_the_catalogue() -> None:
    """Catalogue-wide, so a table added later can't be forgotten."""
    from tests.helpers import owner_sql

    unforced = await owner_sql(
        "SELECT relname FROM pg_class WHERE relkind IN ('r', 'p') "
        "AND relnamespace = 'public'::regnamespace AND relname <> 'alembic_version' "
        "AND NOT (relrowsecurity AND relforcerowsecurity)"
    )
    assert unforced == []
    unscoped = await owner_sql(
        "SELECT t.table_name FROM information_schema.columns t JOIN pg_class c "
        "ON c.relname = t.table_name AND c.relkind = 'r' WHERE t.table_schema = 'public' "
        "AND t.column_name = 'school_id' AND t.table_name NOT IN "
        "('school_applications', 'platform_audit_events') AND NOT EXISTS (SELECT 1 FROM "
        "pg_policies p WHERE p.tablename = t.table_name AND p.qual LIKE '%current_school_id()%')"
    )
    assert unscoped == []
    role = await owner_sql(
        "SELECT rolsuper, rolbypassrls, rolcreaterole FROM pg_roles WHERE rolname = 'schoolos_app'"
    )
    assert [tuple(r) for r in role] == [(False, False, False)]


async def test_a_closed_years_bell_schedule_is_frozen(app) -> None:
    """F-27: registers of a closed year refer to its periods."""
    async with make_client(app) as admin:
        w = await build_world(admin)
        period = await ok(
            await admin.post(
                f"{V1}/school/timetable/periods",
                json={
                    "academic_year_id": w.year["id"],
                    "name": "Frozen",
                    "sequence": 29,
                    "starts_at": "21:00",
                    "ends_at": "21:30",
                },
            ),
            201,
        )
        await ok(await admin.post(f"{V1}/school/academic-years/{w.year['id']}/close"))
        r = await admin.patch(
            f"{V1}/school/timetable/periods/{period['id']}", json={"name": "Renamed"}
        )
        assert r.status_code == 409 and r.json()["error"]["code"] == "year_closed"


async def test_disabled_email_never_claims_a_link_was_sent(app, monkeypatch) -> None:
    """F-28"""
    from app.api.v1 import auth as auth_api

    s = get_settings().model_copy(update={"email_provider": "disabled"})
    monkeypatch.setattr(auth_api, "get_settings", lambda: s)
    u = await seed_user(email=rand_email("nomail"))
    async with make_client(app) as c:
        replies = []
        for email in (u.email, rand_email("nobody")):
            r = await c.post(f"{V1}/auth/password/forgot", json={"email": email})
            assert r.status_code == 202
            replies.append(r.json())
    assert replies[0] == replies[1] and replies[0]["status"] == "unavailable"


async def test_counts_include_a_student_who_left_after_being_marked(app) -> None:
    """F-30: the day's totals said "2 of 1 marked" after a same-day transfer."""
    async with make_client(app) as admin:
        w = await build_world(admin)
        opened = await ok(
            await admin.post(f"{V1}/attendance/sessions", json={"section_id": w.section_a})
        )
        marks = [
            {"student_id": e["student_id"], "status": "present"}
            for e in (await ok(await admin.get(f"{V1}/attendance/sessions/{opened['id']}")))[
                "roster"
            ]
        ]
        await ok(
            await admin.put(
                f"{V1}/attendance/sessions/{opened['id']}/records", json={"records": marks}
            )
        )
        await ok(
            await admin.post(
                f"{V1}/school/students/{marks[0]['student_id']}/lifecycle",
                json={"action": "transfer", "reason": "Moved to another town"},
            )
        )
        rows = (await ok(await admin.get(f"{V1}/attendance/overview")))["rows"]
        row = next(r for r in rows if r["section_id"] == w.section_a)
        assert row["counts"]["marked"] == row["counts"]["total"] == row["student_count"]
        assert row["student_count"] == len(marks)
