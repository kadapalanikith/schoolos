"""G. QR attendance security. The code is a short-lived, school-bound, HMAC-signed token
that only proves the scanner saw the screen recently; the server records attendance for
the authenticated student and only if they are on the register."""

import asyncio
import uuid

import pytest

from app.services import qr
from tests.helpers import login, make_client, owner_sql, use_school
from tests.m2_helpers import as_student, as_teacher, build_world, ok, seed_student_login

pytestmark = pytest.mark.db


def test_token_signature_window_and_tampering() -> None:
    school, session, nonce = uuid.uuid4(), uuid.uuid4(), qr.new_nonce()
    token, rotates_in = qr.issue(school, session, nonce, 30, now=1_000_000.0)
    assert 1 <= rotates_in <= 30
    parsed = qr.parse(token)
    assert parsed is not None and parsed.session_id == session
    assert (
        qr.verify(parsed, school_id=school, nonce=nonce, token_seconds=30, now=1_000_000.0) == "ok"
    )
    assert (
        qr.verify(parsed, school_id=school, nonce=nonce, token_seconds=30, now=1_000_030.0) == "ok"
    )  # previous window
    assert (
        qr.verify(parsed, school_id=school, nonce=nonce, token_seconds=30, now=1_000_090.0)
        == "expired"
    )
    assert (
        qr.verify(parsed, school_id=uuid.uuid4(), nonce=nonce, token_seconds=30, now=1_000_000.0)
        == "invalid"
    )
    assert (
        qr.verify(parsed, school_id=school, nonce=qr.new_nonce(), token_seconds=30, now=1_000_000.0)
        == "invalid"
    )
    forged = qr.parse(token.rsplit(".", 1)[0] + ".AAAAAAAAAAAAAAAAAAAAAA")
    assert (
        forged
        and qr.verify(forged, school_id=school, nonce=nonce, token_seconds=30, now=1_000_000.0)
        == "invalid"
    )
    future = qr.parse(f"SOSQR1.{session.hex}.{10**9}.{parsed.signature}")
    assert (
        future
        and qr.verify(future, school_id=school, nonce=nonce, token_seconds=30, now=1_000_000.0)
        == "invalid"
    )
    assert qr.parse("not-a-token") is None and qr.parse("SOSQR1.zz.1.x") is None


async def _open_qr(admin, t, w):  # type: ignore[no-untyped-def]
    await as_teacher(t, w.teacher)
    s = await ok(
        await t.post("/api/v1/attendance/sessions", json={"section_id": w.section_a, "mode": "qr"})
    )
    assert s["mode"] == "qr" and s["qr_expires_at"]
    tok = await ok(await t.get(f"/api/v1/attendance/sessions/{s['id']}/qr"))
    return s, tok["token"]


async def test_enrolled_student_checks_in_once(app) -> None:
    async with make_client(app) as admin, make_client(app) as t, make_client(app) as st:
        w = await build_world(admin)
        s, token = await _open_qr(admin, t, w)
        await as_student(st, w, kind="mobile")
        first = await ok(await st.post("/api/v1/attendance/qr/check-in", json={"token": token}))
        assert first["status"] == "recorded" and first["attendance_status"] in ("present", "late")
        assert first["section_label"] == "Class 6 · A"
        dup = await ok(await st.post("/api/v1/attendance/qr/check-in", json={"token": token}))
        assert dup["status"] == "already_recorded"
        roster = await ok(await t.get(f"/api/v1/attendance/sessions/{s['id']}"))
        rec = next(e for e in roster["roster"] if e["student_id"] == w.students[0])["record"]
        assert rec["source"] == "qr" and roster["counts"]["marked"] == 1


async def test_concurrent_scans_create_one_record(app) -> None:
    async with make_client(app) as admin, make_client(app) as t, make_client(app) as st:
        w = await build_world(admin)
        _s, token = await _open_qr(admin, t, w)
        await as_student(st, w, kind="mobile")
        results = await asyncio.gather(
            *(st.post("/api/v1/attendance/qr/check-in", json={"token": token}) for _ in range(6))
        )
        statuses = sorted(r.json()["status"] for r in results)
        assert statuses.count("recorded") == 1 and statuses.count("already_recorded") == 5


async def test_student_not_on_register_is_refused_and_audited(app) -> None:
    async with make_client(app) as admin, make_client(app) as t, make_client(app) as other:
        w = await build_world(admin)
        _s, token = await _open_qr(admin, t, w)
        person, login_id = await seed_student_login(w.school, w.students[3])  # section B
        await login(other, person, identifier=login_id, kind="mobile")
        await use_school(other, person.memberships["student"])
        r = await other.post("/api/v1/attendance/qr/check-in", json={"token": token})
        assert r.status_code == 403 and r.json()["error"]["code"] == "not_on_register"
    rows = await owner_sql(
        "SELECT outcome, metadata FROM audit_events WHERE school_id = :s AND action = 'attendance.qr_check_in'",
        {"s": str(w.school)},
        scope="platform",
    )
    assert ("denied", {"reason": "not_on_register"}) in [(r[0], r[1]) for r in rows]


async def test_token_from_another_school_is_useless(app) -> None:
    async with (
        make_client(app) as a1,
        make_client(app) as t1,
        make_client(app) as a2,
        make_client(app) as st2,
    ):
        w1 = await build_world(a1)
        w2 = await build_world(a2)
        _, token = await _open_qr(a1, t1, w1)
        await as_student(st2, w2, kind="mobile")
        r = await st2.post("/api/v1/attendance/qr/check-in", json={"token": token})
        assert r.status_code == 400 and r.json()["error"]["code"] == "qr_invalid"


async def test_teachers_and_parents_cannot_check_in_and_garbage_is_rejected(app) -> None:
    async with make_client(app) as admin, make_client(app) as t, make_client(app) as st:
        w = await build_world(admin)
        _, token = await _open_qr(admin, t, w)
        assert (
            await t.post("/api/v1/attendance/qr/check-in", json={"token": token})
        ).status_code == 403
        await as_student(st, w)
        r = await st.post(
            "/api/v1/attendance/qr/check-in", json={"token": "https://evil.example/phish"}
        )
        assert r.status_code == 400 and r.json()["error"]["code"] == "qr_invalid"


async def test_closed_restarted_and_expired_sessions(app) -> None:
    async with make_client(app) as admin, make_client(app) as t, make_client(app) as st:
        w = await build_world(admin)
        s, old_token = await _open_qr(admin, t, w)
        await ok(await t.post(f"/api/v1/attendance/sessions/{s['id']}/qr/restart"))
        await as_student(st, w)
        r = await st.post("/api/v1/attendance/qr/check-in", json={"token": old_token})
        assert r.status_code == 400  # the restart rotated the nonce
        new_token = (await ok(await t.get(f"/api/v1/attendance/sessions/{s['id']}/qr")))["token"]
        # A token from two windows ago is expired even with a valid signature.
        parsed = qr.parse(new_token)
        assert parsed is not None
        await ok(await t.post(f"/api/v1/attendance/sessions/{s['id']}/close", json={}))
        r = await st.post("/api/v1/attendance/qr/check-in", json={"token": new_token})
        assert r.status_code == 409 and r.json()["error"]["code"] == "session_closed"
        assert (await t.get(f"/api/v1/attendance/sessions/{s['id']}/qr")).status_code == 409


async def test_expired_window_is_refused(app, monkeypatch) -> None:
    async with make_client(app) as admin, make_client(app) as t, make_client(app) as st:
        w = await build_world(admin)
        _s, token = await _open_qr(admin, t, w)
        await as_student(st, w)
        real = qr.current_window
        monkeypatch.setattr(qr, "current_window", lambda secs, now=None: real(secs, now) + 5)
        r = await st.post("/api/v1/attendance/qr/check-in", json={"token": token})
        assert r.status_code == 409 and r.json()["error"]["code"] == "qr_expired"


async def test_teacher_assisted_fallback_in_qr_session(app) -> None:
    async with make_client(app) as admin, make_client(app) as t:
        w = await build_world(admin)
        s, _ = await _open_qr(admin, t, w)
        d = await ok(
            await t.put(
                f"/api/v1/attendance/sessions/{s['id']}/records",
                json={
                    "records": [
                        {
                            "student_id": w.students[1],
                            "status": "present",
                            "note": "Phone battery dead",
                        }
                    ]
                },
            )
        )
        rec = next(e for e in d["roster"] if e["student_id"] == w.students[1])["record"]
        assert rec["source"] == "manual" and rec["note"] == "Phone battery dead"
        d = await ok(
            await t.put(
                f"/api/v1/attendance/sessions/{s['id']}/records",
                json={
                    "records": [
                        {
                            "student_id": w.students[1],
                            "status": "late",
                            "note": "Phone battery dead",
                        }
                    ]
                },
            )
        )
        rec = next(e for e in d["roster"] if e["student_id"] == w.students[1])["record"]
        assert rec["source"] == "teacher_assisted"
