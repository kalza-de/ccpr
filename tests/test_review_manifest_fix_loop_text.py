"""The review manifest must describe the loop after a failed gate."""

from __future__ import annotations

from pathlib import Path

import yaml

MANIFEST = Path(__file__).resolve().parent.parent / "src/ccpr/data/phases/review/manifest.md"


def _body() -> str:
    text = MANIFEST.read_text(encoding="utf-8")
    return text.split("\n---\n", 1)[1]


def _paragraph(start: str) -> str:
    for paragraph in _body().split("\n\n"):
        if paragraph.startswith(start):
            return " ".join(paragraph.split())
    raise AssertionError(f"no paragraph starts with {start!r}")


def _intro() -> str:
    return _paragraph("`code-reviewer` reviews the run's diff")


def _loop() -> str:
    return _paragraph("`address-findings` runs once")


def test_old_claim_that_findings_get_fixed_in_the_step_is_gone() -> None:
    assert "this is where findings actually get fixed" not in " ".join(_body().split())


def test_intro_names_both_fix_paths() -> None:
    intro = _intro()
    assert "`senior-developer`" in intro
    assert "in `address-findings`, or after a failed gate" in intro


def test_loop_says_step_runs_once_before_first_gate_attempt() -> None:
    assert "runs once, before the first gate attempt" in _loop()


def test_loop_says_failed_gate_only_counts_and_step_done_refuses() -> None:
    loop = _loop()
    assert "unresolved Critical finding (`exit[1]`)" in loop
    assert "broken baseline or Must rule (`exit[2]`)" in loop
    assert "only counts the attempt" in loop
    assert "`step done` refuses the step again" in loop


def test_loop_offers_overrule_first_else_fix_outside_any_step_and_report_not_rewritten() -> None:
    loop = _loop()
    assert (
        "The orchestrator then offers a Critical finding that does not break a baseline rule "
        "or a Must rule of the constitution to the human for overruling" in loop
    )
    assert "otherwise it has `senior-developer` fix the finding" in loop
    assert "test-first in follow-up commits outside any step" in loop
    assert "The report is not rewritten, except that an overrule is appended under `### Human decisions`" in loop


def test_loop_says_gate_runs_again_and_third_failure_in_a_row_opens_decision() -> None:
    loop = _loop()
    assert "`ccpr gate` runs again with fresh judges" in loop
    assert "The third failed attempt in a row opens a decision" in loop
    assert "Every failed attempt counts toward the three" not in loop


POINTER = 'as described under "Why not `read_only`" below'
HEADING = "## Why not `read_only`"


def test_intro_points_to_the_why_not_read_only_section() -> None:
    assert POINTER in _intro()


def test_pointer_target_heading_exists_after_the_intro() -> None:
    body = _body()
    assert HEADING in body
    assert body.index(HEADING) > body.index("`code-reviewer` reviews the run's diff")


def test_loop_paragraph_sits_in_the_why_not_read_only_section() -> None:
    body = _body()
    start = body.index(HEADING)
    end = body.find("\n## ", start + 1)
    section = body[start:end]
    assert "`address-findings` runs once" in section


def test_manifest_declares_the_review_report_as_an_output() -> None:
    """`ccpr gate` commits the `### Human decisions` entry in the review report, which rests on it being a declared output."""
    front_matter = MANIFEST.read_text(encoding="utf-8").split("\n---\n", 1)[0].removeprefix("---\n")
    outputs = yaml.safe_load(front_matter)["outputs"]
    assert ".ccpr-docs/reviews/{run}-review.md" in outputs
