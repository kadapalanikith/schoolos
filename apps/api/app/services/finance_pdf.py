"""Invoices, receipts, statements, concession records and reports as PDF (A4).

Names, lines and amounts come from what was stored when the document was issued. A receipt, with
its issue time as the PDF's creation time, is byte for byte the same whenever it is printed; an
invoice adds what has been paid since. Text layout and Indian scripts come from report_pdf.Card.
Runs in a worker thread."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from fpdf.enums import XPos, YPos

from app.schemas.finance import ConcessionOut, InvoiceDetail, LedgerLine
from app.schemas.ops import Report
from app.services.money import format_money
from app.services.report_pdf import DASH, INK, LINE, MARGIN, MUTED, PANEL, WIDTH, Card, day

ACCENT = (31, 111, 84)
BOTTOM = 270


@dataclass(frozen=True)
class Column:
    label: str
    width: float
    align: str = "L"


def _start(texts: Any, created: datetime) -> Card:
    pdf = Card(str(texts))
    pdf.set_creation_date(created)
    pdf.set_title("SchoolOS document")
    pdf.set_creator("SchoolOS")
    return pdf


def _head(pdf: Card, h: dict[str, Any], title: str, number: str | None) -> None:
    """The school's letterhead and the title of the document, on a new page."""
    pdf.add_page()
    pdf.text_style(16, bold=True, color=ACCENT)
    pdf.line_text(WIDTH, 8, h["school_name"], end=True)
    pdf.text_style(8.5, color=MUTED)
    tax = (
        f"{h['tax_label']} registration {h['tax_registration']}"
        if h.get("tax_registration")
        else None
    )
    for part in (h.get("school_address"), h.get("school_contact"), tax):
        if part:
            pdf.line_text(WIDTH, 4.4, part, end=True)
    y = pdf.get_y() + 2
    pdf.set_fill_color(*ACCENT)
    pdf.rect(MARGIN, y, WIDTH, 0.8, style="F")
    pdf.set_xy(MARGIN, y + 4)
    pdf.text_style(13, bold=True)
    pdf.line_text(WIDTH - 70, 7, title)
    pdf.text_style(10, bold=True)
    pdf.line_text(70, 7, number or "", "R", end=True)


def _banner(pdf: Card, text: str) -> None:
    pdf.ln(2)
    pdf.set_fill_color(253, 240, 220)
    pdf.rect(MARGIN, pdf.get_y(), WIDTH, 8, style="F")
    pdf.text_style(9, bold=True, color=(140, 80, 0))
    pdf.line_text(WIDTH, 8, text, "C", end=True)


def _facts(pdf: Card, facts: Sequence[tuple[str, str | None]]) -> None:
    rows = (len(facts) + 2) // 3
    top, col = pdf.get_y() + 2, WIDTH / 3
    pdf.set_fill_color(*PANEL)
    pdf.rect(MARGIN, top, WIDTH, rows * 11.5 + 2, style="F")
    for i, (label, value) in enumerate(facts):
        x, y = MARGIN + (i % 3) * col + 3, top + 2 + (i // 3) * 11.5
        pdf.set_xy(x, y)
        pdf.text_style(7.5, color=MUTED)
        pdf.line_text(col - 4, 4, label)
        pdf.set_xy(x, y + 4)
        pdf.text_style(9.5, bold=True)
        pdf.line_text(col - 4, 5.5, value or DASH)
    pdf.set_xy(MARGIN, top + rows * 11.5 + 6)


def _table(
    pdf: Card,
    columns: Sequence[Column],
    rows: Sequence[Sequence[str]],
    new_page: Callable[[], None],
    size: float = 9,
) -> None:
    """Continues on as many pages as it needs, repeating its header."""

    def header() -> None:
        pdf.set_fill_color(*ACCENT)
        pdf.rect(MARGIN, pdf.get_y(), WIDTH, 7, style="F")
        pdf.text_style(size - 0.5, bold=True, color=(255, 255, 255))
        for c in columns:
            pdf.line_text(c.width, 7, f" {c.label} ", c.align)
        pdf.ln(7)

    header()
    pdf.set_draw_color(*LINE)
    for row in rows:
        if pdf.get_y() + 6.4 > BOTTOM:
            new_page()
            header()
            pdf.set_draw_color(*LINE)
        pdf.text_style(size)
        for c, value in zip(columns, row, strict=True):
            pdf.line_text(c.width, 6.4, f" {value} ", c.align)
        pdf.ln(6.4)
        pdf.line(MARGIN, pdf.get_y(), MARGIN + WIDTH, pdf.get_y())


def _sums(pdf: Card, rows: Sequence[tuple[str, str, bool]]) -> None:
    pdf.ln(2)
    for label, value, strong in rows:
        pdf.text_style(10.5 if strong else 9, bold=strong, color=INK if strong else MUTED)
        pdf.line_text(WIDTH - 45, 6, label, "R")
        pdf.line_text(45, 6, f"{value} ", "R", end=True)


def _foot(pdf: Card, h: dict[str, Any], note: str) -> None:
    pdf.set_xy(MARGIN, max(pdf.get_y() + 4, 274))
    pdf.text_style(7.5, color=MUTED)
    if h.get("footer"):
        pdf.line_text(WIDTH, 4, h["footer"], "C", end=True)
    pdf.line_text(WIDTH, 4, note, "C", end=True)


def _text(pdf: Card, text: str, size: float = 9) -> None:
    pdf.text_style(size, color=MUTED)
    pdf.multi_cell(WIDTH, 4.6, text, align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)


# ---- documents ---------------------------------------------------------------------------------


def invoices(
    items: Sequence[tuple[InvoiceDetail, dict[str, Any]]], created: datetime, as_of: date
) -> bytes:
    """What was billed, with what has been paid up to `as_of`."""
    pdf = _start([i.model_dump() for i, _ in items] + [h for _, h in items], created)
    for d, h in items:
        inv = d.invoice

        def money(n: int, currency: str = inv.currency) -> str:
            return format_money(n, currency)

        def page(
            h: dict[str, Any] = h, number: str | None = inv.number, kind: str = inv.status
        ) -> None:
            _head(pdf, h, "Fee invoice", number)
            if kind == "cancelled":
                _banner(pdf, "CANCELLED")
            if number is None:
                _banner(pdf, "DRAFT. Not issued, nothing to pay.")

        page()
        _facts(
            pdf,
            [
                ("Student", h["student_name"]),
                ("Admission number", h["admission_number"]),
                ("Class", h["section_label"]),
                ("Invoice date", day(inv.issue_on)),
                ("Due date", day(inv.due_on)),
                ("Academic year", d.academic_year),
            ],
        )
        pdf.text_style(11, bold=True)
        pdf.line_text(WIDTH, 7, inv.title, end=True)
        taxed = d.tax_minor > 0
        reduced = d.concession_minor > 0
        extra = 30 * (taxed + reduced)
        columns = [Column("Fee", WIDTH - 60 - extra), Column("Amount", 30, "R")]
        columns += [Column("Concession", 30, "R")] if reduced else []
        columns += [Column(d.tax_label, 30, "R")] if taxed else []
        columns += [Column("Total", 30, "R")]
        rows = []
        for x in d.lines:
            row = [x.description, money(x.gross_minor)]
            row += [money(-x.concession_minor)] if reduced else []
            row += [f"{money(x.tax_minor)} ({x.tax_rate_bp / 100:g}%)"] if taxed else []
            rows.append([*row, money(x.total_minor)])
        _table(pdf, columns, rows, page)
        _sums(
            pdf,
            [
                ("Total", money(inv.total_minor), True),
                *([("Paid", money(-inv.paid_minor), False)] if inv.paid_minor else []),
                *([("Credited", money(-inv.credited_minor), False)] if inv.credited_minor else []),
                ("To pay", money(inv.outstanding_minor), True),
            ],
        )
        if d.cancel_reason:
            pdf.ln(2)
            _text(pdf, f"Cancelled: {d.cancel_reason}")
        _foot(pdf, h, f"Payments shown up to {day(as_of)}. Issued with SchoolOS.")
    return bytes(pdf.output())


def receipts(items: Sequence[tuple[str, int, date, dict[str, Any]]], created: datetime) -> bytes:
    """(number, amount, issued on, stored document) of payments and refunds."""
    pdf = _start([d for *_, d in items], created)
    for number, amount, issued_on, d in items:

        def money(n: int, currency: str = d["currency"]) -> str:
            return format_money(n, currency)

        kind = d.get("refund_kind")
        title = {None: "Payment receipt", "refund": "Refund receipt"}.get(kind, "Payment reversal")

        def page(d: dict[str, Any] = d, title: str = title, number: str = number) -> None:
            _head(pdf, d, title, number)
            if d["test_mode"]:
                _banner(pdf, "TEST PAYMENT. No money was received.")

        page()
        facts: list[tuple[str, str | None]] = [
            ("Student", d["student_name"]),
            ("Admission number", d["admission_number"]),
            ("Class", d["section_label"]),
            ("Date", day(issued_on)),
            ("Method", d["method"]),
            ("Reference", d["reference"]),
        ]
        if kind:
            facts += [("Original receipt", d["original_receipt"])]
        else:
            facts += [("Received on", day(date.fromisoformat(d["received_on"])))]
            facts += [("Bank", d["bank_name"])] if d["bank_name"] else []
        _facts(pdf, facts)
        pdf.text_style(18, bold=True, color=ACCENT)
        pdf.line_text(WIDTH, 11, money(amount), end=True)
        pdf.ln(1)
        if kind:
            _text(pdf, f"Reason: {d['reason']}")
        else:
            rows = [
                [x["invoice_number"] or DASH, x["title"], money(x["amount_minor"])]
                for x in d["lines"]
            ]
            if d["credit_minor"]:
                rows.append([DASH, "Kept as credit for later fees", money(d["credit_minor"])])
            _table(
                pdf,
                [
                    Column("Invoice", 45),
                    Column("For", WIDTH - 80),
                    Column("Amount", 35, "R"),
                ],
                rows,
                page,
            )
        balance = d["balance_minor"]
        label = "Balance to pay" if balance >= 0 else "Credit held by the school"
        _sums(pdf, [(f"{label} after this", money(abs(balance)), True)])
        _foot(pdf, d, "Computer-generated receipt, valid without a signature. SchoolOS.")
    return bytes(pdf.output())


def statement(
    h: dict[str, Any],
    lines: Sequence[LedgerLine],
    opening: int,
    start: date,
    end: date,
    created: datetime,
) -> bytes:
    pdf = _start([h, [x.description for x in lines]], created)

    def money(n: int) -> str:
        return format_money(n, h["currency"])

    def page() -> None:
        _head(pdf, h, "Fee statement", f"{day(start)} to {day(end)}")

    page()
    _facts(
        pdf,
        [
            ("Student", h["student_name"]),
            ("Admission number", h["admission_number"]),
            ("Class", h["section_label"]),
        ],
    )
    rows = [[day(start), "Balance at the start", "", "", money(opening)]] + [
        [
            day(x.occurred_on),
            x.description,
            money(x.amount_minor) if x.amount_minor > 0 else "",
            money(-x.amount_minor) if x.amount_minor <= 0 else "",
            money(x.balance_minor),
        ]
        for x in lines
    ]
    _table(
        pdf,
        [
            Column("Date", 24),
            Column("Entry", WIDTH - 111),
            Column("Charged", 29, "R"),
            Column("Paid or credited", 29, "R"),
            Column("Balance", 29, "R"),
        ],
        rows,
        page,
        8.5,
    )
    closing = lines[-1].balance_minor if lines else opening
    charged = sum(x.amount_minor for x in lines if x.amount_minor > 0)
    paid = -sum(x.amount_minor for x in lines if x.amount_minor < 0)
    if pdf.get_y() > BOTTOM - 24:
        page()
    _sums(
        pdf,
        [
            ("Charged in this period", money(charged), False),
            ("Paid or credited in this period", money(paid), False),
            (
                "Balance to pay" if closing >= 0 else "Credit held by the school",
                money(abs(closing)),
                True,
            ),
        ],
    )
    _foot(pdf, h, "Issued with SchoolOS.")
    return bytes(pdf.output())


def concession(h: dict[str, Any], c: ConcessionOut, created: datetime) -> bytes:
    pdf = _start([h, c.model_dump()], created)
    _head(pdf, h, "Concession record", c.status.capitalize())
    value = (
        f"{c.percent_bp / 100:g}%"
        if c.percent_bp
        else f"{format_money(c.amount_minor or 0, h['currency'])} per invoice"
    )
    _facts(
        pdf,
        [
            ("Student", c.student_name),
            ("Admission number", c.admission_number),
            ("Class", h["section_label"]),
            ("Kind", c.kind.capitalize()),
            ("Value", value),
            ("Applies to", c.head_name or "All fees"),
            ("Valid", f"{day(c.starts_on)} to {day(c.ends_on)}"),
            ("Requested by", c.requested_by_name),
            ("Requested on", day(c.requested_at.date())),
            ("Decided by", c.decided_by_name),
            ("Decided on", day(c.decided_at.date()) if c.decided_at else None),
        ],
    )
    _text(pdf, f"Reason: {c.reason}", 10)
    if c.decision_note:
        _text(pdf, f"Decision: {c.decision_note}", 10)
    if c.revoke_reason:
        _text(pdf, f"Revoked: {c.revoke_reason}", 10)
    _foot(pdf, h, "Issued with SchoolOS.")
    return bytes(pdf.output())


def table_report(r: Report) -> bytes:
    """Any finance report. Number columns are recognised by their content."""
    rows = [["" if v is None else str(v) for v in row] for row in r.rows]
    pdf = _start([r.title, r.school_name, r.columns, rows], r.generated_at)
    head = {"school_name": r.school_name}

    def page() -> None:
        _head(pdf, head, r.title, r.subtitle)
        pdf.ln(2)

    page()
    weights = [
        max(4, min(34, max(len(c), *(len(row[i]) for row in rows[:400])) if rows else len(c)))
        for i, c in enumerate(r.columns)
    ]
    columns = [
        Column(
            c,
            WIDTH * weights[i] / sum(weights),
            "R" if rows and all(_numeric(row[i]) for row in rows) else "L",
        )
        for i, c in enumerate(r.columns)
    ]
    _table(pdf, columns, rows, page, 8)
    if not rows:
        pdf.ln(3)
        _text(pdf, "No records for this selection.")
    for n in r.notes:
        pdf.ln(1)
        _text(pdf, n, 8)
    return bytes(pdf.output())


def _numeric(v: str) -> bool:
    return not v or v.lstrip("-").replace(".", "", 1).isdigit()
