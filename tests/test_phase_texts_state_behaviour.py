"""Phase and recipe texts state behaviour, not the internal modules that do it."""

from __future__ import annotations

import re
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "src/ccpr/data"
TEXT_ROOTS = (DATA / "phases", DATA / "recipes")
BANNED = re.compile(
    r"ccpr\.engine\.|ccpr\.commands\.|ccpr\.resolver"
    r"|(engine|commands)/[a-z_]+\.py|resolver\.py"
)


def test_phase_and_recipe_texts_name_no_internal_module() -> None:
    hits = [
        f"{path.relative_to(DATA.parent.parent.parent)}:{number}: {line.strip()}"
        for root in TEXT_ROOTS
        for path in sorted(root.rglob("*.md"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if BANNED.search(line)
    ]
    assert not hits, "internal module named in a text:\n" + "\n".join(hits)


def _flat(relative: str, start: str) -> str:
    """The whitespace-flattened paragraph of a text file that starts with `start`."""
    text = (DATA / relative).read_text(encoding="utf-8")
    for paragraph in text.split("\n\n"):
        if paragraph.lstrip().startswith(start):
            return " ".join(paragraph.split())
    raise AssertionError(f"{relative}: no paragraph starts with {start!r}")


HOLISTIC = "phases/holistic-review/manifest.md"
TRIAGE = "phases/triage/manifest.md"
REVIEW = "phases/review/manifest.md"


def test_holistic_review_says_when_the_iteration_base_is_recorded() -> None:
    paragraph = _flat(HOLISTIC, "A whole-iteration review")
    assert "(the commit recorded when the phase/iteration began:" in paragraph
    assert "when the run starts, and again each time it enters a new phase or iteration)" in paragraph


def test_holistic_review_says_who_accepts_a_fresh_judge_on_the_team() -> None:
    paragraph = _flat(HOLISTIC, "`team` is `[code-reviewer]`")
    assert "(the recipe check and `ccpr gate` both accept" in paragraph
    assert "a `fresh: true` review judge who is on the team)" in paragraph


def test_holistic_review_says_ccpr_gate_keeps_fresh_head_generic() -> None:
    paragraph = _flat(HOLISTIC, "`fresh_head` (exit[0]) only proves")
    assert "`ccpr gate`'s `fresh_head` check is deliberately kept generic" in paragraph
    assert "any artifact criterion can use it" in paragraph


def test_holistic_review_says_ccpr_gate_substitutes_the_path_placeholders() -> None:
    paragraph = _flat(HOLISTIC, "`.ccpr-docs/reviews/{run}-{phase}-{iteration}.md`")
    assert "`ccpr gate` substitutes the three placeholders with the run currently being judged" in paragraph
    assert "right before resolving exit[0]'s `path`" in paragraph


def test_triage_says_recipe_check_and_gate_forbid_self_grading() -> None:
    paragraph = _flat(TRIAGE, "`debugger` is triage's only team member")
    assert "the recipe check (plain `ccpr check`, no path) and `ccpr gate` both still forbid" in paragraph
    assert "not for letting an agent grade itself" in paragraph


def test_triage_says_next_step_computation_cannot_move_a_run_backward() -> None:
    paragraph = _flat(TRIAGE, "Nothing in how ccpr computes the next step")
    assert "Nothing in how ccpr computes the next step can move a run backward or sideways" in paragraph
    assert "phase order comes only from the recipe's own `phases` list" in paragraph


def test_review_says_ccpr_gate_opens_a_decision_after_three_failed_attempts() -> None:
    paragraph = _flat(REVIEW, "An earlier design considered")
    assert "the decision `ccpr gate` opens after three failed attempts in a row" in paragraph
    assert "(`retry`/`pass-with-conditions`/`abort`) to resolve it." in paragraph


def test_review_says_retry_does_nothing_more_than_clear_the_attempts() -> None:
    paragraph = _flat(REVIEW, "An earlier design considered")
    assert "`retry` only clears `gate_attempts` and re-evaluates the *same* criteria" in paragraph
    assert "(`ccpr decide ... retry` does nothing more)" in paragraph


def test_review_says_recipe_check_and_gate_reject_an_unfresh_team_judge() -> None:
    paragraph = _flat(REVIEW, "`code-reviewer` is a member of this phase's `team`")
    assert "so the recipe check (plain `ccpr check`, no path) and `ccpr gate` both reject `exit[1]`" in paragraph
    assert "naming it as judge unless `fresh: true`" in paragraph


def test_setup_ask_says_ccpr_looks_up_the_missing_project_form() -> None:
    paragraph = _flat("phases/setup/ask.md", "**Part 2: `youtrack` only, one free-text block.**")
    assert "ccpr looks up whichever form is missing from the one given." in paragraph
    assert "short name shown in the tracker's UI" in paragraph


def test_project_setup_says_config_write_refuses_an_invalid_merged_config() -> None:
    text = " ".join((DATA / "recipes/project-setup.md").read_text(encoding="utf-8").split())
    assert "(`ccpr config write` refuses to write an invalid merged config), so this criterion isn't" in text
