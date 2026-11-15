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


def test_bugfix_intro_names_five_phases_with_retro_reflecting_and_landing_before_the_definition_of_done():
    paragraph = _slice(BUGFIX, "-- something found ad hoc")

    assert "Five phases:" in paragraph
    assert (
        "`retro` reflects on the run (the shipped library phase -- see the manifest of the `retro` phase)" in paragraph
    )
    assert (
        "`landing` brings the integration branch into the run's branch before the definition of done "
        "(also a shipped library phase -- see the manifest of the `landing` phase)." in paragraph
    )
    assert "Four phases" not in paragraph
    assert "closes the run out" not in paragraph


def test_bugfix_rule_says_the_reviewed_fix_is_merged_into_the_integration_branch_from_the_run_worktree():
    bullet = _slice(BUGFIX, "- **The recipe ends with")

    assert "the reviewed fix, merged into the integration branch." in bullet
    assert "The run builds in its own git worktree on the branch `run/<run id>` (`worktree: true`)." in bullet
    assert (
        "The definition of done passing merges that branch into the integration branch with a merge commit, "
        "removes the worktree and deletes the branch." in bullet
    )
    assert "Deployment happens the project's usual way, outside this recipe" in bullet
    assert "there is no deploy phase here" in bullet
    assert "committed on the checked-out branch" not in _flat(BUGFIX)
    assert "creates a branch or merges one" not in _flat(BUGFIX)
    assert "merged, reviewed fix" not in _flat(BUGFIX)


def test_bugfix_worktree_section_says_where_the_code_and_the_tests_live_and_what_the_commands_must_leave():
    paragraph = _slice(BUGFIX, "The code and the tests of `fix` and `review` live")

    assert (
        "The code and the tests of `fix` and `review` live in the run's worktree, "
        "`<project>.worktrees/<run id>`; the `tests` command of the `fix` exit and of the definition of done "
        "runs there." in paragraph
    )
    assert (
        "`tests`, `lint` and `commands.setup` must therefore leave only git-ignored output in the worktree: "
        "any other new file makes the definition of done's implicit `landed` criterion fail." in paragraph
    )
    assert (
        "A project without `commands.setup` gets a warning at `ccpr runs start`, because the worktree has no "
        "environment of its own." in paragraph
    )


def test_bugfix_worktree_section_says_a_run_ending_at_triage_closes_like_abandon():
    paragraph = _slice(BUGFIX, "A run that ends at `triage`")

    assert (
        "A run that ends at `triage` (`change_request`, `not_reproducible`) is closed like `ccpr runs abandon`: "
        "the worktree is removed unless it holds uncommitted work, and the branch `run/<run id>` stays, with its "
        "delete command named in the output." in paragraph
    )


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
