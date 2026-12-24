"""M4 fixtures: a school that bills fees, with an accountant and an administrator who approve each
other's work, over the real API."""

import json
import secrets
import uuid
from datetime import timedelta
from typing import Any

from httpx import AsyncClient

from app.db.session import scoped_session
from app.models import PaymentGatewayAccount
from app.services import checkout, handlers, jobs
from tests.helpers import login, make_client, seed_member, use_school
from tests.m2_helpers import ok, school_today
from tests.m3_helpers import V1, School, code, open_school

__all__ = ["V1", "FeeSchool", "code", "fee_school", "ok"]
TUITION, LAB = 1_000_000, 200_000  # 10,000.00 and 2,000.00


class FeeSchool:
    def __init__(self, s: School, accountant: AsyncClient) -> None:
        self.s, self.w, self.app = s, s.w, s.app
        self.admin, self.parent, self.student = s.admin, s.parent, s.student
        self.teacher, self.accountant = s.teacher, accountant
        self.heads: dict[str, str] = {}
        self.account_id = ""

    async def close(self) -> None:
        await self.accountant.aclose()
        await self.s.close()

    # ---- setup ----

    async def head(self, name: str, category: str = "tuition", tax_bp: int = 0) -> str:
        if name not in self.heads:
            h = await ok(
                await self.accountant.post(
                    f"{V1}/fees/heads",
                    json={"name": name, "category": category, "tax_rate_bp": tax_bp},
                ),
                201,
            )
            self.heads[name] = h["id"]
        return self.heads[name]

    async def plan_body(self, **extra: Any) -> dict:
        today = school_today()
        return {
            "name": "Class 6 fees",
            "class_id": self.w.class_id,
            "frequency": "half_yearly",
            "effective_from": str(today - timedelta(days=60)),
            "items": [
                {"head_id": await self.head("Tuition"), "amount_minor": TUITION},
                {"head_id": await self.head("Lab", "lab"), "amount_minor": LAB, "charged": "first"},
            ],
            "installments": [
                {
                    "label": "Term 1",
                    "issue_on": str(today - timedelta(days=5)),
                    "due_on": str(today + timedelta(days=5)),
                },
                {
                    "label": "Term 2",
                    "issue_on": str(today + timedelta(days=60)),
                    "due_on": str(today + timedelta(days=70)),
                },
            ],
            **extra,
        }

    async def plan(self, **extra: Any) -> dict:
        """Prepared by the accountant, approved by the administrator."""
        p = await ok(
            await self.accountant.post(f"{V1}/fees/plans", json=await self.plan_body(**extra)), 201
        )
        return await ok(await self.admin.post(f"{V1}/fees/plans/{p['id']}/activate"))

    async def bill(self, **extra: Any) -> list[dict]:
        """One plan, every student of the class, the first installment issued."""
        p = await self.plan(**extra)
        await ok(await self.accountant.post(f"{V1}/fees/plans/{p['id']}/assign", json={}))
        await ok(await self.accountant.post(f"{V1}/fees/invoices/generate", json={"issue": True}))
        return await self.invoices()

    async def invoices(self, student: str | None = None) -> list[dict]:
        items = (await ok(await self.accountant.get(f"{V1}/fees/invoices")))["items"]
        return [i for i in items if student in (None, i["student_id"])]

    async def invoice(self, student: str, amount: int, *, due_in: int = 10) -> dict:
        d = await ok(
            await self.accountant.post(
                f"{V1}/fees/invoices",
                json={
                    "student_id": student,
                    "title": "Extra fee",
                    "due_on": str(school_today() + timedelta(days=due_in)),
                    "lines": [{"head_id": await self.head("Tuition"), "amount_minor": amount}],
                    "issue": True,
                },
            ),
            201,
        )
        return d["invoice"]

    # ---- money ----

    async def pay(self, student: str, amount: int, status: int = 201, **extra: Any) -> dict:
        body = {
            "student_id": student,
            "amount_minor": amount,
            "method": "cash",
            "idempotency_key": secrets.token_hex(12),
            **extra,
        }
        return await ok(await self.accountant.post(f"{V1}/fees/payments", json=body), status)

    async def account(self, student: str) -> dict:
        return await ok(await self.accountant.get(f"{V1}/fees/accounts/{student}"))

    async def balance(self, student: str) -> int:
        """Checks on the way that the ledger, the invoices and the credit tell the same story."""
        a = await self.account(student)
        s = a["summary"]
        assert sum(x["amount_minor"] for x in a["ledger"]) == s["balance_minor"]
        assert s["balance_minor"] == s["outstanding_minor"] - s["credit_minor"]
        return s["balance_minor"]

    # ---- online ----

    async def open_gateway(self) -> None:
        g = await ok(
            await self.admin.post(
                f"{V1}/fees/gateway", json={"provider": "simulator", "label": "Test payments"}
            ),
            201,
        )
        self.account_id = g["accounts"][0]["id"]
        if not g["accounts"][0]["active"]:
            await ok(
                await self.admin.post(
                    f"{V1}/fees/gateway/{self.account_id}/status", json={"active": True}
                )
            )

    async def checkout(
        self, invoice: dict, amount: int | None = None, key: str | None = None, **extra: Any
    ) -> Any:
        return await self.parent.post(
            f"{V1}/me/fees/checkout",
            json={
                "student_id": invoice["student_id"],
                "allocations": [
                    {
                        "invoice_id": invoice["id"],
                        "amount_minor": amount or invoice["outstanding_minor"],
                    }
                ],
                "idempotency_key": key or secrets.token_hex(12),
                **extra,
            },
        )

    async def event(self, order: dict, status: str = "paid", **changes: Any) -> bytes:
        """The body the simulator would send for this order."""
        from app.integrations.payments import simulator

        d = await simulator.load(order["checkout_url"].rsplit("/", 1)[1])
        assert d
        d |= {"status": status, "payment_id": "simpay_" + secrets.token_hex(8), **changes}
        if status == "paid":
            await simulator.save(d["id"], d)
        return json.dumps(
            {"event_id": secrets.token_hex(12), "event": f"order.{status}", "order": d}
        ).encode()

    async def sign(self, body: bytes) -> str:
        async with scoped_session(school_id=self.w.school) as db:
            a = await db.get(PaymentGatewayAccount, uuid.UUID(self.account_id))
            assert a
            return checkout.provider_for(a).sign(body)  # type: ignore[attr-defined]

    async def webhook(self, body: bytes, signature: str | None = None, path: str = "") -> Any:
        async with make_client(self.app) as c:
            return await c.post(
                path or f"{V1}/webhooks/payments/{self.w.school}/{self.account_id}",
                content=body,
                headers={
                    "content-type": "application/json",
                    "x-simulator-signature": signature or await self.sign(body),
                },
            )

    async def run_jobs(self) -> int:
        handlers.register()
        return await jobs.run_due_jobs(self.w.school)


async def fee_school(app: Any) -> FeeSchool:
    s = await open_school(app)
    accountant = make_client(app)
    person = await seed_member(s.w.school, "accountant")
    await login(accountant, person)
    await use_school(accountant, person.memberships["accountant"])
    return FeeSchool(s, accountant)
