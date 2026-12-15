"""C. School registration → review → approval/rejection → activation → suspension."""

import secrets

import pyotp
import pytest

from app.integrations.email import read_outbox
from tests.helpers import PASSWORD, login, make_client, owner_sql, rand_email, seed_platform_admin

pytestmark = pytest.mark.db


def application(**overrides):  # type: ignore[no-untyped-def]
    body = {
        "school_name": f"Green Valley Public School {secrets.token_hex(3)}",
        "address_line1": "12 Lake Road",
        "city": "Hyderabad",
        "state": "Telangana",
        "postal_code": "500081",
        "board": "CBSE",
        "contact_name": "Asha Rao",
        "contact_role": "Principal",
        "contact_email": rand_email("principal"),
        "contact_phone": "9876543210",
        "authorised": True,
    }
    body.update(overrides)
    return body


async def _submit(app, body):  # type: ignore[no-untyped-def]
    async with make_client(app) as c:
        return await c.post("/api/v1/public/school-applications", json=body)


async def _find(c, reference):  # type: ignore[no-untyped-def]
    items = (await c.get("/api/v1/platform/applications", params={"q": reference})).json()["items"]
    assert len(items) == 1
    return items[0]


async def test_submission_creates_pending_application_only(app) -> None:
    body = application()
    r = await _submit(app, body)
    assert r.status_code == 201
    receipt = r.json()
    assert receipt["status"] == "pending" and receipt["reference_code"].startswith("SOS-")
    assert "set-cookie" not in r.headers  # no session, no account, no access
    rows = await owner_sql(
        "SELECT count(*) FROM users WHERE email = :e",
        {"e": body["contact_email"]},
        scope="platform",
    )
    assert rows[0][0] == 0
    async with make_client(app) as c:
        s = await c.post(
            "/api/v1/public/school-applications/status",
            json={
                "reference_code": receipt["reference_code"],
                "contact_email": body["contact_email"],
            },
        )
        assert s.status_code == 200 and s.json()["status"] == "pending"
        s = await c.post(
            "/api/v1/public/school-applications/status",
            json={"reference_code": receipt["reference_code"], "contact_email": rand_email()},
        )
        assert s.status_code == 404


async def test_validation_errors(app) -> None:
    r = await _submit(
        app,
        application(postal_code="12", contact_phone="123", authorised=False, contact_email="nope"),
    )
    assert r.status_code == 422
    fields = {tuple(d["loc"])[-1] for d in r.json()["error"]["details"]}
    assert {"postal_code", "contact_phone", "authorised", "contact_email"} <= fields
    assert "nope" not in r.text  # submitted values are never echoed


async def test_duplicate_and_conflicting_registrations(app) -> None:
    body = application(udise_code=f"{secrets.randbelow(10**11):011d}")
    assert (await _submit(app, body)).status_code == 201
    same_school = application(
        school_name=body["school_name"].upper() + "  ", postal_code=body["postal_code"]
    )
    assert (await _submit(app, same_school)).status_code == 409
    same_udise = application(udise_code=body["udise_code"])
    assert (await _submit(app, same_udise)).status_code == 409
    same_email = application(contact_email=body["contact_email"])
    r = await _submit(app, same_email)
    assert r.status_code == 409 and r.json()["error"]["code"] == "duplicate_application"


async def test_submission_rate_limited_per_ip(app) -> None:
    async with make_client(app) as c:
        codes = [
            (await c.post("/api/v1/public/school-applications", json=application())).status_code
            for _ in range(6)
        ]
    assert codes[:5] == [201] * 5 and codes[5] == 429


async def test_full_lifecycle_approval_to_active(app) -> None:
    body = application()
    reference = (await _submit(app, body)).json()["reference_code"]
    ops = await seed_platform_admin()
    async with make_client(app) as c:
        await login(c, ops)
        app_row = await _find(c, reference)
        detail = (await c.get(f"/api/v1/platform/applications/{app_row['id']}")).json()
        assert detail["contact_email"] == body["contact_email"]
        r = await c.post(
            f"/api/v1/platform/applications/{app_row['id']}/approve",
            json={"reason": "Verified by phone"},
        )
        assert r.status_code == 200, r.text
        result = r.json()
        assert (
            result["application"]["status"] == "approved" and result["invitation_delivered"] is True
        )
        assert result["activation_url"] is None
        school_id = result["school_id"]
        # Double approval is rejected.
        assert (
            await c.post(f"/api/v1/platform/applications/{app_row['id']}/approve", json={})
        ).status_code == 409
        assert (
            await c.post(
                f"/api/v1/platform/applications/{app_row['id']}/reject",
                json={"reason": "changed my mind"},
            )
        ).status_code == 409
        school = (await c.get(f"/api/v1/platform/schools/{school_id}")).json()
        assert school["status"] == "approved"

    # The applicant has no access until they accept the invitation.
    async with make_client(app) as c:
        r = await c.post(
            "/api/v1/auth/login", json={"identifier": body["contact_email"], "password": PASSWORD}
        )
        assert r.status_code == 401

    mail = await read_outbox(body["contact_email"])
    token = str(mail[0]["body"]).split("#token=")[1].split()[0]
    async with make_client(app) as c:
        preview = (await c.post("/api/v1/auth/invitations/preview", json={"token": token})).json()
        assert preview["role"] == "school_admin" and preview["requires_new_password"] is True
        assert (
            await c.post(
                "/api/v1/auth/invitations/accept", json={"token": token, "password": "password"}
            )
        ).status_code == 422
        assert (
            await c.post(
                "/api/v1/auth/invitations/accept", json={"token": token, "password": PASSWORD}
            )
        ).status_code == 200
        assert (
            await c.post(
                "/api/v1/auth/invitations/accept", json={"token": token, "password": PASSWORD}
            )
        ).status_code == 404  # single use

        # First sign-in requires TOTP enrolment (school admins must use MFA).
        login_body = (
            await c.post(
                "/api/v1/auth/login",
                json={"identifier": body["contact_email"], "password": PASSWORD},
            )
        ).json()
        assert login_body["status"] == "mfa_enrollment_required"
        enrol = (
            await c.post(
                "/api/v1/auth/mfa/enroll/start", json={"mfa_token": login_body["mfa_token"]}
            )
        ).json()
        r = await c.post(
            "/api/v1/auth/mfa/enroll/confirm",
            json={"mfa_token": login_body["mfa_token"], "code": pyotp.TOTP(enrol["secret"]).now()},
        )
        session = r.json()["session"]
        assert session["context"]["school_status"] == "approved"
        # Before setup only the setup permission is granted.
        assert session["permissions"] == ["school.settings.manage"]
        assert (await c.get("/api/v1/school/members")).status_code == 403

        setup = {
            "name": body["school_name"],
            "board": "CBSE",
            "address_line1": "12 Lake Road",
            "city": "Hyderabad",
            "state": "Telangana",
            "postal_code": "500081",
            "contact_email": body["contact_email"],
            "contact_phone": "9876543210",
        }
        r = await c.post("/api/v1/school/setup", json=setup)
        assert r.status_code == 200 and r.json()["status"] == "active"
        info = (await c.get("/api/v1/auth/session")).json()
        assert "school.staff.manage" in info["permissions"]
        assert (await c.get("/api/v1/school/members")).status_code == 200


async def test_rejection(app) -> None:
    reference = (await _submit(app, application())).json()["reference_code"]
    ops = await seed_platform_admin()
    async with make_client(app) as c:
        await login(c, ops)
        row = await _find(c, reference)
        assert (
            await c.post(f"/api/v1/platform/applications/{row['id']}/reject", json={"reason": "x"})
        ).status_code == 422
        r = await c.post(
            f"/api/v1/platform/applications/{row['id']}/reject",
            json={"reason": "Could not verify the school"},
        )
        assert r.status_code == 200 and r.json()["status"] == "rejected"
        assert (
            await c.post(f"/api/v1/platform/applications/{row['id']}/approve", json={})
        ).status_code == 409
    rows = await owner_sql(
        "SELECT count(*) FROM schools WHERE application_id = :a", {"a": row["id"]}, scope="platform"
    )
    assert rows[0][0] == 0


async def test_concurrent_approvals_create_one_school(app) -> None:
    import asyncio

    reference = (await _submit(app, application())).json()["reference_code"]
    ops1, ops2 = await seed_platform_admin(), await seed_platform_admin()
    async with make_client(app) as a, make_client(app) as b:
        await login(a, ops1)
        await login(b, ops2)
        row = await _find(a, reference)
        results = await asyncio.gather(
            a.post(f"/api/v1/platform/applications/{row['id']}/approve", json={}),
            b.post(f"/api/v1/platform/applications/{row['id']}/approve", json={}),
        )
    assert sorted(r.status_code for r in results) == [200, 409]
    rows = await owner_sql(
        "SELECT count(*) FROM schools WHERE application_id = :a", {"a": row["id"]}, scope="platform"
    )
    assert rows[0][0] == 1


async def test_suspension_and_reactivation(app) -> None:
    from tests.helpers import seed_member, seed_school

    school = await seed_school()
    admin = await seed_member(school, "school_admin")
    teacher = await seed_member(school, "teacher")
    ops = await seed_platform_admin()
    async with make_client(app) as ops_c, make_client(app) as admin_c, make_client(app) as t_c:
        await login(ops_c, ops)
        await login(admin_c, admin)
        await login(t_c, teacher)
        assert (await admin_c.get("/api/v1/school/members")).status_code == 200
        r = await ops_c.post(
            f"/api/v1/platform/schools/{school}/suspend", json={"reason": "Unpaid invoices"}
        )
        assert r.status_code == 200 and r.json()["status"] == "suspended"
        r = await admin_c.get("/api/v1/school/members")
        assert r.status_code == 403 and r.json()["error"]["code"] == "school_suspended"
        assert (await t_c.get("/api/v1/auth/session")).json()["permissions"] == []
        assert (
            await ops_c.post(
                f"/api/v1/platform/schools/{school}/suspend", json={"reason": "again please"}
            )
        ).status_code == 409
        r = await ops_c.post(f"/api/v1/platform/schools/{school}/reactivate", json={})
        assert r.status_code == 200 and r.json()["status"] == "active"
        assert (await admin_c.get("/api/v1/school/members")).status_code == 200


async def test_platform_lists_search_and_dashboard(app) -> None:
    reference = (await _submit(app, application(city="Warangal"))).json()["reference_code"]
    ops = await seed_platform_admin()
    async with make_client(app) as c:
        await login(c, ops)
        dash = (await c.get("/api/v1/platform/dashboard")).json()
        assert dash["applications_pending"] >= 1
        page = (
            await c.get(
                "/api/v1/platform/applications", params={"status": "pending", "page_size": 5}
            )
        ).json()
        assert page["page_size"] == 5 and page["total"] >= 1
        assert (await _find(c, reference))["city"] == "Warangal"
        assert (await c.get("/api/v1/platform/applications", params={"q": "%"})).status_code == 200
        assert (
            await c.get("/api/v1/platform/applications", params={"page_size": 1000})
        ).status_code == 422
