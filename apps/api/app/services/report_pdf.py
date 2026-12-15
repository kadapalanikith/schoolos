"""Report card PDFs (A4), drawn from the stored card only: the same card always gives the same
document. Text is shaped with HarfBuzz, and Indian scripts use the bundled Noto fonts (SIL Open
Font License, app/assets/fonts). Runs in a worker thread: see api/v1/report_cards.py."""

import base64
import io
import logging
from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import XPos, YPos
from PIL import Image

from app.schemas.academics import CardMark, ReportCardOut

logging.getLogger("fontTools").setLevel(logging.WARNING)
FONTS = Path(__file__).resolve().parents[1] / "assets" / "fonts"
SCRIPTS: dict[str, tuple[int, int]] = {
    "Devanagari": (0x0900, 0x097F),
    "Bengali": (0x0980, 0x09FF),
    "Gurmukhi": (0x0A00, 0x0A7F),
    "Gujarati": (0x0A80, 0x0AFF),
    "Oriya": (0x0B00, 0x0B7F),
    "Tamil": (0x0B80, 0x0BFF),
    "Telugu": (0x0C00, 0x0C7F),
    "Kannada": (0x0C80, 0x0CFF),
    "Malayalam": (0x0D00, 0x0D7F),
}
INK, MUTED, LINE, PANEL = (28, 38, 34), (94, 106, 100), (208, 216, 211), (245, 248, 246)
MARGIN = 14
WIDTH = 210 - 2 * MARGIN
ABSENT, EXEMPT, DASH = "Absent", "Exempt", "\N{EN DASH}"


def number(v: object) -> str:
    """12.50 -> 12.5, 80.00 -> 80"""
    return DASH if v is None else f"{float(str(v)):.2f}".rstrip("0").rstrip(".")


def day(d: date | None) -> str:
    return f"{d.day} {d:%b %Y}" if d else DASH


def mark_text(m: CardMark) -> str:
    if m.status == "scored":
        return f"{number(m.marks)} / {number(m.max_marks)}"
    return {"absent": ABSENT, "exempt": EXEMPT}.get(m.status, DASH)


class Card(FPDF):
    def __init__(self, text: str) -> None:
        super().__init__(format="A4")
        self.set_margins(MARGIN, MARGIN, MARGIN)
        self.set_auto_page_break(False)
        self.add_font("Noto", "", str(FONTS / "NotoSans-Regular.ttf"))
        self.add_font("Noto", "B", str(FONTS / "NotoSans-Bold.ttf"))
        used = [
            name
            for name, (low, high) in SCRIPTS.items()
            if any(low <= ord(c) <= high for c in text)
        ]
        for name in used:
            path = str(FONTS / f"NotoSans{name}-Regular.ttf")
            self.add_font(name, "", path)
            self.add_font(name, "B", path)
        if used:
            self.set_fallback_fonts(used)
            self.set_text_shaping(True)

    def text_style(
        self, size: float, *, bold: bool = False, color: tuple[int, int, int] = INK
    ) -> None:
        self.set_font("Noto", "B" if bold else "", size)
        self.set_text_color(*color)

    def line_text(
        self, w: float, h: float, text: str, align: str = "L", *, end: bool = False
    ) -> None:
        """One line. Text that doesn't fit is set smaller, and only then shortened, so it is
        never printed over its neighbour."""
        size = self.font_size_pt
        wide = self.get_string_width(text)
        if wide > w - 2:
            self.set_font_size(max(size * 0.7, size * (w - 2) / wide - 0.05))
        if self.get_string_width(text) > w - 2:
            while text and self.get_string_width(text + "…") > w - 2:
                text = text[:-1]
            text += "…"
        self.cell(
            w,
            h,
            text,
            align=align,
            new_x=XPos.LMARGIN if end else XPos.RIGHT,
            new_y=YPos.NEXT if end else YPos.TOP,
        )
        self.set_font_size(size)


def _rgb(hex_color: str) -> tuple[int, int, int]:
    return int(hex_color[1:3], 16), int(hex_color[3:5], 16), int(hex_color[5:7], 16)


def _header(pdf: Card, card: ReportCardOut) -> None:
    lay = card.layout
    accent = _rgb(lay.accent_color)
    x: float = MARGIN
    if lay.logo:
        try:
            image = Image.open(io.BytesIO(base64.b64decode(lay.logo.split(",", 1)[1])))
            if image.width * image.height <= 16_000_000:
                ratio = image.width / image.height
                w = min(24.0 * ratio, 40.0)
                pdf.image(image, x=MARGIN, y=MARGIN, w=w, h=w / ratio)
                x = MARGIN + w + 5
        except (OSError, ValueError, Image.DecompressionBombError):
            x = MARGIN  # a damaged logo must not stop a report card
    pdf.set_xy(x, MARGIN)
    room = 210 - MARGIN - x
    pdf.text_style(17, bold=True, color=accent)
    pdf.line_text(room, 8, lay.school_name)
    board = " · ".join(
        p
        for p in (
            lay.board,
            f"Affiliation {lay.affiliation_number}" if lay.affiliation_number else None,
        )
        if p
    )
    y = MARGIN + 8.5
    pdf.text_style(8.5, color=MUTED)
    for part in (lay.address, lay.contact, board):
        if part:
            pdf.set_xy(x, y)
            pdf.line_text(room, 4.4, part)
            y += 4.6
    y = max(y, MARGIN + 25) + 1
    pdf.set_fill_color(*accent)
    pdf.rect(MARGIN, y, WIDTH, 0.8, style="F")
    pdf.set_xy(MARGIN, y + 3.5)
    pdf.text_style(13, bold=True)
    pdf.line_text(WIDTH - 60, 7, card.title)
    pdf.text_style(10, color=MUTED)
    pdf.line_text(60, 7, " · ".join(p for p in (lay.term, lay.academic_year) if p), "R", end=True)


def _student(pdf: Card, card: ReportCardOut) -> None:
    d = card.data
    facts = [
        ("Student", d.student_name),
        ("Class", card.layout.section_label),
        ("Admission number", d.admission_number),
        ("Roll number", str(d.roll_number) if d.roll_number is not None else DASH),
        ("Date of birth", day(d.date_of_birth)),
        ("Class teacher", card.layout.class_teacher or DASH),
    ]
    top = pdf.get_y() + 2
    pdf.set_fill_color(*PANEL)
    pdf.rect(MARGIN, top, WIDTH, 25, style="F")
    col = WIDTH / 3
    for i, (label, value) in enumerate(facts):
        x, y = MARGIN + (i % 3) * col + 3, top + 2 + (i // 3) * 11.5
        pdf.set_xy(x, y)
        pdf.text_style(7.5, color=MUTED)
        pdf.line_text(col - 4, 4, label)
        pdf.set_xy(x, y + 4)
        pdf.text_style(10, bold=True)
        pdf.line_text(col - 4, 5.5, value)
    pdf.set_xy(MARGIN, top + 29)


def _marks(pdf: Card, card: ReportCardOut) -> None:
    d = card.data
    exams = len(d.exams)
    many = exams > 1
    show_grade = any(s.grade for s in d.subjects)
    show_pass = any(s.passed is not None for s in d.subjects)
    tail = (
        [("%", 16.0)]
        + ([("Grade", 18.0)] if show_grade else [])
        + ([("Result", 20.0)] if show_pass else [])
    )
    rest = WIDTH - sum(w for _, w in tail)
    subject_w = max(36.0, min(62.0, rest - exams * 26))
    exam_w = (rest - subject_w) / exams
    small = 7.5 if exams > 4 else 9
    rows = len(d.subjects) + 1
    row_h = max(4.6, min(7.2, 112 / rows))
    size = min(small, 9 if row_h > 5.5 else 8)

    pdf.set_fill_color(*_rgb(card.layout.accent_color))
    pdf.text_style(8 if exams <= 4 else 7, bold=True, color=(255, 255, 255))
    pdf.rect(MARGIN, pdf.get_y(), WIDTH, 8, style="F")
    pdf.line_text(subject_w, 8, "  Subject")
    for e in d.exams:
        x, y = pdf.get_x(), pdf.get_y()
        if many and _weighted(card):
            pdf.line_text(exam_w, 4.6, e.name, "C")
            pdf.set_xy(x, y + 3.9)
            pdf.line_text(exam_w, 3.6, f"weight {number(e.weight)}", "C")
            pdf.set_xy(x + exam_w, y)
        else:
            pdf.line_text(exam_w, 8, e.name if many else "Marks", "C")
    for label, w in tail:
        pdf.line_text(w, 8, label, "C")
    pdf.ln(8)
    pdf.set_draw_color(*LINE)
    for s in d.subjects:
        pdf.text_style(size, bold=True)
        pdf.line_text(subject_w, row_h, f"  {s.subject_name}")
        pdf.text_style(size)
        for m in s.exams:
            pdf.line_text(exam_w, row_h, mark_text(m), "C")
        pdf.line_text(16, row_h, number(s.percent), "C")
        if show_grade:
            pdf.line_text(18, row_h, s.grade or DASH, "C")
        if show_pass:
            text = DASH if s.passed is None else ("Pass" if s.passed else "Not passed")
            pdf.line_text(20, row_h, text, "C")
        pdf.ln(row_h)
        pdf.line(MARGIN, pdf.get_y(), MARGIN + WIDTH, pdf.get_y())
    pdf.set_fill_color(*PANEL)
    pdf.rect(MARGIN, pdf.get_y(), WIDTH, 7.5, style="F")
    pdf.text_style(size, bold=True)
    pdf.line_text(subject_w, 7.5, "  Total")
    for e in d.exams:
        pdf.line_text(exam_w, 7.5, f"{number(e.obtained)} / {number(e.maximum)}", "C")
    pdf.line_text(16, 7.5, number(d.percent), "C")
    if show_grade:
        pdf.line_text(18, 7.5, d.grade or DASH, "C")
    pdf.ln(10.5)


def _weighted(card: ReportCardOut) -> bool:
    return len({e.weight for e in card.data.exams}) > 1


def _summary(pdf: Card, card: ReportCardOut) -> None:
    d = card.data
    tiles = [("Percentage", f"{number(d.percent)}%" if d.percent is not None else DASH)]
    if d.grade:
        tiles.append(("Grade", d.grade))
    if d.result:
        tiles.append(("Result", "Pass" if d.result == "pass" else "Not passed"))
    if card.layout.show_rank and d.rank is not None:
        tiles.append(("Rank in class", str(d.rank)))
    if d.attendance:
        a = d.attendance
        tiles.append(("Attendance", f"{number(a.percent)}%" if a.percent is not None else DASH))
    w = (WIDTH - 3 * (len(tiles) - 1)) / len(tiles)
    top = pdf.get_y()
    for i, (label, value) in enumerate(tiles):
        x = MARGIN + i * (w + 3)
        pdf.set_draw_color(*LINE)
        pdf.rect(x, top, w, 14)
        pdf.set_xy(x, top + 1.5)
        pdf.text_style(7.5, color=MUTED)
        pdf.line_text(w, 4, label, "C")
        pdf.set_xy(x, top + 5.8)
        pdf.text_style(12, bold=True, color=_rgb(card.layout.accent_color))
        pdf.line_text(w, 6.5, value, "C")
    pdf.set_xy(MARGIN, top + 16)
    if d.attendance:
        a = d.attendance
        pdf.text_style(7.5, color=MUTED)
        pdf.line_text(
            WIDTH,
            4,
            f"Attendance {day(a.from_date)} to {day(a.to_date)}: {a.present} present, "
            f"{a.late} late, {a.absent} absent, {a.excused} on approved "
            "leave (not counted in the percentage).",
            end=True,
        )
    pdf.ln(2)


def _remarks(pdf: Card, card: ReportCardOut) -> None:
    if not card.layout.show_remarks:
        return
    for label, value in (
        ("Teacher's remarks", card.teacher_remark),
        ("Achievements", card.achievements),
        ("Areas for improvement", card.improvements),
    ):
        if not value:
            continue
        pdf.text_style(8, bold=True, color=_rgb(card.layout.accent_color))
        pdf.line_text(WIDTH, 4.6, label, end=True)
        pdf.text_style(8.5)
        pdf.multi_cell(WIDTH, 4.3, value, align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(1.6)


def _footer(pdf: Card, card: ReportCardOut) -> None:
    lay = card.layout
    if pdf.get_y() > 246:  # long remarks: signatures go on a second page rather than on top
        pdf.add_page()
        pdf.text_style(9, color=MUTED)
        pdf.line_text(WIDTH, 6, f"{card.data.student_name} · {card.title}", end=True)
    if lay.bands:
        pdf.set_y(max(pdf.get_y(), 240))
        key = []
        for i, b in enumerate(lay.bands):
            top = "100" if i == 0 else f"below {number(lay.bands[i - 1].min_percent)}"
            key.append(
                (
                    f"{b.label}: {number(b.min_percent)} to {top}%"
                    + (f" ({b.description})" if b.description else "")
                ).replace(" ", "\N{NO-BREAK SPACE}")
            )
        pdf.text_style(6.8, color=MUTED)
        pdf.multi_cell(WIDTH, 3.4, "Grades  " + "   ".join(key), align="L")
    y = 268
    col = WIDTH / 3
    names: Iterable[tuple[str | None, str]] = (
        (lay.class_teacher, "Class teacher"),
        (None, "Parent or guardian"),
        (lay.signatory_name, lay.signatory_title or "Authorised signatory"),
    )
    pdf.set_draw_color(*MUTED)
    for i, (name, role) in enumerate(names):
        x = MARGIN + i * col
        pdf.line(x + 4, y, x + col - 4, y)
        pdf.set_xy(x, y + 0.8)
        pdf.text_style(8, bold=True)
        pdf.line_text(col, 4, name or "", "C")
        pdf.set_xy(x, y + 4.6)
        pdf.text_style(7.5, color=MUTED)
        pdf.line_text(col, 4, role, "C")
    pdf.set_xy(MARGIN, 280)
    pdf.text_style(7, color=MUTED)
    if card.published_at:
        approved = f" Approved by {card.approved_by_name}." if card.approved_by_name else ""
        note = f"Published {day(card.published_at.date())}.{approved} Version {card.version}."
    else:
        note = "DRAFT. Not published."
    pdf.line_text(WIDTH, 3.6, f"{note} {lay.footer or ''}".strip(), "C", end=True)


def _watermark(pdf: Card, text: str) -> None:
    pdf.text_style(58, bold=True, color=(232, 236, 234))
    with pdf.rotation(45, 105, 148):
        pdf.text(105 - pdf.get_string_width(text) / 2, 158, text)


def render(cards: list[ReportCardOut], created: datetime) -> bytes:
    """One document with one card per student."""
    pdf = Card("".join(c.model_dump_json(exclude={"layout": {"logo"}}) for c in cards))
    pdf.set_creation_date(created)
    pdf.set_title(cards[0].title if cards else "Report cards")
    pdf.set_creator("SchoolOS")
    for card in cards:
        pdf.add_page()
        if card.status in ("draft", "in_review", "discarded"):
            _watermark(pdf, "DRAFT")
        elif card.status == "superseded":
            _watermark(pdf, "REPLACED")
        _header(pdf, card)
        _student(pdf, card)
        _marks(pdf, card)
        _summary(pdf, card)
        _remarks(pdf, card)
        _footer(pdf, card)
    return bytes(pdf.output())
