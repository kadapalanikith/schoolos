"""Money arithmetic. Every amount is an integer number of minor units (paise): no floats, and no
rounding anywhere except in `share`, which rounds half up once."""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

SYMBOLS = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}


def share(amount: int, basis_points: int) -> int:
    """`basis_points` hundredths of a percent of an amount, rounded half up."""
    return (amount * basis_points + 5000) // 10000


def format_money(minor: int, currency: str = "INR") -> str:
    """₹1,25,000.50 (Indian grouping for rupees, thousands otherwise)."""
    sign, value = ("-" if minor < 0 else ""), abs(minor)
    whole, rest = str(value // 100), value % 100
    if currency == "INR" and len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups: list[str] = []
        while head:
            groups.insert(0, head[-2:])
            head = head[:-2]
        whole = ",".join([*groups, tail])
    else:
        whole = f"{int(whole):,}"
    symbol = SYMBOLS.get(currency, f"{currency} ")
    return f"{sign}{symbol}{whole}.{rest:02}"


def plain(minor: int) -> str:
    """1234.50, for spreadsheets."""
    return f"{'-' if minor < 0 else ''}{abs(minor) // 100}.{abs(minor) % 100:02}"


@dataclass(frozen=True)
class Charge:
    head_id: uuid.UUID | None
    description: str
    category: str
    gross: int
    tax_bp: int = 0


@dataclass(frozen=True)
class Relief:
    """An approved concession. `head_id` None: every line."""

    id: uuid.UUID
    kind: str
    head_id: uuid.UUID | None = None
    percent_bp: int | None = None
    amount: int | None = None


@dataclass
class Line:
    charge: Charge
    concession: int = 0
    tax: int = 0
    applied: list[dict[str, Any]] = field(default_factory=list)

    @property
    def net(self) -> int:
        return self.charge.gross - self.concession

    @property
    def total(self) -> int:
        return self.net + self.tax

    def reduce(self, relief: Relief, amount: int) -> int:
        taken = min(amount, self.net)
        if taken > 0:
            self.concession += taken
            self.applied.append(
                {"concession_id": str(relief.id), "kind": relief.kind, "amount_minor": taken}
            )
        return max(taken, 0)


def calculate(charges: Iterable[Charge], reliefs: Sequence[Relief]) -> list[Line]:
    """The fee calculation (docs/finance/FEE_CALCULATION.md):
    1. percentage concessions, each worked out on the line's full amount, never on a reduced one;
    2. fixed concessions, once per invoice, taken from the matching lines in order;
    3. a line never goes below zero;
    4. tax on what is left of each line."""
    lines = [Line(c) for c in charges]
    for r in reliefs:
        if r.percent_bp is not None:
            for line in lines:
                if r.head_id is None or r.head_id == line.charge.head_id:
                    line.reduce(r, share(line.charge.gross, r.percent_bp))
    for r in reliefs:
        if r.amount is not None:
            left = r.amount
            for line in lines:
                if left and (r.head_id is None or r.head_id == line.charge.head_id):
                    left -= line.reduce(r, left)
    for line in lines:
        line.tax = share(line.net, line.charge.tax_bp)
    return lines
