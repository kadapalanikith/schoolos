"""D. RBAC: central registry, deny-by-default, unauthorised roles, privilege escalation,
cross-school administration and platform restrictions."""

import json
import re
import uuid
from pathlib import Path

import pytest

from app.core.rbac import PERMISSIONS, ROLE_PERMISSIONS, Role, can_grant, permissions_for
from tests.helpers import (
    add_membership,
    login,
    login_parent,
    make_client,
    seed_member,
    seed_platform_admin,
    seed_school,
)

PUBLIC_ROUTES = {
    ("GET", "/api/v1/health/live"),
    ("GET", "/api/v1/health/ready"),
    ("POST", "/api/v1/public/school-applications"),
    ("POST", "/api/v1/public/school-applications/status"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/mfa/verify"),
    ("POST", "/api/v1/auth/mfa/enroll/start"),
    ("POST", "/api/v1/auth/mfa/enroll/confirm"),
    ("POST", "/api/v1/auth/otp/request"),
    ("POST", "/api/v1/auth/otp/verify"),
    ("POST", "/api/v1/auth/refresh"),
    ("POST", "/api/v1/auth/logout"),
    ("POST", "/api/v1/auth/invitations/preview"),
    ("POST", "/api/v1/auth/invitations/accept"),
    ("POST", "/api/v1/auth/account/activate"),
    ("POST", "/api/v1/auth/password/reset"),
    ("POST", "/api/v1/auth/password/forgot"),
    ("GET", "/api/v1/dev/outbox/sms"),
    ("GET", "/api/v1/dev/outbox/email"),
    ("GET", "/api/v1/dev/outbox/whatsapp"),
    ("GET", "/api/v1/dev/payments/{ref}"),
    ("POST", "/api/v1/dev/payments/{ref}"),
    # Providers have no session; each address checks a signature or shared secret itself.
    ("POST", "/api/v1/webhooks/payments/{school_id}/{account_id}"),
    ("POST", "/api/v1/webhooks/messaging/msg91"),
    ("GET", "/api/v1/webhooks/messaging/whatsapp"),
    ("POST", "/api/v1/webhooks/messaging/whatsapp"),
    ("POST", "/api/v1/webhooks/messaging/ses"),
}


def test_python_registry_matches_typescript_registry() -> None:
    ts = (Path(__file__).resolve().parents[3] / "packages/types/src/roles.ts").read_text(
        encoding="utf-8"
    )
    ts_perms = re.findall(
        r'^\s+"([a-z_.]+)",?$', ts.split("export const PERMISSIONS")[1].split("] as const")[0], re.M
    )
    assert tuple(ts_perms) == PERMISSIONS
    block = ts.split("export const ROLE_PERMISSIONS")[1].split("\n};")[0]
    for role in Role:
        m = re.search(rf"{role.value}: \[(.*?)\]", block, re.S)
        assert m, role
        assert set(json.loads("[" + m.group(1).strip().rstrip(",") + "]")) == set(
            ROLE_PERMISSIONS[role]
        ), role


def test_registry_is_deny_by_default_and_platform_isolated() -> None:
    assert all(set(v) <= set(PERMISSIONS) for v in ROLE_PERMISSIONS.values())
    school_perms = set().union(
        *(permissions_for(r) for r in Role if r != Role.PLATFORM_SUPER_ADMIN)
    )
    assert not any(p.startswith("platform.") for p in school_perms)
    assert not can_grant(permissions_for(Role.SCHOOL_ADMIN), Role.PLATFORM_SUPER_ADMIN)
    assert not can_grant(permissions_for(Role.TEACHER), Role.TEACHER)
    assert not can_grant(permissions_for(Role.PARENT), Role.PARENT)


@pytest.mark.db
async def test_every_protected_route_requires_authentication(app) -> None:
    checked = 0
    async with make_client(app) as c:
        for route_path, operations in app.openapi()["paths"].items():
            for method in (m.upper() for m in operations):
                if (method, route_path) in PUBLIC_ROUTES:
                    continue
                path = re.sub(r"\{[^}]+\}", str(uuid.uuid4()), route_path)
                r = await c.request(method, path, json={})
                assert r.status_code == 401, (method, route_path, r.status_code)
                checked += 1
    assert checked >= 30


@pytest.mark.db
async def test_teacher_student_parent_cannot_administer(app) -> None:
    school = await seed_school()
    teacher = await seed_member(school, "teacher")
    student = await seed_member(school, "student")
    parent = await seed_member(school, "parent")
    invite = {"role": "teacher", "full_name": "New Teacher", "email": "nt@example.com"}
    async with make_client(app) as t, make_client(app) as s, make_client(app) as p:
        await login(t, teacher)
        await login(s, student)
        await login_parent(p, parent.phone)
        for c in (t, s, p):
            assert (await c.get("/api/v1/school/members")).status_code == 403
            assert (await c.post("/api/v1/school/members", json=invite)).status_code == 403
            assert (await c.get("/api/v1/school/students")).status_code == 403
            assert (await c.get("/api/v1/school/audit")).status_code == 403
            assert (await c.post("/api/v1/school/setup", json={})).status_code in (403, 422)
            assert (await c.get("/api/v1/platform/applications")).status_code == 403
        assert (await t.get("/api/v1/me/children")).status_code == 403  # parents only


@pytest.mark.db
async def test_school_admin_cannot_reach_platform_or_grant_platform_roles(app) -> None:
    school = await seed_school()
    admin = await seed_member(school, "school_admin")
    async with make_client(app) as c:
        await login(c, admin)
        for path in (
            "/api/v1/platform/dashboard",
            "/api/v1/platform/applications",
            "/api/v1/platform/schools",
            "/api/v1/platform/audit",
        ):
            assert (await c.get(path)).status_code == 403
        assert (
            await c.post(
                f"/api/v1/platform/schools/{school}/suspend", json={"reason": "not allowed"}
            )
        ).status_code == 403
        r = await c.post(
            "/api/v1/school/members",
            json={"role": "platform_super_admin", "full_name": "Evil", "email": "e@example.com"},
        )
        assert r.status_code == 422
        r = await c.post("/api/v1/auth/session/context", json={"kind": "platform"})
        assert r.status_code == 403
        session = (await c.get("/api/v1/auth/session")).json()
        assert not any(p.startswith("platform.") for p in session["permissions"])


@pytest.mark.db
async def test_platform_admin_has_no_school_data_access(app) -> None:
    ops = await seed_platform_admin()
    async with make_client(app) as c:
        await login(c, ops)
        for path in (
            "/api/v1/school/members",
            "/api/v1/school/students",
            "/api/v1/school/guardian-links",
            "/api/v1/me/children",
        ):
            assert (await c.get(path)).status_code == 403, path


@pytest.mark.db
async def test_platform_role_requires_mfa_even_with_password(app) -> None:
    ops = await seed_platform_admin()
    async with make_client(app) as c:
        r = await c.post(
            "/api/v1/auth/login", json={"identifier": ops.email, "password": ops.password}
        )
        assert r.json()["status"] == "mfa_required"
        assert (await c.get("/api/v1/platform/dashboard")).status_code == 401


@pytest.mark.db
async def test_parent_otp_session_cannot_select_staff_role(app) -> None:
    """Multi-role user: a teacher who is also a parent. An OTP session must not unlock
    the teacher role; a password session can switch between both."""
    school = await seed_school()
    from tests.helpers import rand_email, rand_phone, seed_user

    person = await seed_user(email=rand_email("dual"), phone=rand_phone())
    await add_membership(person, school, "teacher")
    await add_membership(person, school, "parent")
    async with make_client(app) as p:
        body = await login_parent(p, person.phone)
        options = {o["role"]: o for o in body["session"]["contexts"]}
        assert (
            options["teacher"]["available"] is False
            and options["teacher"]["unavailable_reason"] == "password_required"
        )
        assert body["session"]["context"]["role"] == "parent"
        r = await p.post(
            "/api/v1/auth/session/context",
            json={"kind": "school", "membership_id": str(person.memberships["teacher"])},
        )
        assert r.status_code == 403
    async with make_client(app) as c:
        body = await login(c, person)
        assert body["session"]["context"] is None  # two choices: the user picks
        info = (
            await c.post(
                "/api/v1/auth/session/context",
                json={"kind": "school", "membership_id": str(person.memberships["teacher"])},
            )
        ).json()
        assert info["context"]["role"] == "teacher" and "attendance.mark" in info["permissions"]
        info = (
            await c.post(
                "/api/v1/auth/session/context",
                json={"kind": "school", "membership_id": str(person.memberships["parent"])},
            )
        ).json()
        assert info["context"]["role"] == "parent" and "attendance.mark" not in info["permissions"]


@pytest.mark.db
async def test_admin_invites_only_grantable_roles_and_manages_own_school(app) -> None:
    from app.integrations.email import read_outbox
    from tests.helpers import rand_email, rand_phone

    school = await seed_school()
    admin = await seed_member(school, "school_admin")
    async with make_client(app) as c:
        await login(c, admin)
        email = rand_email("teacher")
        r = await c.post(
            "/api/v1/school/members",
            json={"role": "teacher", "full_name": "Ravi Kumar", "email": email},
        )
        assert r.status_code == 201, r.text
        result = r.json()
        assert result["member"]["status"] == "invited" and result["invitation_delivered"] is True
        mid = result["member"]["membership_id"]
        assert (
            await c.post(
                "/api/v1/school/members",
                json={"role": "teacher", "full_name": "Ravi", "email": email},
            )
        ).status_code == 409
        # Resend supersedes the old link.
        first = str((await read_outbox(email))[0]["body"]).split("#token=")[1].split()[0]
        assert (await c.post(f"/api/v1/school/members/{mid}/invitation")).status_code == 200
        second = str((await read_outbox(email))[0]["body"]).split("#token=")[1].split()[0]
        assert first != second
        async with make_client(app) as anon:
            assert (
                await anon.post("/api/v1/auth/invitations/preview", json={"token": first})
            ).status_code == 404
            assert (
                await anon.post("/api/v1/auth/invitations/preview", json={"token": second})
            ).status_code == 200
        # Parents need a phone; staff need an email.
        assert (
            await c.post("/api/v1/school/members", json={"role": "parent", "full_name": "P"})
        ).status_code == 422
        r = await c.post(
            "/api/v1/school/members",
            json={"role": "parent", "full_name": "Meena", "phone": rand_phone()[3:]},
        )
        assert (
            r.status_code == 201
            and r.json()["member"]["status"] == "active"
            and r.json()["activation_url"] is None
        )
        # Cannot suspend self or remove the last admin.
        own = admin.memberships["school_admin"]
        assert (await c.post(f"/api/v1/school/members/{own}/suspend")).status_code == 409
        assert (await c.post(f"/api/v1/school/members/{own}/revoke")).status_code == 409
        # Suspend / reactivate the teacher invitation.
        assert (await c.post(f"/api/v1/school/members/{mid}/suspend")).json()[
            "status"
        ] == "suspended"
        assert (await c.post(f"/api/v1/school/members/{mid}/reactivate")).json()[
            "status"
        ] == "invited"
