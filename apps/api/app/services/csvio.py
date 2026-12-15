"""CSV export and import helpers.

Exports neutralise spreadsheet formula injection: a cell starting with = + - @ (or a tab /
carriage return) is prefixed with an apostrophe so Excel/Sheets treat it as text.
"""

import csv
import io
from collections.abc import Iterable, Iterator, Sequence
from datetime import date
from typing import Any

from fastapi.responses import Response

_DANGEROUS = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value: Any) -> str:
    if value is None:
        return ""
    s = value.isoformat() if isinstance(value, date) else str(value)
    if s and s[0] in _DANGEROUS:
        # Plain negative numbers are harmless; everything else is quoted as text.
        try:
            float(s)
            return s
        except ValueError:
            return "'" + s
    return s


def to_csv(header: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(header)
    for row in rows:
        w.writerow([safe_cell(v) for v in row])
    return buf.getvalue()


def csv_response(filename: str, header: Sequence[str], rows: Iterable[Sequence[Any]]) -> Response:
    # UTF-8 BOM so Excel opens Indian-language names correctly.
    body = "﻿" + to_csv(header, rows)
    safe_name = "".join(c if c.isalnum() or c in "-_." else "-" for c in filename)
    return Response(
        content=body.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}"',
            "Cache-Control": "no-store",
        },
    )


def _records(reader: Any) -> Iterator[list[str]]:
    try:
        yield from reader
    except csv.Error as exc:
        raise ValueError(
            f"The file couldn't be read near line {reader.line_num}. Check for unmatched quotes."
        ) from exc


def read_csv(text: str, *, max_rows: int) -> tuple[list[str], list[dict[str, str]]]:
    """Parse CSV text into normalised headers and row dicts. Raises ValueError."""
    if text.startswith("﻿"):
        text = text[1:]
    if "\x00" in text:
        raise ValueError("This isn't a text file. Save the sheet as CSV (UTF-8) and try again.")
    reader = csv.reader(io.StringIO(text), strict=True)
    try:
        raw_header = next(_records(reader))
    except StopIteration as exc:
        raise ValueError("The file is empty.") from exc
    header = [h.strip().lower().replace(" ", "_") for h in raw_header]
    rows: list[dict[str, str]] = []
    # strict=True turns a stray or unclosed quote into an error: otherwise every following row
    # would silently become part of one cell.
    for values in _records(reader):
        if not any(v.strip() for v in values):
            continue
        if len(rows) >= max_rows:
            raise ValueError(
                f"The file has more than {max_rows} rows. Split it into smaller files."
            )
        rows.append(
            {header[i]: (values[i].strip() if i < len(values) else "") for i in range(len(header))}
        )
    return header, rows
