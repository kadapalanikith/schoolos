"""Who can reach money and messages: other schools, other families, other roles, and the database
role itself."""

import re
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text

from app.db.session import scoped_session
from app.main import create_app
from tests.helpers import make_client, owner_sql
from tests.m2_helpers import ok, school_today
from tests.m3_helpers import PDF, b64
from tests.m4_helpers import V1, FeeSchool, fee_school

MIGRATION = (
    Path(__file__).resolve().parents[1] / "alembic/versions/20261216_0007_finance_communication.py"
)


def m4_tables() -> list[str]:
    return re.findall(r"CREATE TABLE (\w+) \(", MIGRATION.read_text(encoding="utf-8"))


@pytest.mark.db
async def test_every_table_is_locked_to_its_school() -> None:
    tables = m4_tables()
    assert len(tables) == 32
    rows = await owner_sql(
        "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity,"
        " (SELECT count(*) FROM pg_policies p WHERE p.tablename = c.relname)"
        " FROM pg_class c WHERE c.relname = ANY(:t) AND c.relkind = 'r'",
        {"t": tables},
    )
    assert {r[0] for r in rows} == set(tables)
    assert all(r[1] and r[2] and r[3] for r in rows), rows
    # Foreign keys between school tables carry the school, so a row can't point to another one.
    keys = await owner_sql(
        "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) FROM pg_constraint"
        " WHERE contype = 'f' AND conrelid::regclass::text = ANY(:t)",
        {"t": tables},
    )
    for table, name, definition in keys:
        if "REFERENCES schools" not in definition and "REFERENCES users" not in definition:
            assert "FOREIGN KEY (school_id, " in definition, (table, name)
    # Books are written once: the application can neither change nor delete them.
    grants = await owner_sql(
        "SELECT table_name, privilege_type FROM information_schema.role_table_grants"
        " WHERE grantee = 'schoolos_app' AND table_name = ANY(:t)",
        {"t": tables},
    )
    by_table: dict[str, set[str]] = {}
    for t, g in grants:
        by_table.setdefault(t, set()).add(g)
    for t in (
        "fee_invoice_lines",
        "fee_allocations",
        "fee_ledger_entries",
        "fee_receipts",
        "fee_reconciliations",
        "announcement_events",
        "messages",
    ):
        assert by_table[t] == {"SELECT", "INSERT"}, t
    for t in ("fee_invoices", "fee_payments", "fee_refunds", "fee_adjustments", "payment_events"):
        assert "DELETE" not in by_table[t], t


async def filled(app) -> tuple[FeeSchool, dict[str, str]]:
    """A school with one of everything."""
    f = await fee_school(app)
    await f.open_gateway()
    child = f.w.students[0]
    await ok(
        await f.admin.put(f"{V1}/communication/settings", json={"sms_enabled": True}),
    )
    plan = await f.plan()
    inv = await f.invoice(child, 50_000)
    p = (await f.pay(child, 10_000))["payment"]
    con = await ok(
        await f.accountant.post(
            f"{V1}/fees/concessions",
            json={"student_id": child, "kind": "need", "percent_bp": 100, "reason": "Family asked"},
        ),
        201,
    )
    adj = await ok(
        await f.accountant.post(
            f"{V1}/fees/adjustments",
            json={
                "kind": "waiver",
                "student_id": child,
                "invoice_id": inv["id"],
                "amount_minor": 100,
                "reason": "Goodwill",
            },
        ),
        201,
    )
    ref = await ok(
        await f.accountant.post(
            f"{V1}/fees/payments/{p['id']}/refunds",
            json={"kind": "reversal", "reason": "Wrong entry"},
        ),
        201,
    )
    order = await ok(await f.checkout(inv, 20_000), 201)
    ann = await ok(
        await f.admin.post(
            f"{V1}/announcements",
            json={
                "title": "Secret plans",
                "body": "Only for us",
                "audience": {"roles": ["parent"], "scope": "school", "ids": []},
            },
        ),
        201,
    )
    aid = ann["summary"]["id"]
    files = await ok(
        await f.admin.post(
            f"{V1}/announcements/{aid}/files", json={"file_name": "x.pdf", "data": b64(PDF)}
        ),
        201,
    )
    await ok(await f.admin.post(f"{V1}/announcements/{aid}/publish", json={}))
    conv = await ok(
        await f.parent.post(
            f"{V1}/conversations",
            json={"student_id": child, "topic": "fees", "subject": "Fees", "body": "Hello"},
        ),
        201,
    )
    await f.run_jobs()
    sent = await ok(await f.admin.get(f"{V1}/communication/deliveries"))
    return f, {
        "delivery_id": sent["items"][0]["id"],
        "student_id": child,
        "plan_id": plan["id"],
        "head_id": f.heads["Tuition"],
        "invoice_id": inv["id"],
        "payment_id": p["id"],
        "receipt_id": p["receipt_id"],
        "concession_id": con["id"],
        "adjustment_id": adj["id"],
        "refund_id": ref["id"],
        "order_id": order["id"],
        "account_id": f.account_id,
        "announcement_id": aid,
        "file_id": files["files"][0]["id"],
        "conversation_id": conv["conversation"]["id"],
    }


# What each request needs to get past validation.
BODIES: dict[str, dict] = {
    "decide": {"approve": True},
    "resolve": {"approve": True},
    "revoke": {"reason": "Because"},
    "cancel": {"reason": "Because"},
    "archive": {"reason": "Because"},
    "escalate": {"reason": "Because"},
    "outcome": {"outcome": "confirmed"},
    "refunds": {"amount_minor": 1, "method": "cash", "reason": "Because"},
    "reminders": {"paused": True},
    "messages": {"body": "Hello"},
    "status": {"active": True, "status": "active"},
    "files": {"file_name": "x.pdf", "data": b64(PDF)},
}
PREFIXES = (
    "/fees",
    "/me/fees",
    "/fee-documents",
    "/announcements",
    "/me/announcements",
    "/conversations",
    "/communication",
)


def m4_routes() -> list[tuple[str, str]]:
    out = []
    for path, methods in create_app().openapi()["paths"].items():
        if path.removeprefix(V1).startswith(PREFIXES):
            out += [(m.upper(), path) for m in methods]
    return sorted(out)


@pytest.mark.db
async def test_other_schools_and_strangers_find_nothing(app) -> None:
    """Every M4 address with an id, asked for with real ids of another school."""
    a, ids = await filled(app)
    b = await fee_school(app)
    before = await _state(a)
    tried = 0
    for method, path in m4_routes():
        names = re.findall(r"{(\w+)}", path)
        if not names or path.endswith("{kind}"):
            continue
        url = path
        for n in names:
            url = url.replace(f"{{{n}}}", ids[n])
        last = path.rsplit("/", 1)[1]
        body = BODIES.get(last, {})
        if last == "status" and "/heads/" in path:
            body = {"status": "active"}
        elif last == "status":
            body = {"active": True}
        for client in (b.admin, b.accountant, b.teacher, b.student, b.parent):
            r = await client.request(method, url, json=body if method != "GET" else None)
            assert r.status_code in (403, 404, 422), (method, path, r.status_code, r.text)
            assert "Secret plans" not in r.text and "Anu" not in r.text
        # An administrator passes the role check, so this is the tenant check itself.
        r = await b.admin.request(method, url, json=body if method != "GET" else None)
        if r.status_code == 422:
            assert method in ("PUT", "POST"), (method, path)
        tried += 1
    assert tried > 35
    assert await _state(a) == before
    # Ids of another school inside a body.
    for path, payload in (
        ("payments", {"student_id": ids["student_id"], "amount_minor": 5, "method": "cash"}),
        ("concessions", {"student_id": ids["student_id"], "kind": "need", "amount_minor": 5}),
    ):
        r = await b.accountant.post(
            f"{V1}/fees/{path}",
            json={**payload, "reason": "x y z"}
            if path == "concessions"
            else {**payload, "idempotency_key": "abcdefgh12"},
        )
        assert r.status_code == 404, r.text
    for report in ("outstanding", "collections", "billed"):
        rows = (await ok(await b.admin.get(f"{V1}/fees/reports/{report}")))["rows"]
        assert rows == []
    await b.close()
    await a.close()


async def _state(f: FeeSchool) -> list:
    async with scoped_session(school_id=f.w.school) as db:
        rows = await db.execute(
            text(
                "SELECT id, status FROM message_deliveries UNION ALL"
                " SELECT id, status FROM fee_refunds UNION ALL SELECT id, status FROM fee_payments"
                " UNION ALL SELECT id, status FROM fee_invoices UNION ALL"
                " SELECT id, status FROM fee_concessions UNION ALL"
                " SELECT id, status FROM announcements UNION ALL"
                " SELECT id, status FROM conversations ORDER BY 1"
            )
        )
        return list(rows.all())


@pytest.mark.db
async def test_queries_without_a_school_see_nothing(app) -> None:
    f, _ = await filled(app)
    other = uuid.uuid4()
    async with scoped_session(school_id=other) as db:
        for t in m4_tables():
            n = (await db.execute(text(f"SELECT count(*) FROM {t}"))).scalar_one()
            assert n == 0, t
    with pytest.raises(Exception, match="row-level security"):
        async with scoped_session(school_id=other) as db:
            await db.execute(
                text(
                    "INSERT INTO fee_heads (id, school_id, name, category)"
                    " VALUES (gen_random_uuid(), :s, 'Stolen', 'other')"
                ),
                {"s": f.w.school},
            )
    await f.close()


@pytest.mark.db
async def test_roles(app) -> None:
    """Teachers, students and guardians never reach the office's financial functions, and the
    accountant doesn't reach approvals or anything outside finance."""
    f, ids = await filled(app)
    office = [r for r in m4_routes() if r[1].startswith((f"{V1}/fees", f"{V1}/communication/"))]
    assert len(office) > 45
    for method, path in office:
        url = re.sub(r"{(\w+)}", lambda m: ids.get(m.group(1), "outstanding"), path)
        for client in (f.teacher, f.student, f.parent):
            r = await client.request(method, url, json={} if method != "GET" else None)
            assert r.status_code == 403, (method, path, r.status_code)
    for method, path in (
        ("POST", f"/fees/refunds/{ids['refund_id']}/decide"),
        ("POST", f"/fees/concessions/{ids['concession_id']}/decide"),
        ("POST", f"/fees/adjustments/{ids['adjustment_id']}/decide"),
        ("POST", "/fees/opening-balances"),
        ("PUT", "/fees/settings"),
        ("GET", "/fees/gateway"),
        ("GET", "/communication/settings"),
        ("GET", "/school/members"),
        ("GET", "/school/audit"),
        ("GET", "/announcements"),
        ("GET", "/conversations"),
        ("GET", "/students/mine"),
    ):
        r = await f.accountant.request(method, V1 + path, json={} if method != "GET" else None)
        assert r.status_code in (403, 404), (path, r.status_code)
    # A teacher sees no ledger, not even of their own class, nor any document.
    for path in (
        f"/me/fees/children/{ids['student_id']}",
        f"/fee-documents/invoices/{ids['invoice_id']}/pdf",
        f"/fee-documents/receipts/{ids['receipt_id']}/pdf",
        f"/fee-documents/statements/{ids['student_id']}/pdf",
    ):
        for client in (f.teacher, f.student):
            assert (await client.get(V1 + path)).status_code in (403, 404), path
    await f.close()


@pytest.mark.db
async def test_guardians_see_verified_children_only(app) -> None:
    f, ids = await filled(app)
    c = f.parent
    (child,) = await ok(await c.get(f"{V1}/me/fees/children"))
    assert child["student_id"] == ids["student_id"] and child["outstanding_minor"] == 40_000
    family = await ok(await c.get(f"{V1}/me/fees/children/{ids['student_id']}"))
    assert family["open_order"] and family["payments"][0]["receipt_number"]
    assert "reason" not in str(family)  # why a concession or refund was given is the office's
    other = f.w.students[1]
    inv = await f.invoice(other, 777)
    paid = (await f.pay(other, 100))["payment"]
    for path in (
        f"/me/fees/children/{other}",
        f"/me/fees/invoices/{inv['id']}",
        f"/fee-documents/invoices/{inv['id']}/pdf",
        f"/fee-documents/receipts/{paid['receipt_id']}/pdf",
        f"/fee-documents/statements/{other}/pdf",
    ):
        assert (await c.get(V1 + path)).status_code == 404, path
    # Drafts are the office's working papers.
    draft = await ok(
        await f.accountant.post(
            f"{V1}/fees/invoices",
            json={
                "student_id": ids["student_id"],
                "title": "Maybe",
                "due_on": str(school_today()),
                "lines": [{"head_id": ids["head_id"], "amount_minor": 5}],
            },
        ),
        201,
    )
    r = await c.get(f"{V1}/me/fees/invoices/{draft['invoice']['id']}")
    assert r.status_code == 404
    # The link is revoked: everything is gone at once, the open payment too.
    async with scoped_session(school_id=f.w.school) as db:
        await db.execute(
            text(
                "UPDATE guardian_links SET status = 'revoked', revoked_by = verified_by,"
                " revoked_at = now()"
            )
        )
    assert await ok(await c.get(f"{V1}/me/fees/children")) == []
    for path in (
        f"/me/fees/children/{ids['student_id']}",
        f"/me/fees/orders/{ids['order_id']}",
        f"/fee-documents/receipts/{ids['receipt_id']}/pdf",
    ):
        assert (await c.get(V1 + path)).status_code == 404, path
    await f.close()


@pytest.mark.db
async def test_students_see_dues_only_if_the_school_allows_it(app) -> None:
    f = await fee_school(app)
    await f.invoice(f.w.students[0], 9_000)
    r = await ok(await f.student.get(f"{V1}/me/fees/own"))
    assert r == {"enabled": False, "currency": "INR", "items": []}
    s = await ok(await f.admin.get(f"{V1}/fees/settings"))
    s.pop("currency_locked")
    await ok(await f.admin.put(f"{V1}/fees/settings", json={**s, "students_see_fees": True}))
    (item,) = (await ok(await f.student.get(f"{V1}/me/fees/own")))["items"]
    assert set(item) == {"title", "due_on", "total_minor", "outstanding_minor", "status"}
    await f.close()


async def test_anonymous_callers_get_nothing(app) -> None:
    async with make_client(app) as c:
        for method, path in m4_routes():
            url = re.sub(r"{\w+}", str(uuid.uuid4()), path)
            assert (await c.request(method, url)).status_code == 401, path
