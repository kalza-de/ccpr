"""The `bugfix` recipe text says what the engine does."""

import re

from ccpr.paths import data_root
from ccpr.resolver import resolve

BUGFIX = data_root() / "recipes" / "bugfix.md"

_PARAGRAPH_END = re.compile(r"\n\n|\n- \*\*")


def _slice(path, start, end=None):
    """The whitespace-normalised text from `start` to `end`, or to the end of
    its paragraph or list bullet when no `end` is given.
    """
    text = open(path, encoding="utf-8").read()
    assert text.count(start) == 1, f"{path}: marker {start!r} must occur exactly once"
    begin = text.index(start)
    if end is not None:
        stop = text.index(end, begin)
    else:
        match = _PARAGRAPH_END.search(text, begin + len(start))
        stop = match.start() if match else len(text)
    return " ".join(text[begin:stop].split())


def _flat(path):
    return " ".join(open(path, encoding="utf-8").read().split())


# -- bugfix recipe -------------------------------------------------------------


def test_bugfix_rule_says_the_reviewed_fix_is_committed_on_the_checked_out_branch():
    bullet = _slice(BUGFIX, "- **The recipe ends with")

    assert "the reviewed fix, committed on the checked-out branch" in bullet
    assert "No phase of this recipe creates a branch or merges one" in bullet
    assert "Deployment happens the project's usual way, outside this recipe" in bullet
    assert "there is no deploy phase here" in bullet
    assert "merged, reviewed fix" not in _flat(BUGFIX)


def test_no_phase_of_the_bugfix_recipe_repeats_per_sprint_which_is_what_creates_and_merges_branches(tmp_path):
    resolved = resolve(data_root(), project_root=tmp_path).recipe("bugfix")

    assert [entry.use for entry in resolved.phases] == ["triage", "fix", "review", "retro", "landing"]
    assert [entry.repeat for entry in resolved.phases] == [None, None, None, None, None]


def test_bugfix_names_the_command_that_enforces_the_work_item_type_not_a_module():
    paragraph = _slice(BUGFIX, "`types: [bug]` is enforced", end="Starting")

    assert (
        "`types: [bug]` is enforced by `ccpr runs start`: it refuses, and writes no run file, "
        "when the referenced item does not exist, is not a `bug`, or is already `done`/`wont-do`." in paragraph
    )
    assert "ccpr.engine" not in _flat(BUGFIX)


def test_bugfix_says_a_passed_gate_moves_the_run_only_to_the_next_phase_of_the_recipe():
    paragraph = _slice(BUGFIX, "`triage`'s three outcomes are the only branch point")

    assert (
        "-- there is no path back to `triage` from later in the run: a passed gate moves the run only to "
        "the next phase in the recipe's own `phases` list." in paragraph
    )
    assert "phase order in" not in _flat(BUGFIX)
