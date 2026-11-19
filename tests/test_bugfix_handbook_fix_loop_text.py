"""The bugfix handbook must describe the loop after a failed review gate."""

from __future__ import annotations

from pathlib import Path

HANDBOOK = Path(__file__).resolve().parent.parent / "docs/handbook/recipes/bugfix.md"


def _review_section() -> str:
    text = HANDBOOK.read_text(encoding="utf-8")
    start = text.index("\n## Review\n")
    end = text.find("\n## ", start + 1)
    return text[start:end]


def _fix_loop() -> str:
    for paragraph in _review_section().split("\n\n"):
        if paragraph.startswith("If findings remain"):
            return " ".join(paragraph.split())
    raise AssertionError("no paragraph starts with 'If findings remain'")


def test_fix_loop_says_fix_is_outside_any_step_and_report_not_rewritten() -> None:
    loop = _fix_loop()
    assert "test-first, outside any step" in loop
    assert "the report is not rewritten, except that an overrule is appended under `### Human decisions`" in loop


def test_fix_loop_says_a_critical_that_breaks_no_must_rule_may_be_offered_for_overruling() -> None:
    assert (
        "A Critical finding that does not break a baseline rule or a Must rule may be offered to the human for overruling instead"
        in _fix_loop()
    )


def test_fix_loop_says_gate_runs_again() -> None:
    assert "run `ccpr gate` again" in _fix_loop()


def test_fix_loop_says_third_failed_attempt_in_a_row_opens_decision() -> None:
    loop = _fix_loop()
    assert "The third failed attempt in a row opens a decision" in loop
    assert "Every failed attempt counts toward the three" not in loop
