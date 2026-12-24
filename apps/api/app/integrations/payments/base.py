"""Provider-neutral online payments. Business code depends only on this module.

The payer pays on a page hosted by the provider. SchoolOS never sees a card number, a UPI PIN or
a bank password, and never believes the browser that comes back: a payment exists when a signed
webhook or the provider's own API says so (services/checkout.py).
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol

ErrorCode = Literal[
    "auth_failed", "rejected", "rate_limited", "unavailable", "uncertain", "in_progress"
]


class PaymentProviderError(Exception):
    """`uncertain`: the request may have been carried out. `unavailable`: it never arrived."""

    def __init__(self, code: ErrorCode) -> None:
        super().__init__(code)
        self.code: ErrorCode = code


@dataclass(frozen=True)
class Credentials:
    key_id: str
    key_secret: str = field(repr=False)
    # The current webhook secret first, then the previous one.
    webhook_secrets: tuple[str, ...] = field(repr=False, default=())


@dataclass(frozen=True)
class OrderRequest:
    reference: str  # ours, unique: 32 hex digits
    amount_minor: int
    currency: str
    description: str  # no names, classes or other personal data
    expires_at: datetime
    return_url: str
    webhook_path: str  # only the simulator uses it


@dataclass(frozen=True)
class CreatedOrder:
    provider_order_id: str
    checkout_url: str


@dataclass(frozen=True)
class ProviderPayment:
    """Money the provider has captured."""

    payment_id: str
    amount_minor: int
    currency: str


@dataclass(frozen=True)
class OrderState:
    status: Literal["open", "paid", "failed", "expired"]
    reference: str | None = None
    payments: tuple[ProviderPayment, ...] = ()


@dataclass(frozen=True)
class RefundState:
    refund_id: str
    payment_id: str
    amount_minor: int
    status: Literal["pending", "processed", "failed"]
    reference: str | None = None


@dataclass(frozen=True)
class ProviderEvent:
    """A verified webhook. Only what is needed to act on it: no contact details of the payer."""

    event_id: str
    event_type: str
    provider_order_id: str | None = None
    order: OrderState | None = None
    refund: RefundState | None = None

    def facts(self) -> dict[str, object]:
        """What is kept of it."""
        return {
            "order": self.provider_order_id,
            "status": self.order.status if self.order else None,
            "payments": [
                {"id": p.payment_id, "amount_minor": p.amount_minor}
                for p in (self.order.payments if self.order else ())
            ],
            "refund": self.refund.refund_id if self.refund else None,
        }


class PaymentProvider(Protocol):
    name: str

    async def create_order(self, request: OrderRequest) -> CreatedOrder: ...

    async def fetch_order(self, provider_order_id: str) -> OrderState: ...

    async def refund(
        self, payment_id: str, amount_minor: int, *, reference: str
    ) -> RefundState: ...

    async def fetch_refund(self, payment_id: str, refund_id: str) -> RefundState: ...

    def verify(self, body: bytes, headers: Mapping[str, str]) -> bool:
        """Checks the signature over the exact bytes received."""
        ...

    def parse(self, body: bytes, headers: Mapping[str, str]) -> ProviderEvent: ...
