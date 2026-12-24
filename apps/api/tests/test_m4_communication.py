"""Announcements, conversations, contact choices, deliveries and reminders."""

import hashlib
import hmac
import json
import uuid
from datetime import UTC, date, datetime, time, timedelta

import pytest
from sqlalchemy import select, text

from app.core.config import get_settings
from app.db.session import scoped_session
from app.integrations import email as email_delivery
from app.integrations import whatsapp
from app.integrations.sms.development import read_outbox
from app.models import MessageDelivery, User
from app.services import outbound, reminders
from tests.helpers import make_client, rand_email, seed_link, seed_member
from tests.m2_helpers import ok, school_today
from tests.m3_helpers import PDF, b64, code, open_school, soon
from tests.m4_helpers import V1, FeeSchool, fee_school

ALL = ["teacher", "student", "parent"]


def draft(**extra) -> dict:  # type: ignore[no-untyped-def]
    return {
        "title": "School trip",
        "body": "The bus leaves at 8.",
        "audience": {"roles": ["parent"], "scope": "school", "ids": []},
        **extra,
    }


async def published(client, **extra) -> dict:  # type: ignore[no-untyped-def]
    a = await ok(await client.post(f"{V1}/announcements", json=draft(**extra)), 201)
    return await ok(await client.post(f"{V1}/announcements/{a['summary']['id']}/publish", json={}))


async def titles(client) -> list[str]:  # type: ignore[no-untyped-def]
    return [a["title"] for a in await ok(await client.get(f"{V1}/me/announcements"))]


# ---- announcements -----------------------------------------------------------------------------


@pytest.mark.db
async def test_announcements_reach_only_their_audience(app) -> None:
    s = await open_school(app)
    w = s.w
    section_b = {"scope": "sections", "ids": [w.section_b]}
    await published(
        s.admin, title="For A", audience={"roles": ALL, "scope": "sections", "ids": [w.section_a]}
    )
    await published(s.admin, title="For B", audience={"roles": ALL, **section_b})
    await published(
        s.admin,
        title="Class",
        audience={"roles": ["parent"], "scope": "classes", "ids": [w.class_id]},
    )
    await published(
        s.admin, title="Teachers", audience={"roles": ["teacher"], "scope": "school", "ids": []}
    )
    await published(
        s.admin,
        title="One child",
        audience={"roles": ["parent"], "scope": "students", "ids": [w.students[0]]},
    )
    assert sorted(await titles(s.parent)) == ["Class", "For A", "One child"]
    assert sorted(await titles(s.student)) == ["For A"]
    assert sorted(await titles(s.teacher)) == ["For A", "Teachers"]
    assert sorted(await titles(s.outsider)) == ["Teachers"]
    r = await s.admin.post(
        f"{V1}/announcements",
        json=draft(audience={"roles": ["parent"], "scope": "sections", "ids": [str(uuid.uuid4())]}),
    )
    assert code(r) == "422 unknown_audience"
    lonely = await ok(
        await s.admin.post(
            f"{V1}/announcements", json=draft(audience={"roles": ["student"], **section_b})
        ),
        201,
    )
    r = await s.admin.post(f"{V1}/announcements/{lonely['summary']['id']}/publish", json={})
    assert code(r) == "422 no_recipients"
    d = await ok(await s.admin.get(f"{V1}/announcements/{lonely['summary']['id']}"))
    assert d["summary"]["status"] == "draft"  # the refusal left nothing behind
    await s.close()


@pytest.mark.db
async def test_teachers_write_only_to_their_own_classes(app) -> None:
    s = await open_school(app)
    w = s.w
    mine = {"roles": ["student", "parent"], "scope": "sections", "ids": [w.section_a]}
    a = await published(s.teacher, audience=mine)
    assert a["summary"]["recipients"] == 2
    for audience in (
        {**mine, "ids": [w.section_b]},
        {**mine, "ids": [w.section_a, w.section_b]},
        {"roles": ["parent"], "scope": "school", "ids": []},
        {**mine, "roles": ["teacher"]},
        {"roles": ["parent"], "scope": "classes", "ids": [w.class_id]},
        {"roles": ["parent"], "scope": "students", "ids": [w.students[3]]},
    ):
        r = await s.teacher.post(f"{V1}/announcements", json=draft(audience=audience))
        assert code(r) == "403 audience_not_allowed", audience
    # Each teacher manages their own; parents and students none.
    one = f"{V1}/announcements/{a['summary']['id']}"
    assert (await s.teacher2.get(one)).status_code == 404
    assert (await s.admin.get(one)).status_code == 200
    for c in (s.parent, s.student):
        assert (await c.get(one)).status_code == 403
        assert (await c.post(f"{V1}/announcements", json=draft())).status_code == 403
    await s.close()


@pytest.mark.db
async def test_schedule_edit_publish_acknowledge_archive(app) -> None:
    f = await fee_school(app)
    c = f.admin
    a = await ok(await c.post(f"{V1}/announcements", json=draft(requires_ack=True)), 201)
    url = f"{V1}/announcements/{a['summary']['id']}"
    d = await ok(
        await c.post(f"{url}/files", json={"file_name": "plan.pdf", "data": b64(PDF)}), 201
    )
    file_url = f"{V1}/communication-files/{d['files'][0]['id']}"
    d = await ok(await c.post(f"{url}/publish", json={"at": soon(hours=2)}))
    assert d["summary"]["status"] == "scheduled"
    assert await titles(f.parent) == [] and (await f.parent.get(file_url)).status_code == 404
    d = await ok(await c.put(url, json=draft(title="School trip, new time", requires_ack=True)))
    assert d["summary"]["status"] == "scheduled"
    # Only the job of the last version publishes, however many are due.
    await _due_now(f)
    await f.run_jobs()
    await f.run_jobs()
    assert await titles(f.parent) == ["School trip, new time"]
    d = await ok(await c.get(url))
    assert [e["event"] for e in d["history"]] == ["created", "scheduled", "edited", "published"]
    assert code(await c.put(url, json=draft())) == "409 announcement_final"
    assert (
        await c.post(f"{url}/files", json={"file_name": "b.pdf", "data": b64(PDF)})
    ).status_code == 409

    (mine,) = await ok(await f.parent.get(f"{V1}/me/announcements"))
    assert not mine["read"] and mine["files"][0]["file_name"] == "plan.pdf"
    assert (await f.parent.get(file_url)).content == PDF
    for _ in range(2):
        r = await f.parent.post(f"{V1}/me/announcements/{mine['id']}/acknowledge")
        assert r.status_code == 204
    d = await ok(await c.get(url))
    assert d["summary"]["acknowledged"] == d["summary"]["read"] == 1
    (who,) = await ok(await c.get(f"{url}/recipients"))
    assert who["role"] == "parent" and who["acknowledged_at"]
    assert await ok(await c.get(f"{url}/recipients", params={"missing": True})) == []
    bell = await ok(await f.parent.get(f"{V1}/me/notifications"))
    assert bell["items"][0]["kind"] == "announcement"

    await ok(await c.post(f"{url}/archive", json={"reason": "Trip is over"}))
    assert await titles(f.parent) == [] and (await f.parent.get(file_url)).status_code == 404
    r = await f.parent.post(f"{V1}/me/announcements/{mine['id']}/read")
    assert r.status_code == 404
    with pytest.raises(Exception, match="immutable"):
        async with scoped_session(school_id=f.w.school) as db:
            await db.execute(text("UPDATE announcements SET body = 'other'"))
    await f.close()


async def _due_now(f: FeeSchool) -> None:
    async with scoped_session(school_id=f.w.school) as db:
        await db.execute(text("UPDATE background_jobs SET run_at = now() WHERE status = 'queued'"))


@pytest.mark.db
async def test_cancel_expire_and_revoked_links(app) -> None:
    f = await fee_school(app)
    c = f.admin
    a = await ok(await c.post(f"{V1}/announcements", json=draft()), 201)
    url = f"{V1}/announcements/{a['summary']['id']}"
    await ok(await c.post(f"{url}/publish", json={"at": soon(hours=1)}))
    await ok(await c.post(f"{url}/cancel", json={"reason": "Not needed"}))
    await _due_now(f)
    await f.run_jobs()
    assert await titles(f.parent) == []
    r = await c.post(f"{V1}/announcements", json=draft(expires_at=soon(hours=-1)))
    late = await ok(r, 201)
    r = await c.post(f"{V1}/announcements/{late['summary']['id']}/publish", json={})
    assert code(r) == "422 expires_too_early"

    await published(c, title="Today only", expires_at=soon(hours=5))
    assert await titles(f.parent) == ["Today only"]
    # The guardian's access ends with the last verified link to a child it concerned.
    async with scoped_session(school_id=f.w.school) as db:
        await db.execute(
            text(
                "UPDATE guardian_links SET status = 'revoked', revoked_by = verified_by,"
                " revoked_at = now()"
            )
        )
    assert await titles(f.parent) == []
    await f.close()


# ---- conversations -----------------------------------------------------------------------------


def opening(s, **extra) -> dict:  # type: ignore[no-untyped-def]
    return {
        "student_id": s.w.students[0],
        "topic": "academic",
        "subject": "Homework",
        "body": "Could we talk about maths?",
        **extra,
    }


@pytest.mark.db
async def test_who_may_write_to_whom(app) -> None:
    s = await open_school(app)
    w = s.w
    teacher, outsider = (str(p.memberships["teacher"]) for p in (w.teacher, w.outsider_teacher))
    parent = str(w.parent.memberships["parent"])
    url = f"{V1}/conversations"
    (child,) = await ok(await s.parent.get(f"{url}/contacts"))
    names = {c["membership_id"] for c in child["contacts"]}
    assert None in names and teacher in names and outsider not in names
    assert (await s.student.get(f"{url}/contacts")).status_code == 403
    r = await s.student.post(url, json=opening(s, guardian_membership_id=parent))
    assert r.status_code == 403
    for body in (
        opening(s, teacher_membership_id=outsider),
        opening(s, student_id=w.students[1]),
        opening(s, teacher_membership_id=str(w.admin.memberships["school_admin"])),
    ):
        assert (await s.parent.post(url, json=body)).status_code == 404
    c = await ok(await s.parent.post(url, json=opening(s, teacher_membership_id=teacher)), 201)
    cid = c["conversation"]["id"]
    for other in (s.outsider, s.teacher2):
        assert (await other.get(f"{url}/{cid}")).status_code == 404
        r = await other.post(f"{url}/{cid}/messages", json={"body": "hello"})
        assert r.status_code == 404
    (row,) = await ok(await s.teacher.get(url))
    assert row["unread"]
    d = await ok(
        await s.teacher.post(
            f"{url}/{cid}/messages",
            json={"body": "Of course.", "files": [{"file_name": "a.pdf", "data": b64(PDF)}]},
        ),
        201,
    )
    f = f"{V1}/communication-files/{d['messages'][-1]['files'][0]['id']}"
    assert (await s.parent.get(f)).content == PDF
    for c_ in (s.outsider, s.student):
        assert (await c_.get(f)).status_code in (403, 404)
    # A teacher writes only to verified guardians of students they teach.
    stranger = await seed_member(w.school, "parent")
    await seed_link(w.school, uuid.UUID(w.students[1]), stranger.memberships["parent"], "pending")
    for body in (
        opening(
            s, student_id=w.students[1], guardian_membership_id=str(stranger.memberships["parent"])
        ),
        opening(s, student_id=w.students[1], guardian_membership_id=parent),
        opening(s, student_id=w.students[3], guardian_membership_id=parent),
    ):
        assert (await s.teacher.post(url, json=body)).status_code == 404
    # The database itself refuses a message from a student.
    with pytest.raises(Exception, match=r"ck_messages_sender_valid|fk_messages_sender"):
        async with scoped_session(school_id=w.school) as db:
            await db.execute(
                text(
                    "INSERT INTO messages (id, school_id, conversation_id, sender_membership_id,"
                    " sender_role, body) VALUES (gen_random_uuid(), :s, :c, :m, 'student', 'x')"
                ),
                {"s": w.school, "c": cid, "m": w.student_person.memberships["student"]},
            )
    await s.close()


@pytest.mark.db
async def test_oversight_escalation_and_closing(app) -> None:
    s = await open_school(app)
    teacher = str(s.w.teacher.memberships["teacher"])
    url = f"{V1}/conversations"
    c = await ok(await s.parent.post(url, json=opening(s, teacher_membership_id=teacher)), 201)
    one = f"{url}/{c['conversation']['id']}"
    seen = await ok(await s.admin.get(one))
    assert not seen["can_write"] and seen["blocked_reason"]
    await ok(await s.admin.get(one))
    assert code(await s.admin.post(f"{one}/messages", json={"body": "hi"})) == "409 cannot_write"
    d = await ok(await s.parent.get(one))  # the guardian is told, once
    assert [m["body"] for m in d["messages"] if m["kind"] == "event"] == [
        "The school office opened this conversation."
    ]
    await ok(await s.parent.post(f"{one}/escalate", json={"reason": "No answer for a week"}))
    d = await ok(
        await s.admin.post(f"{one}/messages", json={"body": "We are looking into it."}), 201
    )
    assert d["conversation"]["escalated"]
    d = await ok(await s.admin.post(f"{one}/close"))
    assert d["conversation"]["status"] == "closed" and not d["can_write"]
    assert (await s.parent.post(f"{one}/messages", json={"body": "One more"})).status_code == 409
    audit = await ok(await s.admin.get(f"{V1}/school/audit"))
    actions = [a["action"] for a in audit["items"]]
    assert actions.count("conversation.opened_by_office") == 2

    # The school can switch it off, and a revoked link ends it.
    office = await ok(await s.parent.post(url, json=opening(s)), 201)
    await ok(await s.admin.put(f"{V1}/communication/settings", json={"parent_messages": False}))
    r = await s.parent.post(
        f"{url}/{office['conversation']['id']}/messages", json={"body": "Hello?"}
    )
    assert code(r) == "409 cannot_write"
    async with scoped_session(school_id=s.w.school) as db:
        await db.execute(
            text(
                "UPDATE guardian_links SET status = 'revoked', revoked_by = verified_by,"
                " revoked_at = now()"
            )
        )
    assert (await s.parent.get(f"{url}/{office['conversation']['id']}")).status_code == 404
    assert await ok(await s.parent.get(url)) == []
    assert (await s.teacher.get(one)).json()["can_write"] is False
    await s.close()


# ---- messages outside the app ------------------------------------------------------------------


async def channels_on(f: FeeSchool, **extra) -> None:  # type: ignore[no-untyped-def]
    body = {"email_enabled": True, "sms_enabled": True, "whatsapp_enabled": True}
    quiet = {"quiet_from": "00:00", "quiet_until": "00:00"}  # tests run at any hour
    await ok(await f.admin.put(f"{V1}/communication/settings", json={**body, **quiet, **extra}))


async def deliveries(f: FeeSchool) -> dict[str, tuple[str, str | None]]:
    page = await ok(await f.admin.get(f"{V1}/communication/deliveries"))
    # newest first, so going backwards leaves the latest of each channel
    return {d["channel"]: (d["status"], d["reason"]) for d in reversed(page["items"])}


@pytest.mark.db
async def test_consent_verified_addresses_and_no_private_details(app) -> None:
    f = await fee_school(app)
    child, phone = f.w.students[0], f.w.parent.phone
    await channels_on(f)
    address = rand_email("family")
    async with scoped_session(scope="platform") as db:
        user = (await db.execute(select(User).where(User.id == f.w.parent.user_id))).scalar_one()
        user.email = address
    await f.invoice(child, 12_345)
    await f.run_jobs()
    # SMS to the verified guardian; email not before the address is confirmed; WhatsApp not
    # before the person agrees.
    assert await deliveries(f) == {
        "sms": ("sent", None),
        "email": ("skipped", "address_not_confirmed"),
        "whatsapp": ("skipped", "no_consent"),
    }
    assert await email_delivery.read_outbox(address) == []

    prefs = {p["channel"]: p for p in await ok(await f.parent.get(f"{V1}/me/contact-preferences"))}
    assert prefs["email"]["needs_confirmation"] and not prefs["whatsapp"]["allowed"]
    assert address not in json.dumps(prefs)
    assert (await f.parent.post(f"{V1}/me/contact-preferences/email/code")).status_code == 204
    mail = (await email_delivery.read_outbox(address))[0]
    right = next(
        x for x in str(mail["body"]).replace(".", " ").split() if x.isdigit() and len(x) == 6
    )
    confirm = f"{V1}/me/contact-preferences/email/confirm"
    wrong = "000000" if right != "000000" else "111111"
    assert code(await f.parent.post(confirm, json={"code": wrong})) == "422 wrong_code"
    await ok(await f.parent.post(confirm, json={"code": right}))
    assert (await f.parent.post(confirm, json={"code": right})).status_code == 422  # once
    await ok(
        await f.parent.put(
            f"{V1}/me/contact-preferences", json={"channel": "whatsapp", "allowed": True}
        )
    )
    await f.invoice(child, 99_999)
    await f.run_jobs()
    assert {k: v[0] for k, v in (await deliveries(f)).items()} == {
        "sms": "sent",
        "email": "sent",
        "whatsapp": "sent",
    }
    sms = (await read_outbox(phone))[0]
    chat = (await whatsapp.read_outbox(phone))[0]
    mail = (await email_delivery.read_outbox(address))[0]
    assert sms["template_key"] == chat["template_key"] == "fee_invoice"
    for message in (sms, chat, mail):
        said = json.dumps(message)
        for private in ("999.99", "99999", "Anu", "Reddy", "INV-", "Class 6"):
            assert private not in said

    # Opting out counts for what is already waiting.
    await f.invoice(child, 500)
    for channel in outbound.CHANNELS:
        await ok(
            await f.parent.put(
                f"{V1}/me/contact-preferences", json={"channel": channel, "allowed": False}
            )
        )
    await f.run_jobs()
    assert {v for v in (await deliveries(f)).values()} == {("skipped", "opted_out")}
    await f.close()


@pytest.mark.db
async def test_failures_retries_and_never_twice(app, monkeypatch) -> None:
    f = await fee_school(app)
    await channels_on(f, email_enabled=False, whatsapp_enabled=False)
    child = f.w.students[0]
    sends: list[str] = []
    result = [outbound.Attempt(False, "msg91", None, "provider_unavailable", True)]

    async def send(channel, to, key, school, link, correlation):  # type: ignore[no-untyped-def]
        sends.append(correlation)
        if isinstance(result[0], Exception):
            raise result[0]
        return result[0]

    monkeypatch.setattr(outbound, "_send", send)
    await f.invoice(child, 1_000)
    await f.run_jobs()
    assert (await deliveries(f))["sms"] == ("queued", "provider_unavailable")
    for _ in range(6):
        await _due_now(f)
        await f.run_jobs()
    assert (await deliveries(f))["sms"] == ("failed", "provider_unavailable")
    assert len(sends) == outbound.MAX_ATTEMPTS
    # The message failed; the invoice and the in-app notice didn't.
    assert await f.balance(child) == 1_000
    bell = await ok(await f.parent.get(f"{V1}/me/notifications"))
    assert bell["items"][0]["kind"] == "fee_invoice"
    page = await ok(await f.admin.get(f"{V1}/communication/deliveries"))
    retry = f"{V1}/communication/deliveries/{page['items'][0]['id']}/retry"
    assert (await f.accountant.post(retry)).status_code == 403
    result[0] = outbound.Attempt(True, "msg91", "req-1", None, False)
    assert (await f.admin.post(retry)).status_code == 204
    await f.run_jobs()
    assert (await deliveries(f))["sms"][0] == "sent"
    assert (await f.admin.post(retry)).status_code == 409

    # The process dies while the provider is being called: never sent a second time.
    await f.invoice(child, 2_000)
    result[0] = RuntimeError("killed")  # type: ignore[assignment]
    before = len(sends)
    await f.run_jobs()
    await _due_now(f)
    await f.run_jobs()
    assert len(sends) == before + 1
    assert (await deliveries(f))["sms"] in {("unknown", "interrupted"), ("sent", None)}
    page = await ok(
        await f.admin.get(f"{V1}/communication/deliveries", params={"status": "unknown"})
    )
    assert page["total"] == 1
    r = await f.admin.post(f"{V1}/communication/deliveries/{page['items'][0]['id']}/retry")
    assert r.status_code == 409
    await f.close()


@pytest.mark.db
async def test_provider_reports(app, monkeypatch) -> None:
    f = await fee_school(app)
    await channels_on(f, email_enabled=False)
    await ok(
        await f.parent.put(
            f"{V1}/me/contact-preferences", json={"channel": "whatsapp", "allowed": True}
        )
    )
    await f.invoice(f.w.students[0], 1_000)
    await f.run_jobs()
    async with scoped_session(school_id=f.w.school) as db:
        ids = {
            d.channel: f"{f.w.school}.{d.id}"
            for d in (await db.execute(select(MessageDelivery))).scalars()
        }
    s = get_settings()
    from pydantic import SecretStr

    hook = f"{V1}/webhooks/messaging"
    async with make_client(app) as c:
        # Nothing is accepted while no secret is configured.
        assert (await c.post(f"{hook}/msg91", json={})).status_code == 401
        assert (await c.post(f"{hook}/whatsapp", json={})).status_code == 401
        assert (await c.post(f"{hook}/ses", json={"Type": "Notification"})).status_code == 401
        monkeypatch.setattr(s, "msg91_webhook_secret", SecretStr("sms-hook"))
        monkeypatch.setattr(s, "whatsapp_app_secret", SecretStr("app-secret"))
        monkeypatch.setattr(s, "whatsapp_verify_token", SecretStr("verify-me"))
        good = {"x-schoolos-webhook": "sms-hook"}
        report = {"CRQID": ids["sms"], "status": "1"}
        bad = {"x-schoolos-webhook": "nope"}
        assert (await c.post(f"{hook}/msg91", json=report, headers=bad)).status_code == 401
        await ok(await c.post(f"{hook}/msg91", json=report, headers=good))
        # Late and out of order: it stays delivered.
        await ok(await c.post(f"{hook}/msg91", json={**report, "status": "0"}, headers=good))
        for odd in ("", "x.y", f"{uuid.uuid4()}.{uuid.uuid4()}"):
            await ok(await c.post(f"{hook}/msg91", json={**report, "CRQID": odd}, headers=good))

        async def wa(status: str, secret: str = "app-secret"):  # type: ignore[no-untyped-def]
            st = {"id": "wamid.1", "status": status, "biz_opaque_callback_data": ids["whatsapp"]}
            raw = json.dumps({"entry": [{"changes": [{"value": {"statuses": [st]}}]}]}).encode()
            sig = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
            return await c.post(
                f"{hook}/whatsapp", content=raw, headers={"x-hub-signature-256": f"sha256={sig}"}
            )

        assert (await wa("read", "guess")).status_code == 401
        await ok(await wa("read"))
        await ok(await wa("delivered"))
        q = {"hub.mode": "subscribe", "hub.challenge": "42", "hub.verify_token": "verify-me"}
        r = await c.get(f"{hook}/whatsapp", params=q)
        assert r.status_code == 200 and r.text == "42"
        r = await c.get(f"{hook}/whatsapp", params={**q, "hub.verify_token": "x"})
        assert r.status_code == 401
    assert {k: v[0] for k, v in (await deliveries(f)).items()} == {
        "sms": "delivered",
        "whatsapp": "read",
    }
    await f.close()


@pytest.mark.db
async def test_quiet_hours_wait_until_morning(app) -> None:
    f = await fee_school(app)
    now = datetime.now(UTC) + timedelta(hours=5, minutes=30)
    start, end = (now - timedelta(hours=1)).time(), (now + timedelta(hours=1)).time()
    await channels_on(
        f,
        email_enabled=False,
        whatsapp_enabled=False,
        quiet_from=start.strftime("%H:%M"),
        quiet_until=end.strftime("%H:%M"),
    )
    await f.invoice(f.w.students[0], 1_000)
    await f.run_jobs()
    assert (await deliveries(f))["sms"] == ("queued", None)
    await _due_now(f)
    await f.run_jobs()
    assert (await deliveries(f))["sms"] == ("sent", None)
    await f.close()


# ---- reminders ---------------------------------------------------------------------------------


def eight() -> datetime:
    return datetime.combine(school_today(), time(6, 0), UTC)


async def rule(f: FeeSchool, kind: str, offsets: list[int], **extra) -> None:  # type: ignore[no-untyped-def]
    await ok(
        await f.admin.put(
            f"{V1}/communication/rules",
            json={"kind": kind, "enabled": True, "offsets": offsets, **extra},
        )
    )


@pytest.mark.db
async def test_fee_reminders(app) -> None:
    f = await fee_school(app)
    child = f.w.students[0]
    await rule(f, "fee_upcoming", [3, 10], channels=["sms"])
    due = await f.invoice(child, 1_000, due_in=3)
    paused = await f.invoice(child, 2_000, due_in=10)
    await f.invoice(child, 3_000, due_in=4)  # no rule for this day
    await ok(
        await f.accountant.post(
            f"{V1}/fees/invoices/{paused['id']}/reminders", json={"paused": True}
        )
    )
    await f.run_jobs()

    async def reminded() -> list[str]:
        n = await ok(await f.parent.get(f"{V1}/me/notifications", params={"limit": 100}))
        return [x["body"] for x in n["items"] if x["kind"] == "fee_reminder"]

    for _ in range(3):
        await reminders.schedule(f.w.school, eight())
        await f.run_jobs()
    (one,) = await reminded()
    assert due["number"] in one
    # The office sends one by hand the same day: not a second one for that invoice.
    r = await ok(await f.accountant.post(f"{V1}/fees/reminders", json={"invoice_ids": [due["id"]]}))
    assert r["queued"] == 1
    await f.run_jobs()
    assert len(await reminded()) == 1
    # Paid meanwhile: nothing is sent.
    other = await f.invoice(child, 700, due_in=1)
    await ok(await f.accountant.post(f"{V1}/fees/reminders", json={"invoice_ids": [other["id"]]}))
    await f.pay(child, 700, allocations=[{"invoice_id": other["id"], "amount_minor": 700}])
    await f.run_jobs()
    assert len(await reminded()) == 1
    health = await ok(await f.admin.get(f"{V1}/school/jobs"))
    assert health["failed"] == 0 and "worker_seen_at" in health
    await f.close()


@pytest.mark.db
async def test_other_reminder_rules(app) -> None:
    f = await fee_school(app)
    w, s = f.w, f.s
    today = school_today()
    plan = await f.plan()
    await ok(await f.accountant.post(f"{V1}/fees/plans/{plan['id']}/assign", json={}))
    await ok(await f.accountant.post(f"{V1}/fees/invoices/generate", json={"issue": True}))
    end = datetime.combine(today + timedelta(days=2), time(12, 0), UTC)
    await published(f.admin, title="Form", requires_ack=True, expires_at=end.isoformat())
    a = await ok(
        await s.teacher.post(
            f"{V1}/assignments",
            json={
                "section_id": w.section_a,
                "subject_id": w.subjects[0],
                "title": "Fractions",
                "instructions": "Do all",
                "due_at": end.isoformat(),
            },
        ),
        201,
    )
    aid = a.get("id") or a["assignment"]["id"]
    await ok(await s.teacher.post(f"{V1}/assignments/{aid}/publish"))
    await rule(f, "installment_upcoming", [70])
    await rule(f, "announcement_expiring", [2])
    await rule(f, "assignment_due", [2])
    await rule(f, "exam_upcoming", [5])
    r = await f.admin.put(
        f"{V1}/communication/rules",
        json={"kind": "assignment_due", "enabled": True, "offsets": [1]},
    )
    assert r.status_code == 422
    await reminders.schedule(w.school, eight())
    await f.run_jobs()
    n = await ok(await f.parent.get(f"{V1}/me/notifications", params={"limit": 100}))
    kinds = [x["kind"] for x in n["items"]]
    for kind in ("installment_upcoming", "announcement_expiring", "assignment_due"):
        assert kinds.count(kind) == 1, (kind, kinds)
    yesterday = date.today() - timedelta(days=3)
    async with scoped_session(school_id=w.school) as db:
        await reminders._run_rule(db, w.school, {"kind": "assignment_due", "day": str(yesterday)})
    await f.close()


@pytest.mark.db
async def test_leave_decisions_are_told(app) -> None:
    s = await open_school(app)
    day = str(school_today() + timedelta(days=3))
    lr = await ok(
        await s.parent.post(
            f"{V1}/leave",
            json={
                "student_id": s.w.students[0],
                "kind": "student",
                "category": "sick",
                "starts_on": day,
                "ends_on": day,
                "reason": "Doctor",
            },
        ),
        201,
    )
    await ok(await s.admin.post(f"{V1}/leave/{lr['id']}/decide", json={"decision": "approve"}))
    from app.services import handlers, jobs

    handlers.register()
    await jobs.run_due_jobs(s.w.school)
    n = await ok(await s.parent.get(f"{V1}/me/notifications"))
    assert n["items"][0]["title"] == "Leave request approved"
    await s.close()


@pytest.mark.db
async def test_reminder_rule_enabled_after_daily_schedule_runs_same_day(app) -> None:
    """Enabling a reminder rule after an earlier daily schedule() run still fires the same day,
    and subsequent schedule() rounds do not duplicate the reminder."""
    f = await fee_school(app)
    child = f.w.students[0]
    await f.invoice(child, 10_000, due_in=3)
    # First daily schedule runs with no reminder rule enabled.
    await reminders.schedule(f.w.school, eight())
    await f.run_jobs()
    before = await ok(await f.parent.get(f"{V1}/me/notifications", params={"limit": 100}))
    assert not any(x["kind"] == "fee_reminder" for x in before["items"])

    # Admin enables fee_upcoming mid-day; next schedule() round picks it up the same day.
    await rule(f, "fee_upcoming", [3])
    await reminders.schedule(f.w.school, eight() + timedelta(hours=2))
    await f.run_jobs()
    after = await ok(await f.parent.get(f"{V1}/me/notifications", params={"limit": 100}))
    assert sum(1 for x in after["items"] if x["kind"] == "fee_reminder") == 1

    # Running schedule() again later the same day never duplicates the reminder.
    await reminders.schedule(f.w.school, eight() + timedelta(hours=4))
    await f.run_jobs()
    again = await ok(await f.parent.get(f"{V1}/me/notifications", params={"limit": 100}))
    assert sum(1 for x in again["items"] if x["kind"] == "fee_reminder") == 1
    await f.close()


@pytest.mark.db
async def test_skipped_outbound_does_not_burn_daily_quota(app) -> None:
    """Skipped deliveries (opted_out / no_consent) must not consume PERSON_DAILY_LIMIT."""
    f = await fee_school(app)
    child = f.w.students[0]
    await channels_on(f, email_enabled=False, whatsapp_enabled=False)
    await ok(
        await f.parent.put(
            f"{V1}/me/contact-preferences", json={"channel": "sms", "allowed": False}
        )
    )
    for _ in range(outbound.PERSON_DAILY_LIMIT + 1):
        await f.invoice(child, 1_000)
    await f.run_jobs()
    # Parent opts back in; next SMS must succeed rather than hit daily_limit.
    await ok(
        await f.parent.put(f"{V1}/me/contact-preferences", json={"channel": "sms", "allowed": True})
    )
    await f.invoice(child, 2_000)
    await f.run_jobs()
    page = await ok(await f.admin.get(f"{V1}/communication/deliveries", params={"channel": "sms"}))
    assert page["items"][0]["status"] == "sent"
    await f.close()


@pytest.mark.db
async def test_communication_file_download_is_rate_limited(app, monkeypatch) -> None:
    from types import SimpleNamespace

    from app.core import ratelimit

    f = await fee_school(app)
    a = await ok(await f.admin.post(f"{V1}/announcements", json=draft()), 201)
    detail = await ok(
        await f.admin.post(
            f"{V1}/announcements/{a['summary']['id']}/files",
            json={"file_name": "note.pdf", "data": b64(PDF)},
        ),
        201,
    )
    fid = detail["files"][0]["id"]
    assert (await f.admin.get(f"{V1}/communication-files/{fid}")).status_code == 200

    async def blocked(*_args, **_kwargs):
        return SimpleNamespace(allowed=False)

    monkeypatch.setattr(ratelimit, "hit", blocked)
    assert code(await f.admin.get(f"{V1}/communication-files/{fid}")) == "429 rate_limited"
    await f.close()
