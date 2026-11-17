"""CONTRIBUTING.md says which history stays out of code and which may be in tests."""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _comments_section():
    text = " ".join((REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8").split())
    start = text.index("## Comments and docstrings")
    end = text.find(" ## ", start + 1)
    return text[start:] if end == -1 else text[start:end]


def test_production_code_keeps_ticket_ids_fix_passes_review_rounds_and_dates_out():
    assert (
        "Keep history out of production code: no ticket ids, fix passes, review rounds or dates" in _comments_section()
    )


def test_tests_may_carry_ticket_ids_but_not_fix_passes_review_rounds_or_dates():
    assert (
        "Tests may carry ticket ids; fix passes, review rounds and dates stay out of tests as they do out of production code."
        in _comments_section()
    )


def test_ticket_id_part_is_enforced_for_src_ccpr_only():
    assert (
        "`tests/test_no_ticket_ids_in_code.py` enforces the ticket-id part for `src/ccpr` only." in _comments_section()
    )
