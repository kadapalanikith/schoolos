"""Online payments: the checkout flow with the simulator, and the Razorpay adapter against a
stand-in that follows Razorpay's documentation. Nothing here talks to a real provider."""

import asyncio
import base64
import hashlib
import hmac
import json
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import text

from app.db.session import scoped_session
from app.integrations.payments import factory, simulator
from app.integrations.payments.base import Credentials, OrderRequest, PaymentProviderError
from app.integrations.payments.razorpay import RazorpayProvider
from app.models import PaymentGatewayAccount
from app.services import checkout
from tests.helpers import make_client
from tests.m2_helpers import ok
from tests.m4_helpers import V1, FeeSchool, code, fee_school


async def ready(app) -> tuple[FeeSchool, dict]:
    f = await fee_school(app)
    await f.open_gateway()
    return f, await f.invoice(f.w.students[0], 100_000)


async def entries(f: FeeSchool, student: str) -> list[str]:
    return [x["entry_type"] for x in (await f.account(student))["ledger"]]


# ---- the whole way -------------------------------------------------------------------------------


@pytest.mark.db
async def test_checkout_to_receipt(app) -> None:
    f, inv = await ready(app)
    child = inv["student_id"]
    order = await ok(await f.checkout(inv, 60_000), 201)
    assert order["status"] == "open" and order["test_mode"] and order["checkout_url"]

    # Coming back from the payment page proves nothing.
    back = await ok(await f.parent.get(f"{V1}/me/fees/orders/{order['id']}"))
    assert back["status"] == "open" and back["receipt_id"] is None
    assert await f.balance(child) == 100_000

    body = await f.event(order)
    answers = await asyncio.gather(*(f.webhook(body) for _ in range(4)))
    assert {r.status_code for r in answers} == {200}
    assert sorted(r.json()["status"] for r in answers) == ["applied"] + ["duplicate"] * 3
    assert await f.balance(child) == 40_000
    assert (await entries(f, child)).count("payment") == 1

    # The same payment in a new event, and the app asking at the same time: still once.
    again = json.loads(body)
    again["event_id"] = secrets.token_hex(12)
    r = await f.webhook(json.dumps(again).encode())
    assert r.json()["status"] == "already" and await f.balance(child) == 40_000
    done = await ok(await f.parent.get(f"{V1}/me/fees/orders/{order['id']}"))
    assert done["status"] == "paid" and done["receipt_number"]
    pdf = await f.parent.get(f"{V1}/fee-documents/receipts/{done['receipt_id']}/pdf")
    assert pdf.content[:5] == b"%PDF-"
    async with scoped_session(school_id=f.w.school) as db:
        doc = (
            await db.execute(
                text("SELECT document FROM fee_receipts WHERE id = :i"), {"i": done["receipt_id"]}
            )
        ).scalar_one()
    assert doc["test_mode"] is True  # printed as "TEST PAYMENT" on the receipt
    activity = await ok(await f.accountant.get(f"{V1}/fees/orders"))
    assert max(e["deliveries"] for e in activity["events"]) == 4
    await f.close()


@pytest.mark.db
async def test_a_lost_webhook_is_found_by_asking_the_provider(app) -> None:
    f, inv = await ready(app)
    order = await ok(await f.checkout(inv), 201)
    await f.event(order)  # paid at the provider, but no webhook arrives
    r = await asyncio.gather(
        *(f.parent.get(f"{V1}/me/fees/orders/{order['id']}") for _ in range(3))
    )
    assert "paid" in {x.json()["status"] for x in r}
    assert await f.balance(inv["student_id"]) == 0
    assert (await entries(f, inv["student_id"])).count("payment") == 1

    # And without the parent: the accountant compares.
    inv2 = await f.invoice(inv["student_id"], 5_000)
    order2 = await ok(await f.checkout(inv2), 201)
    await f.event(order2)
    check = await ok(await f.accountant.post(f"{V1}/fees/orders/compare"))
    assert check["confirmed_now"] == 1 and check["problems"] == []
    assert await f.balance(inv["student_id"]) == 0
    await f.close()


@pytest.mark.db
async def test_double_taps_and_parallel_checkouts(app) -> None:
    f, inv = await ready(app)
    key = secrets.token_hex(12)
    r = await asyncio.gather(*(f.checkout(inv, key=key) for _ in range(4)))
    assert {x.status_code for x in r} == {201}
    assert len({x.json()["id"] for x in r}) == 1
    # The same dues in a second window: the payment that is open already, not a new one.
    assert (await f.checkout(inv)).json()["id"] == r[0].json()["id"]
    assert code(await f.checkout(inv, 50_000)) == "409 checkout_open"
    assert code(await f.checkout(inv, 50_000, key=key)) == "409 key_reused"
    await f.close()


@pytest.mark.db
async def test_what_the_client_says_about_money_is_checked(app) -> None:
    f, inv = await ready(app)
    assert code(await f.checkout(inv, 100_001)) == "409 amount_too_high"
    other = await f.invoice(f.w.students[1], 10_000)
    assert (await f.checkout(other)).status_code == 404  # not this guardian's child
    assert code(await f.checkout({**other, "student_id": inv["student_id"]})) == "409 nothing_due"
    s = await ok(await f.admin.get(f"{V1}/fees/settings"))
    s.pop("currency_locked")
    await ok(await f.admin.put(f"{V1}/fees/settings", json={**s, "allow_partial_online": False}))
    assert code(await f.checkout(inv, 50_000)) == "409 partial_not_allowed"
    assert (await f.checkout(inv, status="paid")).status_code == 422  # no such field
    await f.close()


@pytest.mark.db
async def test_forged_and_altered_webhooks(app) -> None:
    f, inv = await ready(app)
    order = await ok(await f.checkout(inv), 201)
    body = await f.event(order, "open")
    paid = json.loads(body)
    paid["order"] |= {"status": "paid", "payment_id": "simpay_forged"}
    forged = json.dumps(paid).encode()
    genuine = await f.sign(body)
    wrong = hmac.new(b"guess", forged, hashlib.sha256).hexdigest()
    for signature in (genuine, wrong, "", "é" * 10, genuine.upper()):
        async with make_client(app) as c:
            r = await c.post(
                f"{V1}/webhooks/payments/{f.w.school}/{f.account_id}",
                content=forged,
                headers=[(b"x-simulator-signature", signature.encode())],
            )
            assert r.status_code == 401, signature
    # A valid signature of one school is worthless at another school's address.
    g, _ = await ready(app)
    for path in (
        f"{V1}/webhooks/payments/{g.w.school}/{g.account_id}",
        f"{V1}/webhooks/payments/{g.w.school}/{f.account_id}",
        f"{V1}/webhooks/payments/{uuid.uuid4()}/{f.account_id}",
    ):
        assert (await f.webhook(body, genuine, path)).status_code == 401
    assert await f.balance(inv["student_id"]) == 100_000
    assert (await f.webhook(b"not json")).status_code == 400
    await g.close()
    await f.close()


@pytest.mark.db
async def test_events_out_of_order_and_late_money(app) -> None:
    f, inv = await ready(app)
    child = inv["student_id"]
    order = await ok(await f.checkout(inv), 201)
    paid = await f.event(order)
    expired = json.loads(paid)
    expired |= {"event_id": secrets.token_hex(12), "event": "order.expired"}
    expired["order"] |= {"status": "expired", "payment_id": None}
    assert (await f.webhook(json.dumps(expired).encode())).json()["status"] == "applied"
    assert (await f.webhook(paid)).json()["status"] == "applied"  # real money still counts
    assert await f.balance(child) == 0
    # An "expired" that arrives after the payment changes nothing.
    expired["event_id"] = secrets.token_hex(12)
    assert (await f.webhook(json.dumps(expired).encode())).json()["status"] == "ignored"
    d = await ok(await f.parent.get(f"{V1}/me/fees/orders/{order['id']}"))
    assert d["status"] == "paid"
    await f.close()


@pytest.mark.db
async def test_a_different_amount_waits_for_a_person(app) -> None:
    f, inv = await ready(app)
    order = await ok(await f.checkout(inv), 201)
    assert (await f.webhook(await f.event(order, amount=1))).json()["status"] == "review"
    assert await f.balance(inv["student_id"]) == 100_000
    dash = await ok(await f.admin.get(f"{V1}/fees/dashboard"))
    assert dash["orders_in_review"] == 1
    r = await f.accountant.post(f"{V1}/fees/orders/{order['id']}/accept")
    assert r.status_code == 403
    await ok(await f.admin.post(f"{V1}/fees/orders/{order['id']}/accept"))
    assert await f.balance(inv["student_id"]) == 99_999
    await f.close()


@pytest.mark.db
async def test_paid_twice_becomes_credit(app) -> None:
    """Cash at the desk while the online payment is under way: nothing is lost or overpaid."""
    f, inv = await ready(app)
    order = await ok(await f.checkout(inv), 201)
    await f.pay(inv["student_id"], 100_000)
    assert (await f.webhook(await f.event(order))).json()["status"] == "applied"
    a = await f.account(inv["student_id"])
    assert a["summary"]["credit_minor"] == 100_000 and await f.balance(inv["student_id"]) < 0
    await f.close()


@pytest.mark.db
async def test_online_refund_goes_through_the_provider(app) -> None:
    f, inv = await ready(app)
    child = inv["student_id"]
    order = await ok(await f.checkout(inv), 201)
    await f.webhook(await f.event(order))
    (p,) = (await f.account(child))["payments"]
    r = await ok(
        await f.accountant.post(
            f"{V1}/fees/payments/{p['id']}/refunds",
            json={"amount_minor": 25_000, "reason": "Paid too much"},
        ),
        201,
    )
    r = await ok(await f.admin.post(f"{V1}/fees/refunds/{r['id']}/decide", json={"approve": True}))
    assert r["status"] == "processing" and await f.balance(child) == 0
    await f.run_jobs()
    await f.run_jobs()
    (r,) = await ok(await f.accountant.get(f"{V1}/fees/refunds"))
    assert r["status"] == "processed" and r["number"]
    assert await f.balance(child) == 25_000
    assert (await entries(f, child)).count("refund") == 1
    notices = await ok(await f.parent.get(f"{V1}/me/notifications"))
    assert {"payment_received", "refund_processed"} <= {n["kind"] for n in notices["items"]}
    await f.close()


@pytest.mark.db
async def test_secrets_stay_secret_and_can_be_changed(app) -> None:
    f = await fee_school(app)
    first = {
        "provider": "razorpay",
        "label": "Test account",
        "key_id": "rzp_test_abcdefgh",
        "key_secret": "first-key-secret",
        "webhook_secret": "first-hook-secret",
    }
    r = await f.admin.post(f"{V1}/fees/gateway", json=first)
    g = await ok(r, 201)
    account = g["accounts"][0]
    changed = await f.admin.post(
        f"{V1}/fees/gateway/{account['id']}/secrets",
        json={"key_secret": "second-key-secret", "webhook_secret": "second-hook-secret"},
    )
    await ok(changed)
    for text_ in (r.text, changed.text):
        assert "-secret" not in text_
    assert account["mode"] == "test" and "abcdefgh" not in account["key_hint"]
    async with scoped_session(school_id=f.w.school) as db:
        a = await db.get(PaymentGatewayAccount, uuid.UUID(account["id"]))
        assert a is not None
        provider = checkout.provider_for(a)
        # Late retries signed before the change are still accepted.
        for secret, accepted in (
            ("second-hook-secret", True),
            ("first-hook-secret", True),
            ("another-secret", False),
        ):
            sig = hmac.new(secret.encode(), b"{}", hashlib.sha256).hexdigest()
            assert provider.verify(b"{}", {"x-razorpay-signature": sig}) is accepted
        stored = (
            await db.execute(text("SELECT to_jsonb(g)::text FROM payment_gateway_accounts g"))
        ).scalar_one()
    assert "-secret" not in stored  # encrypted at rest
    log = await ok(await f.admin.get(f"{V1}/school/audit"))
    assert "-secret" not in json.dumps(log)
    assert (await f.accountant.get(f"{V1}/fees/gateway")).status_code == 403
    await f.close()


# ---- Razorpay ------------------------------------------------------------------------------------

KEYS = Credentials("rzp_test_abc", "key-secret", ("hook-new", "hook-old"))


def razorpay(answer) -> tuple[RazorpayProvider, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        result = answer(request)
        if isinstance(result, Exception):
            raise result
        return result

    return RazorpayProvider(KEYS, "https://api.razorpay.com", httpx.MockTransport(handle)), seen


def request() -> OrderRequest:
    return OrderRequest(
        reference=uuid.uuid4().hex,
        amount_minor=123_456,
        currency="INR",
        description="School fees",
        expires_at=datetime.now(UTC) + timedelta(minutes=20),
        return_url="https://app.test/pay/return",
        webhook_path="/x",
    )


async def test_razorpay_order() -> None:
    link = {"id": "plink_1", "short_url": "https://rzp.io/i/x", "status": "created"}
    p, seen = razorpay(lambda r: httpx.Response(200, json=link))
    asked = request()
    created = await p.create_order(asked)
    assert created.provider_order_id == "plink_1" and created.checkout_url == link["short_url"]
    r = seen[0]
    assert r.method == "POST" and r.url.path == "/v1/payment_links/"
    expected = base64.b64encode(b"rzp_test_abc:key-secret").decode()
    assert r.headers["authorization"] == f"Basic {expected}"
    body = json.loads(r.content)
    assert body["amount"] == 123_456 and body["accept_partial"] is False
    assert body["reference_id"] == asked.reference and len(asked.reference) <= 40
    assert body["expire_by"] - datetime.now(UTC).timestamp() > 15 * 60
    assert body["notify"] == {"sms": False, "email": False}
    assert "customer" not in body  # no name, phone or email of the family


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        (httpx.Response(401, json={}), "auth_failed"),
        (httpx.Response(400, json={}), "rejected"),
        (httpx.Response(409, json={}), "in_progress"),
        (httpx.Response(429, json={}), "rate_limited"),
        (httpx.Response(502, text="bad"), "uncertain"),
        (httpx.Response(200, text="<html>"), "uncertain"),
        (httpx.Response(200, json=[]), "uncertain"),
        (httpx.Response(200, json={"id": "p", "short_url": "http://plain"}), "uncertain"),
        (httpx.ConnectError("no route"), "unavailable"),
        (httpx.ReadTimeout("slow"), "uncertain"),
    ],
)
async def test_razorpay_failures(answer, expected) -> None:
    p, _ = razorpay(lambda r: answer)
    with pytest.raises(PaymentProviderError) as err:
        await p.create_order(request())
    assert err.value.code == expected
    assert "key-secret" not in repr(err.value) + repr(KEYS)


async def test_razorpay_status_and_refund() -> None:
    def answer(r: httpx.Request) -> httpx.Response:
        if r.method == "GET":
            return httpx.Response(
                200,
                json={
                    "id": "plink_1",
                    "status": "paid",
                    "currency": "INR",
                    "reference_id": "ref",
                    "payments": [
                        {"payment_id": "pay_0", "amount": 500, "status": "failed"},
                        {"payment_id": "pay_1", "amount": 500, "status": "captured"},
                    ],
                },
            )
        return httpx.Response(
            200, json={"id": "rfnd_1", "payment_id": "pay_1", "amount": 200, "status": "pending"}
        )

    p, seen = razorpay(answer)
    state = await p.fetch_order("plink_1")
    assert state.status == "paid" and [x.payment_id for x in state.payments] == ["pay_1"]
    refund = await p.refund("pay_1", 200, reference="a" * 32)
    assert refund.status == "pending" and refund.refund_id == "rfnd_1"
    assert seen[1].url.path == "/v1/payments/pay_1/refund"
    assert seen[1].headers["x-refund-idempotency"] == "a" * 32


def test_razorpay_webhook() -> None:
    p, _ = razorpay(lambda r: httpx.Response(500))
    body = json.dumps(
        {
            "event": "payment_link.paid",
            "payload": {
                "payment_link": {
                    "entity": {
                        "id": "plink_1",
                        "status": "paid",
                        "currency": "INR",
                        "reference_id": "ref",
                        "customer": {"contact": "+919999999999"},
                    }
                },
                "payment": {
                    "entity": {
                        "id": "pay_1",
                        "amount": 500,
                        "currency": "INR",
                        "status": "captured",
                        "contact": "+919999999999",
                    }
                },
            },
        }
    ).encode()

    def signed(secret: str, data: bytes = body) -> dict[str, str]:
        return {"x-razorpay-signature": hmac.new(secret.encode(), data, hashlib.sha256).hexdigest()}

    assert p.verify(body, signed("hook-new")) and p.verify(body, signed("hook-old"))
    assert not p.verify(body, signed("other")) and not p.verify(body, {})
    assert not p.verify(body + b" ", signed("hook-new"))
    event = p.parse(body, {"x-razorpay-event-id": "evt_1"})
    assert event.event_id == "evt_1" and event.provider_order_id == "plink_1"
    assert event.order and event.order.payments[0].payment_id == "pay_1"
    assert "9999999999" not in json.dumps(event.facts())  # contact details aren't kept


def test_live_payments_are_off(monkeypatch) -> None:
    assert factory.allowed("simulator", "test")
    assert factory.mode_of("razorpay", "rzp_live_x") == "live"
    assert factory.mode_of("razorpay", "rzp_test_x") == "test"
    assert not factory.allowed("razorpay", "live")


@pytest.mark.db
async def test_live_keys_are_refused(app) -> None:
    f = await fee_school(app)
    r = await f.admin.post(
        f"{V1}/fees/gateway",
        json={
            "provider": "razorpay",
            "label": "Real money",
            "key_id": "rzp_live_abcdefgh",
            "key_secret": "not-a-real-secret",
            "webhook_secret": "not-a-real-secret-2",
        },
    )
    assert r.status_code in (403, 409, 422) and "not-a-real-secret" not in r.text
    await f.close()


@pytest.mark.db
async def test_provider_outage_charges_nothing(app, monkeypatch) -> None:
    f, inv = await ready(app)

    async def down(self, request):
        raise PaymentProviderError("unavailable")

    monkeypatch.setattr(simulator.SimulatorProvider, "create_order", down)
    assert code(await f.checkout(inv)) == "503 provider_unavailable"
    monkeypatch.undo()
    assert await f.balance(inv["student_id"]) == 100_000
    assert (await f.checkout(inv)).status_code == 201  # and a new attempt is possible at once
    assert checkout.CHECKOUT_MINUTES > 15
    await f.close()


async def test_razorpay_fetch_refund() -> None:
    def answer(r: httpx.Request) -> httpx.Response:
        assert r.method == "GET" and r.url.path == "/v1/payments/pay_1/refunds/rfnd_1"
        return httpx.Response(
            200,
            json={
                "id": "rfnd_1",
                "payment_id": "pay_1",
                "amount": 25_000,
                "status": "processed",
                "receipt": "a" * 32,
            },
        )

    p, _ = razorpay(answer)
    state = await p.fetch_refund("pay_1", "rfnd_1")
    assert (
        state.refund_id == "rfnd_1" and state.status == "processed" and state.amount_minor == 25_000
    )


@pytest.mark.db
async def test_refund_reconciliation_delayed_failed_and_repeated(app, monkeypatch) -> None:
    """A delayed gateway refund whose webhook is lost is reconciled via compare()/fetch_refund(),
    idempotently, and a failed refund transitions to failed without touching the ledger."""
    f, inv = await ready(app)
    student = inv["student_id"]
    order = await ok(await f.checkout(inv), 201)
    await ok(await f.webhook(await f.event(order)))
    assert await f.balance(student) == 0
    payment_id = (await ok(await f.admin.get(f"{V1}/fees/payments")))["items"][0]["id"]

    # Patch simulator.refund to return pending first (simulating async gateway refund).
    async def pending_refund(self, pay_id: str, amount_minor: int, *, reference: str):
        rf_id = "simrf_delay_" + reference[:12]
        await simulator.save_refund(
            rf_id,
            {
                "refund_id": rf_id,
                "payment_id": pay_id,
                "amount_minor": amount_minor,
                "status": "pending",
                "reference": reference,
            },
        )
        return simulator._refund_state(await simulator.load_refund(rf_id))  # type: ignore[arg-type]

    monkeypatch.setattr(simulator.SimulatorProvider, "refund", pending_refund)

    # 1. Delayed refund that later succeeds, reconciled via compare() when webhook is lost.
    r1 = await ok(
        await f.accountant.post(
            f"{V1}/fees/payments/{payment_id}/refunds",
            json={"amount_minor": 30_000, "reason": "Delayed success"},
        ),
        201,
    )
    await ok(await f.admin.post(f"{V1}/fees/refunds/{r1['id']}/decide", json={"approve": True}))
    await f.run_jobs()
    # Still processing: webhook never came, provider still says pending.
    mid = next(
        x for x in (await ok(await f.admin.get(f"{V1}/fees/refunds"))) if x["id"] == r1["id"]
    )
    rf1_id = "simrf_delay_" + uuid.UUID(r1["id"]).hex[:12]
    assert mid["status"] == "processing"
    assert await f.balance(student) == 0

    # Provider settles the refund, webhook is lost -> compare() finds and applies it once.
    stored1 = await simulator.load_refund(rf1_id)
    assert stored1 is not None
    await simulator.save_refund(rf1_id, {**stored1, "status": "processed"})
    check1 = await checkout.compare(f.w.school)
    assert check1.closed_now >= 1 and check1.problems == []
    assert await f.balance(student) == 30_000

    # Repeating reconciliation changes nothing (idempotent).
    assert await checkout.refresh_refund(f.w.school, uuid.UUID(r1["id"])) == "ignored"
    check_again = await checkout.compare(f.w.school)
    assert check_again.closed_now == 0 and await f.balance(student) == 30_000

    # 2. Delayed refund that fails at provider -> transitions to failed, balance unchanged.
    r2 = await ok(
        await f.accountant.post(
            f"{V1}/fees/payments/{payment_id}/refunds",
            json={"amount_minor": 20_000, "reason": "Delayed failure"},
        ),
        201,
    )
    await ok(await f.admin.post(f"{V1}/fees/refunds/{r2['id']}/decide", json={"approve": True}))
    await f.run_jobs()
    mid2 = next(
        x for x in (await ok(await f.admin.get(f"{V1}/fees/refunds"))) if x["id"] == r2["id"]
    )
    rf2_id = "simrf_delay_" + uuid.UUID(r2["id"]).hex[:12]
    assert mid2["status"] == "processing"
    stored2 = await simulator.load_refund(rf2_id)
    assert stored2 is not None
    await simulator.save_refund(rf2_id, {**stored2, "status": "failed"})
    check2 = await checkout.compare(f.w.school)
    assert check2.closed_now >= 1 and check2.problems == []
    final2 = next(
        x for x in (await ok(await f.admin.get(f"{V1}/fees/refunds"))) if x["id"] == r2["id"]
    )
    assert final2["status"] == "failed" and await f.balance(student) == 30_000
    await f.close()
