"""The grading engine on its own: boundaries, rounding, absences, pass rules, ranks."""

from decimal import Decimal as D

import pytest

from app.services.grading import (
    Band,
    Rules,
    SubjectInput,
    band_for,
    percent_of,
    ranks,
    rules_from_json,
    student_outcome,
    weighted_percent,
)

BANDS = [Band("A", D(90), "Top", True), Band("B", D(60), None, True), Band("C", D(0), None, False)]


def sub(
    marks: str | None,
    status: str = "scored",
    maximum: str = "100",
    pass_marks: str | None = "35",
    sid: str = "s1",
) -> SubjectInput:
    return SubjectInput(
        sid,
        D(maximum),
        D(pass_marks) if pass_marks else None,
        status,
        D(marks) if marks else None,
    )


@pytest.mark.parametrize(
    ("percent", "grade"),
    [("100", "A"), ("90.00", "A"), ("89.99", "B"), ("60", "B"), ("59.99", "C"), ("0", "C")],
)
def test_band_limits_are_inclusive(percent: str, grade: str) -> None:
    band = band_for(D(percent), BANDS)
    assert band is not None and band.label == grade


def test_no_scheme_means_no_grade() -> None:
    o = student_outcome([sub("50")], Rules())
    assert (o.grade, o.subjects[0].grade, o.percent) == (None, None, D("50.00"))


def test_percent_rounds_half_up_and_the_grade_follows_the_figure_shown() -> None:
    assert percent_of(D("2"), D("3")) == D("66.67")
    assert percent_of(D("0.125"), D("100")) == D("0.13")
    # 179.99/200 = 89.995, shown as 90.00, so it is an A
    o = student_outcome([sub("179.99", maximum="200")], Rules(bands=BANDS))
    assert (o.subjects[0].percent, o.subjects[0].grade) == (D("90.00"), "A")


def test_absent_is_not_zero_and_not_exempt() -> None:
    rules = Rules(bands=BANDS)
    zero = student_outcome([sub("0"), sub("80", sid="s2")], rules)
    absent = student_outcome([sub(None, "absent"), sub("80", sid="s2")], rules)
    exempt = student_outcome([sub(None, "exempt"), sub("80", sid="s2")], rules)
    assert zero.subjects[0].percent == D("0.00") and absent.subjects[0].percent is None
    assert (zero.percent, absent.percent, exempt.percent) == (D("40.00"), D("40.00"), D("80.00"))
    assert (zero.result, absent.result, exempt.result) == ("fail", "fail", "pass")
    assert exempt.maximum == D(100)


def test_absence_left_out_leaves_the_result_undecided() -> None:
    o = student_outcome(
        [sub(None, "absent"), sub("80", sid="s2")], Rules(bands=BANDS, absent_counts_as_zero=False)
    )
    assert (o.percent, o.result, o.complete) == (D("80.00"), None, False)


def test_missing_marks_never_pass_but_a_failed_subject_still_fails() -> None:
    assert student_outcome([sub(None, "missing"), sub("80")], Rules()).result is None
    assert student_outcome([sub(None, "missing"), sub("10")], Rules()).result == "fail"
    assert student_outcome([sub(None, "missing")], Rules()).percent is None
    assert student_outcome([sub(None, "exempt")], Rules()).percent is None


def test_subject_pass_uses_pass_marks_then_the_band_then_nothing() -> None:
    rules = Rules(bands=BANDS)
    assert student_outcome([sub("35")], rules).subjects[0].passed is True  # though band C fails
    assert student_outcome([sub("34.99")], rules).subjects[0].passed is False
    assert student_outcome([sub("59", pass_marks=None)], rules).subjects[0].passed is False
    none = student_outcome([sub("59", pass_marks=None)], Rules())
    assert (none.subjects[0].passed, none.result) == (None, None)


def test_overall_rule_and_no_rule() -> None:
    inputs = [sub("20"), sub("70", sid="s2")]

    def result(**kw: object) -> str | None:
        return student_outcome(inputs, Rules(**kw)).result  # type: ignore[arg-type]

    assert result(result_rule="overall", overall_pass_percent=D(45)) == "pass"
    assert result(result_rule="overall", overall_pass_percent=D("45.01")) == "fail"
    assert result(result_rule="none") is None
    assert result() == "fail"


def test_subject_specific_bands() -> None:
    rules = Rules(bands=BANDS, subject_bands={"s2": [Band("Pass", D(40)), Band("Retry", D(0))]})
    o = student_outcome([sub("50"), sub("50", sid="s2")], rules)
    assert [s.grade for s in o.subjects] == ["C", "Pass"]
    assert o.grade == "C"  # the overall grade uses the year's scheme


@pytest.mark.parametrize("bad", ["-1", "100.01"])
def test_impossible_marks_are_refused(bad: str) -> None:
    with pytest.raises(ValueError, match="range"):
        student_outcome([sub(bad)], Rules())


def test_ranks_share_places() -> None:
    scores = {"a": D(90), "b": D(80), "c": D(90), "d": D(70)}
    assert ranks(scores) == {"a": 1, "c": 1, "b": 3, "d": 4}


def test_weights_are_scaled_over_what_counts() -> None:
    assert weighted_percent([(D(80), D(20)), (D(50), D(80))]) == D("56.00")
    assert weighted_percent([(D(80), D(20))]) == D("80.00")
    assert weighted_percent([]) is None


def test_rules_survive_storage() -> None:
    rules = Rules("overall", D("33.5"), False, True, BANDS, {"s2": BANDS[:1]})
    assert rules_from_json(rules.to_json()) == rules
