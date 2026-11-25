"""The step texts and handbook sentences about the review range of a run and about writing in a run's worktree,
each pinned. The behaviour behind each is tested where the comment above the pin says.

Every changed paragraph is pinned by `test_nothing_but_the_pinned_phrases_remains_of_a_changed_paragraph`,
which strips each pinned phrase and expects only the words listed as untouched old text to be left.
"""

from pathlib import Path

import json
import re
import shlex


from _cli_engine_test_helpers import git, run_ccpr
from _run_worktree_test_helpers import project, start, worktree_of

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA = REPO_ROOT / "src" / "ccpr" / "data" / "phases"
REVIEW = DATA / "review" / "review.md"


def _flat(path):
    return " ".join(path.read_text(encoding="utf-8").split())


# Test names of the behaviour behind the claims:
# RANGE_RUN_WITHOUT: test_cli_status_review_range.py::test_a_run_without_a_worktree_keeps_run_base_to_head
# RANGE_WORKTREE: ::test_a_run_in_a_worktree_reviews_its_own_branch_against_the_integration_branch
# RANGE_OTHER_RUN: ::test_another_run_landing_on_the_integration_branch_in_between_is_not_in_the_range
# RANGE_PULL: ::test_a_pull_of_the_integration_branch_during_the_run_is_not_in_the_range
# RANGE_WARNING: test_cli_status_review_range.py::test_status_warns_when_the_integration_branch_does_not_contain_the_runs_start,
#   ::test_the_way_out_named_by_the_warning_makes_it_disappear,
#   ::test_a_worktree_run_on_its_own_integration_branch_has_no_warning_even_after_another_commit_landed,
#   ::test_a_run_without_a_worktree_has_no_warning_when_the_checkout_is_off_its_start,
#   ::test_an_undeterminable_range_has_no_warning (engine cases: test_engine_review_range.py::test_a_run_without_a_run_base_has_no_warning)
# RANGE_UNDETERMINABLE: test_cli_status_review_range.py::
#   test_status_of_a_worktree_run_shows_everything_else_when_the_main_checkout_is_not_on_the_integration_branch
#   (detached HEAD, run and item branch), ::test_status_of_a_worktree_run_shows_everything_else_when_the_run_branch_is_gone,
#   ::test_the_way_out_named_for_the_main_checkout_makes_the_range_determinable_again,
#   ::test_the_way_out_named_for_a_missing_run_branch_restores_the_range,
#   ::test_a_determinable_range_has_no_error_field_and_a_run_without_a_worktree_is_unaffected_by_the_checkout


def _command_of(template_start):
    """The backticked command of review.md that starts with `template_start`."""
    commands = re.findall(r"`([^`]+)`", _flat(REVIEW))
    (command,) = [c for c in commands if c.startswith(template_start) and "<" in c]
    return command


def _run_review_command(root, template_start, review_range, head_sha):
    command = _command_of(template_start)
    filled = (
        command.replace("<base>", review_range["base"])
        .replace("<that sha>", head_sha)
        .replace("<head>", review_range["head"])
    )
    assert "<" not in filled.replace("%h %B", "")
    return git(root, *shlex.split(filled)[1:]).strip()


def _commit(tree, name):
    (tree / name).write_text(f"{name}\n", encoding="utf-8")
    git(tree, "add", name)
    git(tree, "commit", "-q", "-m", f"add {name}")


def _review_range(root, run_id):
    result = run_ccpr(root, "status", "--run", run_id, "--json")
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["review_range"]


def test_review_range_commands_of_a_worktree_run_use_the_fork_point_and_only_the_run_branchs_commits(tmp_path):
    root = project(tmp_path)
    started = start(root)
    run_id = started["run"]
    fork_point = git(root, "rev-parse", f"run/{run_id}").strip()
    assert fork_point == started["run_base"]
    _commit(worktree_of(root, run_id), "own.txt")
    _commit(root, "integration-moved-on.txt")
    review_range = _review_range(root, run_id)
    head_sha = git(root, "rev-parse", review_range["head"]).strip()

    merge_base = _run_review_command(root, "git merge-base", review_range, head_sha)
    diff = _run_review_command(root, "git diff", review_range, head_sha)
    log = _run_review_command(root, "git log", review_range, head_sha)

    assert merge_base == fork_point
    assert "own.txt" in diff and "integration-moved-on.txt" not in diff
    assert log.splitlines()[0].endswith("add own.txt") and "integration-moved-on" not in log
    assert len(log.splitlines()) == 1


def test_review_range_commands_of_a_run_without_a_worktree_use_run_base(tmp_path):
    root = project(tmp_path)
    started = start(root, "plain")
    _commit(root, "own.txt")
    review_range = _review_range(root, started["run"])
    head_sha = git(root, "rev-parse", review_range["head"]).strip()

    merge_base = _run_review_command(root, "git merge-base", review_range, head_sha)
    diff = _run_review_command(root, "git diff", review_range, head_sha)

    assert merge_base == started["run_base"]
    assert "own.txt" in diff
