"""Fee calculation, plans, concessions, invoices and installments, on real PostgreSQL."""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from fractions import Fraction
from random import Random

import pytest
from sqlalchemy import text

from app.db.session import scoped_session
from app.services import billing, ledger, reminders
from app.services.money import Charge, Relief, calculate, format_money, share
from tests.helpers import owner_sql
from tests.m2_helpers import ok, school_today
from tests.m4_helpers import LAB, TUITION, V1, FeeSchool, code, fee_school

H1, H2 = uuid.uuid4(), uuid.uuid4()


# ---- arithmetic --------------------------------------------------------------------------------


def _charge(gross: int, head: uuid.UUID = H1, tax: int = 0) -> Charge:
    return Charge(head, "Fee", "tuition", gross, tax)


def _relief(**kw) -> Relief:  # type: ignore[no-untyped-def]
    return Relief(
        uuid.uuid4(), "merit", **{"head_id": None, "percent_bp": None, "amount": None, **kw}
    )


def test_percentages_round_half_up_to_the_paisa() -> None:
    assert share(1, 5000) == 1  # 0.5 -> 1
    assert share(999, 1250) == 125  # 124.875
    assert share(333, 3333) == 111  # 110.98...
    assert share(10_000_000_000, 10_000) == 10_000_000_000


def test_concessions_tax_and_cap() -> None:
    lines = calculate(
        [_charge(100_000), _charge(50_000, H2, 1800)],
        [_relief(percent_bp=1000), _relief(amount=40_000, head_id=H2)],
    )
    assert [x.concession for x in lines] == [10_000, 45_000]
    assert lines[1].tax == 900  # 18% of what is left, not of the gross amount
    assert [x.total for x in lines] == [90_000, 5_900]
    # Concessions never turn a fee negative.
    capped = calculate([_charge(10_000)], [_relief(percent_bp=9000), _relief(amount=99_999)])
    assert capped[0].concession == 10_000 and capped[0].total == 0


def test_invoice_totals_always_add_up() -> None:
    rnd = Random(7)  # noqa: S311 (repeatable on purpose)
    for _ in range(500):
        charges = [
            _charge(rnd.randint(1, 10**9), rnd.choice((H1, H2)), rnd.choice((0, 500, 1800, 2800)))
            for _ in range(rnd.randint(1, 6))
        ]
        reliefs = [
            _relief(percent_bp=rnd.randint(1, 10_000), head_id=rnd.choice((None, H1)))
            if rnd.random() < 0.5
            else _relief(amount=rnd.randint(1, 10**9))
            for _ in range(rnd.randint(0, 4))
        ]
        for x in calculate(charges, reliefs):
            assert 0 <= x.concession <= x.charge.gross
            assert x.total == x.charge.gross - x.concession + x.tax
            exact = Fraction((x.charge.gross - x.concession) * x.charge.tax_bp, 10_000)
            assert abs(x.tax - exact) <= Fraction(1, 2)
            assert all(isinstance(v, int) for v in (x.concession, x.tax, x.total))


def test_amounts_are_written_in_the_indian_way() -> None:
    assert format_money(12_345_678_90, "INR").endswith("1,23,45,678.90")
    assert format_money(5, "INR").endswith("0.05")


# ---- plans -------------------------------------------------------------------------------------


@pytest.mark.db
async def test_plan_to_invoices(app) -> None:
    f = await fee_school(app)
    c, w = f.accountant, f.w
    body = await f.plan_body()
    draft = await ok(await c.post(f"{V1}/fees/plans", json=body), 201)
    assert draft["total_minor"] == 2 * TUITION + LAB
    # The accountant prepares, only an approver puts a plan into use.
    assert code(await c.post(f"{V1}/fees/plans/{draft['id']}/activate")).startswith("403")
    assert (await c.post(f"{V1}/fees/plans/{draft['id']}/assign", json={})).status_code == 409
    plan = await ok(await f.admin.post(f"{V1}/fees/plans/{draft['id']}/activate"))
    assert plan["status"] == "active"
    assert (await c.put(f"{V1}/fees/plans/{plan['id']}", json=body)).status_code == 409

    assert await ok(await c.post(f"{V1}/fees/plans/{plan['id']}/assign", json={})) == {
        "assigned": 4,
        "already": 0,
    }
    assert (await ok(await c.post(f"{V1}/fees/plans/{plan['id']}/assign", json={})))["already"] == 4

    preview = await ok(
        await c.post(f"{V1}/fees/invoices/generate", json={"issue": True, "preview": True})
    )
    assert preview["invoices"] == 4 and preview["total_minor"] == 4 * (TUITION + LAB)
    assert await f.invoices() == []
    made = await ok(await c.post(f"{V1}/fees/invoices/generate", json={"issue": True}))
    assert made["invoices"] == 4 and made["remaining"] == 0
    again = await ok(await c.post(f"{V1}/fees/invoices/generate", json={"issue": True}))
    assert again["invoices"] == 0

    rows = await f.invoices()
    assert len({i["number"] for i in rows}) == 4
    assert {i["total_minor"] for i in rows} == {TUITION + LAB}
    assert {i["status"] for i in rows} == {"issued"}
    # The second installment doesn't repeat the "once" fee.
    later = await ok(
        await c.post(
            f"{V1}/fees/invoices/generate",
            json={
                "up_to": str(school_today() + timedelta(days=65)),
                "student_ids": [w.students[0]],
            },
        )
    )
    assert later["total_minor"] == TUITION
    drafts = [i for i in await f.invoices(w.students[0]) if i["status"] == "draft"]
    assert len(drafts) == 1 and drafts[0]["number"] is None
    assert await f.balance(w.students[0]) == TUITION + LAB  # a draft isn't owed
    await f.close()


@pytest.mark.db
async def test_changing_a_plan_never_changes_issued_invoices(app) -> None:
    f = await fee_school(app)
    before = await f.bill()
    detail = await ok(await f.accountant.get(f"{V1}/fees/invoices/{before[0]['id']}"))
    plans = await ok(await f.accountant.get(f"{V1}/fees/plans"))
    v2 = await ok(await f.accountant.post(f"{V1}/fees/plans/{plans[0]['id']}/version"), 201)
    assert v2["version"] == 2 and v2["status"] == "draft"
    body = await f.plan_body()
    body["items"][0]["amount_minor"] = TUITION * 2
    await ok(await f.accountant.put(f"{V1}/fees/plans/{v2['id']}", json=body))
    await ok(await f.admin.post(f"{V1}/fees/plans/{v2['id']}/activate"))
    # Renaming a fee or raising its tax only affects later invoices as well.
    await ok(
        await f.admin.put(
            f"{V1}/fees/heads/{f.heads['Tuition']}",
            json={"name": "Tuition fee", "category": "tuition", "tax_rate_bp": 1800},
        )
    )
    assert await ok(await f.accountant.get(f"{V1}/fees/invoices/{before[0]['id']}")) == detail
    for sql in (
        "UPDATE fee_invoices SET total_minor = 1 WHERE id = :i",
        "UPDATE fee_invoice_lines SET total_minor = 1 WHERE invoice_id = :i",
        "DELETE FROM fee_invoices WHERE id = :i",
    ):
        with pytest.raises(Exception, match=r"permission denied|immutable|guard_|violates"):
            await _app_sql(f.w.school, sql, {"i": before[0]["id"]})
    await f.close()


async def _app_sql(school: uuid.UUID, sql: str, params: dict) -> None:
    """As the application's own database role."""
    async with scoped_session(school_id=school) as db:
        await db.execute(text(sql), params)


# ---- concessions ---------------------------------------------------------------------------------


@pytest.mark.db
async def test_concessions_need_approval_and_apply_to_later_invoices(app) -> None:
    f = await fee_school(app)
    c, child = f.accountant, f.w.students[0]
    ask = {"student_id": child, "kind": "scholarship", "percent_bp": 2500, "reason": "Top of class"}
    req = await ok(await c.post(f"{V1}/fees/concessions", json=ask), 201)
    assert req["status"] == "pending"
    assert (
        await c.post(f"{V1}/fees/concessions/{req['id']}/decide", json={"approve": True})
    ).status_code == 403
    rejected = await ok(
        await c.post(f"{V1}/fees/concessions", json={**ask, "kind": "need", "percent_bp": 10_000}),
        201,
    )
    r = await f.admin.post(
        f"{V1}/fees/concessions/{rejected['id']}/decide", json={"approve": False}
    )
    assert r.status_code == 422  # a rejection needs a reason
    await ok(
        await f.admin.post(
            f"{V1}/fees/concessions/{rejected['id']}/decide",
            json={"approve": False, "note": "No documents"},
        )
    )
    done = await ok(
        await f.admin.post(f"{V1}/fees/concessions/{req['id']}/decide", json={"approve": True})
    )
    assert done["status"] == "approved" and done["decided_by_name"] and done["decided_at"]
    assert (
        await f.admin.post(f"{V1}/fees/concessions/{req['id']}/decide", json={"approve": True})
    ).status_code == 409

    await f.bill()
    inv = (await f.invoices(child))[0]
    assert inv["total_minor"] == (TUITION + LAB) * 3 // 4
    d = await ok(await c.get(f"{V1}/fees/invoices/{inv['id']}"))
    assert d["concession_minor"] == (TUITION + LAB) // 4
    assert d["lines"][0]["concessions"][0]["concession_id"] == req["id"]
    others = await f.invoices(f.w.students[1])
    assert others[0]["total_minor"] == TUITION + LAB

    # Revoking it changes nothing that was issued.
    await ok(
        await f.admin.post(
            f"{V1}/fees/concessions/{req['id']}/revoke", json={"reason": "Left the team"}
        )
    )
    assert (await f.invoices(child))[0] == inv
    log = await owner_sql(
        "SELECT action FROM audit_events WHERE school_id = :s AND entity_id = :e",
        {"s": str(f.w.school), "e": req["id"]},
    )
    assert len(log) == 3
    await f.close()


@pytest.mark.db
async def test_second_approver(app) -> None:
    """With the setting on, nobody approves their own request."""
    f = await fee_school(app)
    s = await ok(await f.admin.get(f"{V1}/fees/settings"))
    s.pop("currency_locked")
    await ok(await f.admin.put(f"{V1}/fees/settings", json={**s, "second_approver": True}))
    body = {
        "student_id": f.w.students[0],
        "kind": "custom",
        "amount_minor": 5000,
        "reason": "My own idea",
    }
    own = await ok(await f.admin.post(f"{V1}/fees/concessions", json=body), 201)
    r = await f.admin.post(f"{V1}/fees/concessions/{own['id']}/decide", json={"approve": True})
    assert r.status_code in (403, 409)
    other = await ok(await f.accountant.post(f"{V1}/fees/concessions", json=body), 201)
    await ok(
        await f.admin.post(f"{V1}/fees/concessions/{other['id']}/decide", json={"approve": True})
    )
    await f.close()


# ---- invoices ------------------------------------------------------------------------------------


@pytest.mark.db
async def test_tax_credit_notes_waivers_and_cancelling(app) -> None:
    f = await fee_school(app)
    c, child = f.accountant, f.w.students[0]
    taxed = await f.head("Coaching", "activity", 1800)
    d = await ok(
        await c.post(
            f"{V1}/fees/invoices",
            json={
                "student_id": child,
                "title": "Coaching",
                "due_on": str(school_today()),
                "lines": [{"head_id": taxed, "amount_minor": 10_000}],
                "issue": True,
            },
        ),
        201,
    )
    inv = d["invoice"]
    assert d["tax_minor"] == 1800 and inv["total_minor"] == 11_800

    credit = {"kind": "credit_note", "student_id": child, "invoice_id": inv["id"]}
    too_much = {**credit, "amount_minor": 11_801, "reason": "Too much"}
    r = await c.post(f"{V1}/fees/adjustments", json=too_much)
    assert r.status_code == 409
    adj = await ok(
        await c.post(
            f"{V1}/fees/adjustments",
            json={**credit, "amount_minor": 1_800, "reason": "Charged by mistake"},
        ),
        201,
    )
    assert adj["number"] is None and await f.balance(child) == 11_800
    adj = await ok(
        await f.admin.post(f"{V1}/fees/adjustments/{adj['id']}/decide", json={"approve": True})
    )
    assert adj["number"].startswith("CRN-") and await f.balance(child) == 10_000

    # An issued invoice isn't cancelled by the person who prepares invoices.
    reason = {"reason": "Wrong student"}
    assert (await c.post(f"{V1}/fees/invoices/{inv['id']}/cancel", json=reason)).status_code == 403
    clean = await f.invoice(child, 5_000)
    done = await ok(await f.admin.post(f"{V1}/fees/invoices/{clean['id']}/cancel", json=reason))
    assert done["invoice"]["status"] == "cancelled" and done["cancel_reason"] == "Wrong student"
    assert await f.balance(child) == 10_000
    await f.close()


@pytest.mark.db
async def test_opening_balance(app) -> None:
    f = await fee_school(app)
    child = f.w.students[1]
    body = {
        "student_id": child,
        "amount_minor": 77_700,
        "due_on": str(school_today()),
        "note": "Carried over from the old register",
    }
    assert (await f.accountant.post(f"{V1}/fees/opening-balances", json=body)).status_code == 403
    await ok(await f.admin.post(f"{V1}/fees/opening-balances", json=body), 201)
    assert (await f.account(child))["ledger"][0]["entry_type"] == "opening_balance"
    assert await f.balance(child) == 77_700
    await f.close()


@pytest.mark.db
async def test_worker_bills_and_charges_late_fees_once(app) -> None:
    f = await fee_school(app)
    s = await ok(await f.admin.get(f"{V1}/fees/settings"))
    s.pop("currency_locked")
    await ok(await f.admin.put(f"{V1}/fees/settings", json={**s, "auto_invoice": True}))
    today = school_today()
    plan = await f.plan(
        frequency="annual",
        late_fee_kind="percent",
        late_fee_bp=200,
        late_fee_grace_days=3,
        installments=[
            {
                "label": "Full year",
                "issue_on": str(today - timedelta(days=20)),
                "due_on": str(today - timedelta(days=4)),
            }
        ],
    )
    await ok(await f.accountant.post(f"{V1}/fees/plans/{plan['id']}/assign", json={}))
    noon = datetime.combine(today, time(7, 0), UTC)  # past 8 in Kolkata
    for _ in range(3):
        assert await reminders.schedule(f.w.school, noon) == 1
        await f.run_jobs()
    child = f.w.students[0]
    (inv,) = await f.invoices(child)
    # Billed late by the school, so the family gets until today, and no late fee yet.
    assert inv["kind"] == "plan" and inv["due_on"] == str(today)
    assert await _late_fees(f, today + timedelta(days=3)) == 0
    assert await _late_fees(f, today + timedelta(days=4)) == 4
    assert await _late_fees(f, today + timedelta(days=5)) == 0
    late = next(i for i in await f.invoices(child) if i["kind"] == "late_fee")
    assert late["total_minor"] == share(TUITION + LAB, 200)
    assert await f.balance(child) == TUITION + LAB + late["total_minor"]
    # Before 8 in the morning nothing is added.
    early = datetime.combine(today, time(0, 30), UTC)
    assert await reminders.schedule(f.w.school, early) == 0
    await f.close()


async def _late_fees(f: FeeSchool, day: date) -> int:
    async with scoped_session(school_id=f.w.school) as db:
        return await billing.late_fees(db, await ledger.settings_row(db, f.w.school), day)
