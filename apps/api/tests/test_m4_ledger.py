"""Payments, allocations, refunds, reversals, the daily close, reports and documents."""

import asyncio
import csv
import io
import secrets
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text

from app.db.session import scoped_session
from tests.m2_helpers import ok, school_today
from tests.m4_helpers import LAB, TUITION, V1, FeeSchool, code, fee_school

FIRST = TUITION + LAB


async def decide(f: FeeSchool, refund: dict, approve: bool = True, **extra: object) -> dict:
    return await ok(
        await f.admin.post(
            f"{V1}/fees/refunds/{refund['id']}/decide", json={"approve": approve, **extra}
        )
    )


@pytest.mark.db
async def test_partial_payments_settle_the_oldest_dues_first(app) -> None:
    f = await fee_school(app)
    child = f.w.students[0]
    await f.bill()
    extra = await f.invoice(child, 50_000, due_in=30)
    p = await f.pay(child, 300_000)
    assert p["payment"]["status"] == "confirmed" and p["payment"]["receipt_number"]
    assert await f.balance(child) == FIRST + 50_000 - 300_000
    rows = {i["title"]: i for i in await f.invoices(child)}
    first = next(i for t, i in rows.items() if t != "Extra fee")
    assert first["status"] == "partially_paid" and first["paid_minor"] == 300_000
    assert rows["Extra fee"]["status"] == "issued"

    # A particular invoice, several at once, and more than is due (kept as credit).
    p = await f.pay(
        child, 20_000, allocations=[{"invoice_id": extra["id"], "amount_minor": 20_000}]
    )
    assert [a["invoice_id"] for a in p["allocations"]] == [extra["id"]]
    p = await f.pay(child, FIRST)
    assert p["credit_minor"] == FIRST - (FIRST - 300_000) - 30_000
    assert await f.balance(child) == -p["credit_minor"]
    assert {i["status"] for i in await f.invoices(child)} == {"paid"}
    # The credit pays the next invoice by itself.
    nxt = await f.invoice(child, 100_000)
    assert nxt["status"] == "partially_paid" or nxt["status"] == "paid"
    await f.balance(child)
    await f.close()


@pytest.mark.db
async def test_no_invoice_takes_more_than_it_is_worth(app) -> None:
    f = await fee_school(app)
    child, other = f.w.students[0], f.w.students[1]
    inv = await f.invoice(child, 10_000)
    foreign = await f.invoice(other, 10_000)
    for invoice, amount in ((inv, 10_001), (foreign, 5_000), ({"id": str(uuid.uuid4())}, 1)):
        r = await f.accountant.post(
            f"{V1}/fees/payments",
            json={
                "student_id": child,
                "amount_minor": 20_000,
                "method": "cash",
                "idempotency_key": secrets.token_hex(8),
                "allocations": [{"invoice_id": invoice["id"], "amount_minor": amount}],
            },
        )
        assert r.status_code in (404, 409, 422), r.text
    assert await f.balance(child) == 10_000
    await f.close()


@pytest.mark.db
async def test_the_same_payment_sent_twice_counts_once(app) -> None:
    f = await fee_school(app)
    child = f.w.students[0]
    await f.invoice(child, 100_000)
    key = secrets.token_hex(12)
    body = {
        "student_id": child,
        "amount_minor": 40_000,
        "method": "upi",
        "reference": "UPI123",
        "idempotency_key": key,
    }
    # Five at the same moment, like an impatient double click on a slow line.
    answers = await asyncio.gather(
        *(f.accountant.post(f"{V1}/fees/payments", json=body) for _ in range(5))
    )
    assert {r.status_code for r in answers} == {201}
    assert len({r.json()["payment"]["id"] for r in answers}) == 1
    assert await f.balance(child) == 60_000
    r = await f.accountant.post(f"{V1}/fees/payments", json={**body, "amount_minor": 1})
    assert r.status_code == 409  # the key belongs to another request
    await f.close()


@pytest.mark.db
async def test_payments_at_the_same_moment_never_overpay_or_share_a_number(app) -> None:
    f = await fee_school(app)
    child = f.w.students[0]
    inv = await f.invoice(child, 100_000)
    one = [{"invoice_id": inv["id"], "amount_minor": 60_000}]
    results = await asyncio.gather(
        *(
            f.accountant.post(
                f"{V1}/fees/payments",
                json={
                    "student_id": child,
                    "amount_minor": 60_000,
                    "method": "cash",
                    "allocations": one,
                    "idempotency_key": secrets.token_hex(8),
                },
            )
            for _ in range(3)
        )
    )
    assert sorted(r.status_code for r in results) == [201, 409, 409]
    # Receipts for different students, all at once: consecutive and unique.
    for s in f.w.students:
        await f.invoice(s, 1_000)
    paid = await asyncio.gather(*(f.pay(s, 1_000) for s in f.w.students for _ in range(2)))
    numbers = sorted(int(p["payment"]["receipt_number"].rsplit("/")[-1]) for p in paid)
    assert numbers == list(range(numbers[0], numbers[0] + 8))
    for s in f.w.students:
        await f.balance(s)
    await f.close()


@pytest.mark.db
async def test_cheques_wait_for_the_bank(app) -> None:
    f = await fee_school(app)
    child = f.w.students[0]
    await f.invoice(child, 50_000)
    cheque = {"method": "cheque", "reference": "004512", "bank_name": "State Bank"}
    p = (await f.pay(child, 50_000, **cheque))["payment"]
    assert p["status"] == "pending" and p["receipt_number"] is None
    assert await f.balance(child) == 50_000
    bounced = await ok(
        await f.accountant.post(
            f"{V1}/fees/payments/{p['id']}/outcome",
            json={"outcome": "failed", "reason": "Insufficient funds"},
        )
    )
    assert bounced["payment"]["status"] == "failed" and await f.balance(child) == 50_000
    p = (await f.pay(child, 50_000, **cheque))["payment"]
    outcome = f"{V1}/fees/payments/{p['id']}/outcome"
    answers = await asyncio.gather(
        *(f.accountant.post(outcome, json={"outcome": "confirmed"}) for _ in range(3))
    )
    assert sorted(r.status_code for r in answers) == [200, 409, 409]
    assert await f.balance(child) == 0
    r = await f.accountant.post(outcome, json={"outcome": "failed", "reason": "Changed my mind"})
    assert r.status_code == 409  # confirmed stays confirmed
    await f.close()


@pytest.mark.db
async def test_refunds_and_reversals(app) -> None:
    f = await fee_school(app)
    child = f.w.students[0]
    inv = await f.invoice(child, 100_000)
    p = (await f.pay(child, 100_000))["payment"]
    ask = f"{V1}/fees/payments/{p['id']}/refunds"
    partial = {"amount_minor": 30_000, "method": "cash", "reason": "Left the bus route"}
    r1 = await ok(await f.accountant.post(ask, json=partial), 201)
    assert r1["status"] == "requested" and await f.balance(child) == 0
    # The person who records payments can't send money out alone.
    r = await f.accountant.post(f"{V1}/fees/refunds/{r1['id']}/decide", json={"approve": True})
    assert r.status_code == 403
    # What is already asked for can't be asked for again.
    assert (
        await f.accountant.post(ask, json={**partial, "amount_minor": 70_001})
    ).status_code == 409
    done = await decide(f, r1)
    assert done["status"] == "processed" and done["number"].startswith("RFD-")
    assert await f.balance(child) == 30_000
    row = next(i for i in await f.invoices(child) if i["id"] == inv["id"])
    assert row["outstanding_minor"] == 30_000 and row["status"] == "partially_paid"
    r = await f.admin.post(f"{V1}/fees/refunds/{r1['id']}/decide", json={"approve": True})
    assert r.status_code == 409

    # The rest was recorded by mistake: a reversal, never an edit.
    rev = await ok(
        await f.accountant.post(ask, json={"kind": "reversal", "reason": "Wrong student"}), 201
    )
    assert rev["amount_minor"] == 70_000
    await decide(f, rev)
    assert await f.balance(child) == 100_000
    kinds = [x["entry_type"] for x in (await f.account(child))["ledger"]]
    assert sorted(kinds) == ["invoice", "payment", "refund", "reversal"]
    # The original payment is still there, as it was.
    d = await ok(await f.accountant.get(f"{V1}/fees/payments/{p['id']}"))
    assert d["payment"]["status"] == "confirmed" and d["payment"]["amount_minor"] == 100_000
    assert d["payment"]["refunded_minor"] == 100_000
    await f.close()


@pytest.mark.db
async def test_the_database_refuses_to_rewrite_money(app) -> None:
    """Even with a bug in the application: its role can't change or delete what was posted."""
    f = await fee_school(app)
    child = f.w.students[0]
    await f.invoice(child, 10_000)
    p = (await f.pay(child, 4_000))["payment"]
    for sql in (
        "UPDATE fee_payments SET amount_minor = 1 WHERE id = :p",
        "UPDATE fee_payments SET status = 'pending' WHERE id = :p",
        "UPDATE fee_payments SET student_id = gen_random_uuid() WHERE id = :p",
        "DELETE FROM fee_payments WHERE id = :p",
        "UPDATE fee_ledger_entries SET amount_minor = 0 WHERE payment_id = :p",
        "DELETE FROM fee_ledger_entries WHERE payment_id = :p",
        "UPDATE fee_allocations SET amount_minor = 1 WHERE payment_id = :p",
        "DELETE FROM fee_receipts WHERE payment_id = :p",
        "UPDATE fee_receipts SET amount_minor = 1 WHERE payment_id = :p",
        # Money can't be allocated twice.
        "INSERT INTO fee_allocations (id, school_id, student_id, invoice_id, payment_id,"
        " amount_minor, cause) SELECT gen_random_uuid(), school_id, student_id, invoice_id,"
        " payment_id, 4000, cause FROM fee_allocations WHERE payment_id = :p",
        # A confirmed payment can't exist without its ledger entry.
        "INSERT INTO fee_payments (id, school_id, student_id, amount_minor, currency, method,"
        " method_label, source, status, received_on, confirmed_on, confirmed_at,"
        " idempotency_key, request_hash, recorded_by, recorded_role) SELECT gen_random_uuid(), school_id, student_id, 500, currency,"
        " method, method_label, source, 'confirmed', received_on, confirmed_on, confirmed_at,"
        " 'forged-key-1', 'x', recorded_by, recorded_role FROM fee_payments WHERE id = :p",
    ):
        with pytest.raises(Exception) as err:
            async with scoped_session(school_id=f.w.school) as db:
                await db.execute(text(sql), {"p": p["id"]})
        said = str(err.value)
        assert any(w in said for w in ("permission denied", "CheckViolation", "guard", "ledger")), (
            sql,
            said,
        )
    assert await f.balance(child) == 6_000
    await f.close()


@pytest.mark.db
async def test_card_numbers_are_refused(app) -> None:
    f = await fee_school(app)
    child = f.w.students[0]
    for field in ("reference", "note"):
        body = {
            "student_id": child,
            "amount_minor": 100,
            "method": "cash",
            "idempotency_key": secrets.token_hex(8),
            field: "paid 4111 1111 1111 1111",
        }
        r = await f.accountant.post(f"{V1}/fees/payments", json=body)
        assert r.status_code == 422 and "4111" not in r.text
    await f.close()


# ---- daily close -------------------------------------------------------------------------------


@pytest.mark.db
async def test_daily_close(app) -> None:
    f = await fee_school(app)
    child, today = f.w.students[0], str(school_today())
    await f.invoice(child, 100_000)
    first = (await f.pay(child, 20_000))["payment"]
    await f.pay(child, 5_000)
    await f.pay(child, 10_000, method="upi", reference="T1")
    day = await ok(await f.accountant.get(f"{V1}/fees/reconciliation"))
    expected = {m["method"]: m["expected_minor"] for m in day["methods"]}
    assert expected == {"cash": 25_000, "upi": 10_000} and day["expected_minor"] == 35_000

    count = {"day": today, "method": "cash", "counted_minor": 24_000}
    assert code(await f.accountant.post(f"{V1}/fees/reconciliation", json=count)).startswith("422")
    r = await ok(
        await f.accountant.post(
            f"{V1}/fees/reconciliation", json={**count, "note": "One note missing"}
        )
    )
    cash = next(m for m in r["methods"] if m["method"] == "cash")
    assert cash["status"] == "difference" and cash["difference_minor"] == -1_000
    r = await ok(
        await f.accountant.post(
            f"{V1}/fees/reconciliation", json={**count, "counted_minor": 25_000}
        )
    )
    assert next(m for m in r["methods"] if m["method"] == "cash")["status"] == "matched"
    # A later correction on that day shows up instead of silently changing a closed count.
    ask = {"kind": "reversal", "reason": "Entered twice"}
    ref = await ok(
        await f.accountant.post(f"{V1}/fees/payments/{first['id']}/refunds", json=ask), 201
    )
    await decide(f, ref)
    r = await ok(await f.accountant.get(f"{V1}/fees/reconciliation"))
    cash = next(m for m in r["methods"] if m["method"] == "cash")
    assert cash["status"] == "changed" and cash["expected_minor"] == 5_000
    tomorrow = {**count, "day": str(school_today() + timedelta(days=1)), "note": "Too early"}
    assert (await f.accountant.post(f"{V1}/fees/reconciliation", json=tomorrow)).status_code == 422
    dash = await ok(await f.accountant.get(f"{V1}/fees/dashboard"))
    assert dash["uncounted_days"] == 1
    await f.close()


# ---- reports and documents ---------------------------------------------------------------------


@pytest.mark.db
async def test_reports_agree_with_the_ledger(app) -> None:
    f = await fee_school(app)
    c, (a, b, *_) = f.accountant, f.w.students
    await ok(
        await f.admin.patch(
            f"{V1}/school/students/{a}", json={"full_name": '=HYPERLINK("http://x")'}
        )
    )
    await f.bill()
    await f.pay(a, 500_000)
    p = (await f.pay(b, FIRST))["payment"]
    ref = await ok(
        await c.post(
            f"{V1}/fees/payments/{p['id']}/refunds",
            json={"amount_minor": 100_000, "method": "cash", "reason": "Overcharged"},
        ),
        201,
    )
    await decide(f, ref)
    dash = await ok(await c.get(f"{V1}/fees/dashboard"))
    net = 500_000 + FIRST - 100_000
    assert dash["billed_minor"] == 4 * FIRST and dash["collected_minor"] == net
    assert dash["outstanding_minor"] == 4 * FIRST - net and dash["credits_held_minor"] == 0
    assert dash["collected_today_minor"] == 500_000 + FIRST

    async def report(kind: str) -> dict:
        return await ok(await c.get(f"{V1}/fees/reports/{kind}"))

    assert (await report("monthly"))["rows"][-1][1:3] == ["48000.00", "16000.00"]
    assert (await report("classes"))["rows"][0][0].startswith("Class 6")
    assert len((await report("collections"))["rows"]) == 2
    assert (await report("refunds"))["rows"][0][-1] == "1000.00"
    assert {r[1] for r in (await report("categories"))["rows"]} == {"Tuition", "Lab"}
    assert len((await report("outstanding"))["rows"]) == 4
    for kind in ("overdue", "billed", "daily", "methods", "concessions", "reconciliation"):
        await report(kind)
        pdf = await c.get(f"{V1}/fees/reports/{kind}", params={"format": "pdf"})
        assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-"

    # A name that starts with "=" must not become a formula in a spreadsheet.
    r = await c.get(f"{V1}/fees/reports/outstanding", params={"format": "csv"})
    cells = [x for row in csv.reader(io.StringIO(r.text.lstrip("﻿"))) for x in row]
    assert any("HYPERLINK" in x for x in cells)
    assert not any(x.startswith(("=", "+", "@")) for x in cells)
    assert (await f.teacher.get(f"{V1}/fees/reports/outstanding")).status_code == 403
    await f.close()


@pytest.mark.db
async def test_documents_stay_the_same(app) -> None:
    f = await fee_school(app)
    child = f.w.students[0]
    inv = await f.invoice(child, 90_000)
    p = (await f.pay(child, 30_000))["payment"]
    url = f"{V1}/fee-documents/receipts/{p['receipt_id']}/pdf"
    first = await f.parent.get(url)
    assert first.status_code == 200 and first.content[:5] == b"%PDF-"
    assert "attachment" in first.headers["content-disposition"]
    assert "no-store" in first.headers["cache-control"]
    # The school and the child change their names: the receipt doesn't.
    await ok(await f.admin.patch(f"{V1}/school/students/{child}", json={"full_name": "New Name"}))
    await f.pay(child, 10_000)
    assert (await f.accountant.get(url)).content == first.content
    today = str(school_today())
    for path, who in (
        (f"invoices/{inv['id']}/pdf", f.parent),
        (f"statements/{child}/pdf", f.parent),
        (f"statements/{child}/pdf?from={today}&to={today}", f.accountant),
        (f"receipts/pdf?day={today}", f.accountant),
    ):
        r = await who.get(f"{V1}/fee-documents/{path}")
        assert r.status_code == 200 and r.content[:5] == b"%PDF-", (path, r.text[:200])
    assert (await f.parent.get(f"{V1}/fee-documents/receipts/pdf?day={today}")).status_code == 403
    con = await ok(
        await f.accountant.post(
            f"{V1}/fees/concessions",
            json={
                "student_id": child,
                "kind": "sibling",
                "percent_bp": 1000,
                "reason": "Second child in the school",
            },
        ),
        201,
    )
    r = await f.accountant.get(f"{V1}/fee-documents/concessions/{con['id']}/pdf")
    assert r.content[:5] == b"%PDF-"
    assert (
        await f.parent.get(f"{V1}/fee-documents/concessions/{con['id']}/pdf")
    ).status_code == 403
    await f.close()
