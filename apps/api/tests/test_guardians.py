"""E. Guardian relationships: a verified phone alone never grants access to a student."""

import pytest

from app.models import GuardianLink
from tests.helpers import (
    login,
    login_parent,
    make_client,
    seed_link,
    seed_member,
    seed_school,
    seed_student,
)

pytestmark = pytest.mark.db


@pytest.fixture
async def family():  # type: ignore[no-untyped-def]
    school = await seed_school()
    admin = await seed_member(school, "school_admin")
    mother, father = await seed_member(school, "parent"), await seed_member(school, "parent")
    kid1, kid2, stranger = (
        await seed_student(school, "Anu"),
        await seed_student(school, "Bala"),
        await seed_student(school, "Chitra"),
    )
    return {
        "school": school,
        "admin": admin,
        "mother": mother,
        "father": father,
        "kid1": kid1,
        "kid2": kid2,
        "stranger": stranger,
    }


async def _children(c):  # type: ignore[no-untyped-def]
    r = await c.get("/api/v1/me/children")
    assert r.status_code == 200, r.text
    return {x["student_id"] for x in r.json()}


async def test_phone_verified_parent_without_links_sees_nothing(app, family) -> None:
    async with make_client(app) as p:
        await login_parent(p, family["mother"].phone)
        assert await _children(p) == set()
        assert (await p.get(f"/api/v1/me/children/{family['kid1']}")).status_code == 404


async def test_pending_link_grants_nothing_until_school_verifies(app, family) -> None:
    async with make_client(app) as admin, make_client(app) as p:
        await login(admin, family["admin"])
        await login_parent(p, family["mother"].phone)
        r = await admin.post(
            "/api/v1/school/guardian-links",
            json={
                "student_id": str(family["kid1"]),
                "parent_membership_id": str(family["mother"].memberships["parent"]),
                "relationship": "mother",
            },
        )
        assert r.status_code == 201 and r.json()["status"] == "pending"
        link = r.json()["id"]
        assert await _children(p) == set()
        assert (await p.get(f"/api/v1/me/children/{family['kid1']}")).status_code == 404
        r = await admin.post(f"/api/v1/school/guardian-links/{link}/verify")
        assert r.status_code == 200
        v = r.json()
        assert (
            v["status"] == "verified"
            and v["verified_by"] == str(family["admin"].user_id)
            and v["verified_at"]
        )
        assert await _children(p) == {str(family["kid1"])}
        assert (await p.get(f"/api/v1/me/children/{family['kid1']}")).json()["full_name"] == "Anu"
        assert (await admin.post(f"/api/v1/school/guardian-links/{link}/verify")).status_code == 409


async def test_unrelated_student_is_invisible(app, family) -> None:
    await seed_link(
        family["school"],
        family["kid1"],
        family["mother"].memberships["parent"],
        verifier=family["admin"].user_id,
    )
    async with make_client(app) as p:
        await login_parent(p, family["mother"].phone)
        assert (await p.get(f"/api/v1/me/children/{family['stranger']}")).status_code == 404
        assert str(family["stranger"]) not in await _children(p)


async def test_revoked_link_removes_access_immediately(app, family) -> None:
    link = await seed_link(
        family["school"],
        family["kid1"],
        family["mother"].memberships["parent"],
        verifier=family["admin"].user_id,
    )
    async with make_client(app) as admin, make_client(app) as p:
        await login(admin, family["admin"])
        await login_parent(p, family["mother"].phone)
        assert await _children(p) == {str(family["kid1"])}
        assert (
            await admin.post(
                f"/api/v1/school/guardian-links/{link}/revoke", json={"reason": "Custody order"}
            )
        ).status_code == 200
        assert await _children(p) == set()
        assert (await p.get(f"/api/v1/me/children/{family['kid1']}")).status_code == 404
        # A new pending link can be created after revocation; the old one stays revoked.
        r = await admin.post(
            "/api/v1/school/guardian-links",
            json={
                "student_id": str(family["kid1"]),
                "parent_membership_id": str(family["mother"].memberships["parent"]),
                "relationship": "mother",
            },
        )
        assert r.status_code == 201


async def test_multiple_guardians_and_multiple_children(app, family) -> None:
    m, f = family["mother"].memberships["parent"], family["father"].memberships["parent"]
    for kid in ("kid1", "kid2"):
        await seed_link(family["school"], family[kid], m, verifier=family["admin"].user_id)
    await seed_link(family["school"], family["kid1"], f, verifier=family["admin"].user_id)
    async with make_client(app) as mc, make_client(app) as fc:
        await login_parent(mc, family["mother"].phone)
        await login_parent(fc, family["father"].phone)
        assert await _children(mc) == {str(family["kid1"]), str(family["kid2"])}
        assert await _children(fc) == {str(family["kid1"])}
    async with make_client(app) as admin:
        await login(admin, family["admin"])
        links = (
            await admin.get(
                "/api/v1/school/guardian-links", params={"student_id": str(family["kid1"])}
            )
        ).json()
        assert len(links) == 2 and all(
            x["parent_phone_masked"].startswith("+91******") for x in links
        )


async def test_duplicate_live_link_rejected(app, family) -> None:
    body = {
        "student_id": str(family["kid1"]),
        "parent_membership_id": str(family["mother"].memberships["parent"]),
        "relationship": "mother",
    }
    async with make_client(app) as admin:
        await login(admin, family["admin"])
        assert (await admin.post("/api/v1/school/guardian-links", json=body)).status_code == 201
        assert (await admin.post("/api/v1/school/guardian-links", json=body)).status_code == 409


async def test_link_requires_a_parent_membership(app, family) -> None:
    teacher = await seed_member(family["school"], "teacher")
    async with make_client(app) as admin:
        await login(admin, family["admin"])
        r = await admin.post(
            "/api/v1/school/guardian-links",
            json={
                "student_id": str(family["kid1"]),
                "parent_membership_id": str(teacher.memberships["teacher"]),
                "relationship": "other",
            },
        )
        assert r.status_code == 404


async def test_parent_in_another_school_cannot_see_student(app, family) -> None:
    other = await seed_school()
    outsider = await seed_member(other, "parent")
    async with make_client(app) as p:
        await login_parent(p, outsider.phone)
        assert (await p.get(f"/api/v1/me/children/{family['kid1']}")).status_code == 404


async def test_verified_requires_actor_in_database(family) -> None:
    from sqlalchemy.exc import IntegrityError

    from app.db.session import scoped_session

    with pytest.raises(IntegrityError):
        async with scoped_session(school_id=family["school"]) as db:
            db.add(
                GuardianLink(
                    school_id=family["school"],
                    student_id=family["kid1"],
                    parent_membership_id=family["mother"].memberships["parent"],
                    relationship="mother",
                    status="verified",
                )
            )


async def test_revoking_parent_membership_revokes_links(app, family) -> None:
    await seed_link(
        family["school"],
        family["kid1"],
        family["mother"].memberships["parent"],
        verifier=family["admin"].user_id,
    )
    async with make_client(app) as admin:
        await login(admin, family["admin"])
        assert (
            await admin.post(
                f"/api/v1/school/members/{family['mother'].memberships['parent']}/revoke"
            )
        ).status_code == 200
    from sqlalchemy import select

    from app.db.session import scoped_session

    async with scoped_session(school_id=family["school"]) as db:
        statuses = (
            (
                await db.execute(
                    select(GuardianLink.status).where(GuardianLink.student_id == family["kid1"])
                )
            )
            .scalars()
            .all()
        )
    assert statuses == ["revoked"]
