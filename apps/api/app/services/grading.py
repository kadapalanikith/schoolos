"""The grading engine: pure functions, exact decimal arithmetic, no school policy of its own.

Everything a school can decide is an input (`Rules`): grade bands, whether an absence counts as
zero, how an overall pass is decided, whether a rank is shown. Published results store the rules
they were calculated with, so a historical result never depends on today's settings.

Definitions (docs/academics/GRADING_AND_REPORT_CARDS.md):
- percent = 100 x obtained / maximum, rounded half-up to 2 decimals. Grades are looked up from
  the rounded figure, so the percentage shown and the grade next to it always agree.
- scored: counted. exempt: never counted. missing (no mark on record): never counted, and the
  overall result stays undecided. absent: counts as zero, or is left out and leaves the overall
  result undecided, as the school chooses.
- subject pass: the paper's pass marks if set; otherwise the grade band's pass flag if set;
  otherwise there's no pass/fail for the subject.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

HUNDRED = Decimal(100)
CENT = Decimal("0.01")


def round2(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def percent_of(obtained: Decimal, maximum: Decimal) -> Decimal | None:
    return round2(HUNDRED * obtained / maximum) if maximum > 0 else None


@dataclass(frozen=True)
class Band:
    label: str
    min_percent: Decimal
    description: str | None = None
    is_pass: bool | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "min_percent": str(self.min_percent),
            "description": self.description,
            "is_pass": self.is_pass,
        }


def bands_from_json(raw: Iterable[dict[str, Any]] | None) -> list[Band]:
    return sorted(
        (
            Band(
                b["label"],
                Decimal(str(b["min_percent"])),
                b.get("description"),
                b.get("is_pass"),
            )
            for b in raw or ()
        ),
        key=lambda b: b.min_percent,
        reverse=True,
    )


def band_for(percent: Decimal | None, bands: Sequence[Band]) -> Band | None:
    """The highest band whose lower limit the percentage reaches (limits are inclusive)."""
    if percent is None:
        return None
    return next((b for b in bands if percent >= b.min_percent), None)


@dataclass(frozen=True)
class Rules:
    result_rule: str = "all_subjects"  # all_subjects | overall | none
    overall_pass_percent: Decimal | None = None
    absent_counts_as_zero: bool = True
    show_rank: bool = False
    bands: list[Band] = field(default_factory=list)
    subject_bands: dict[str, list[Band]] = field(default_factory=dict)  # by subject id

    def bands_for(self, subject_id: str) -> list[Band]:
        return self.subject_bands.get(subject_id) or self.bands

    def to_json(self) -> dict[str, Any]:
        return {
            "result_rule": self.result_rule,
            "overall_pass_percent": (
                str(self.overall_pass_percent) if self.overall_pass_percent is not None else None
            ),
            "absent_counts_as_zero": self.absent_counts_as_zero,
            "show_rank": self.show_rank,
            "bands": [b.to_json() for b in self.bands],
            "subject_bands": {
                k: [b.to_json() for b in v] for k, v in sorted(self.subject_bands.items())
            },
        }


def rules_from_json(raw: dict[str, Any]) -> Rules:
    overall = raw.get("overall_pass_percent")
    return Rules(
        result_rule=raw["result_rule"],
        overall_pass_percent=Decimal(overall) if overall is not None else None,
        absent_counts_as_zero=raw["absent_counts_as_zero"],
        show_rank=raw["show_rank"],
        bands=bands_from_json(raw["bands"]),
        subject_bands={k: bands_from_json(v) for k, v in raw["subject_bands"].items()},
    )


@dataclass(frozen=True)
class SubjectInput:
    subject_id: str
    maximum: Decimal
    pass_marks: Decimal | None
    status: str  # scored | absent | exempt | missing
    marks: Decimal | None = None


@dataclass(frozen=True)
class SubjectOutcome:
    subject_id: str
    status: str
    counted: bool
    obtained: Decimal
    percent: Decimal | None
    grade: str | None
    grade_description: str | None
    passed: bool | None


@dataclass(frozen=True)
class Outcome:
    subjects: list[SubjectOutcome]
    obtained: Decimal
    maximum: Decimal
    percent: Decimal | None
    grade: str | None
    result: str | None
    complete: bool  # nothing missing or left out because of an absence


def subject_outcome(s: SubjectInput, rules: Rules) -> SubjectOutcome:
    if s.status == "scored":
        assert s.marks is not None
        if not 0 <= s.marks <= s.maximum:
            raise ValueError("marks outside the paper's range")
        percent = percent_of(s.marks, s.maximum)
        band = band_for(percent, rules.bands_for(s.subject_id))
        passed: bool | None = None
        if s.pass_marks is not None:
            passed = s.marks >= s.pass_marks
        elif band is not None:
            passed = band.is_pass
        return SubjectOutcome(
            s.subject_id,
            "scored",
            True,
            s.marks,
            percent,
            band.label if band else None,
            band.description if band else None,
            passed,
        )
    if s.status == "absent":
        counted = rules.absent_counts_as_zero
        # Counted as zero, an absence fails the subject; left out, nothing can be said about it.
        return SubjectOutcome(
            s.subject_id,
            "absent",
            counted,
            Decimal(0),
            None,
            None,
            None,
            False if counted else None,
        )
    if s.status not in ("exempt", "missing"):
        raise ValueError(f"unknown mark status {s.status}")
    return SubjectOutcome(s.subject_id, s.status, False, Decimal(0), None, None, None, None)


def decide(
    subjects: Sequence[SubjectOutcome], percent: Decimal | None, complete: bool, rules: Rules
) -> str | None:
    if rules.result_rule == "none" or percent is None:
        return None
    if rules.result_rule == "overall":
        if not complete or rules.overall_pass_percent is None:
            return None
        return "pass" if percent >= rules.overall_pass_percent else "fail"
    judged = [s.passed for s in subjects if s.passed is not None]
    if not all(judged):
        return "fail"
    return "pass" if judged and complete else None


def student_outcome(inputs: Sequence[SubjectInput], rules: Rules) -> Outcome:
    outcomes = [subject_outcome(s, rules) for s in inputs]
    counted = [(o, s) for o, s in zip(outcomes, inputs, strict=True) if o.counted]
    obtained = sum((o.obtained for o, _ in counted), Decimal(0))
    maximum = sum((s.maximum for _, s in counted), Decimal(0))
    percent = percent_of(obtained, maximum)
    band = band_for(percent, rules.bands)
    complete = all(o.counted or o.status == "exempt" for o in outcomes)
    return Outcome(
        outcomes,
        obtained,
        maximum,
        percent,
        band.label if band else None,
        decide(outcomes, percent, complete, rules),
        complete,
    )


def ranks(scores: dict[str, Decimal]) -> dict[str, int]:
    """Standard competition ranking: equal scores share a rank and the next rank is skipped."""
    ordered = sorted(scores.values(), reverse=True)
    return {k: ordered.index(v) + 1 for k, v in scores.items()}


def weighted_percent(parts: Iterable[tuple[Decimal, Decimal]]) -> Decimal | None:
    """Weighted average of (percent, weight). Parts without a percentage must be left out by
    the caller, so the remaining weights are scaled up in proportion."""
    rows = list(parts)
    total = sum((w for _, w in rows), Decimal(0))
    if total <= 0:
        return None
    return round2(sum((p * w for p, w in rows), Decimal(0)) / total)
