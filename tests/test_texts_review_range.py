"""The step texts and handbook sentences about the review range of a run and about writing in a run's worktree,
each pinned. The behaviour behind each is tested where the comment above the pin says.

Every changed paragraph is pinned by `test_nothing_but_the_pinned_phrases_remains_of_a_changed_paragraph`,
which strips each pinned phrase and expects only the words listed as untouched old text to be left.
"""

from pathlib import Path

import json
import re
import shlex

import pytest

from _cli_engine_test_helpers import git, run_ccpr
from _run_worktree_test_helpers import project, start, worktree_of

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA = REPO_ROOT / "src" / "ccpr" / "data" / "phases"
MANIFEST = DATA / "review" / "manifest.md"
REVIEW = DATA / "review" / "review.md"
ADDRESS = DATA / "review" / "address-findings.md"
IMPLEMENT = DATA / "fix" / "implement.md"
COMMANDS = REPO_ROOT / "docs" / "handbook" / "commands.md"


def _flat(path):
    return " ".join(path.read_text(encoding="utf-8").split())


def _from(path, start, end):
    text = _flat(path)
    begin = text.index(start)
    return text[begin : text.index(end, begin)]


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
MANIFEST_CLAIMS = [
    # exit[1] and exit[2] criteria
    'the base of this run\'s review range (see "Determining the diff range" below;',
    "`base_commit` is the output of `git merge-base <base> <head>`: the run base for a run without a worktree, "
    "the fork point of the run branch for a run in a worktree),",
    "re-reviewing that base against the range's *current* head",
    "by a commit message of the review range, address-findings' own commits included",
    # intro and constitution paragraphs
    "`code-reviewer` reviews the run's diff (the review range, effectively the fix phase's own work",
    "over the review range: no baseline rule (`B<n>`) and no **Must** rule of the project's",
    # Determining the diff range
    "Use the review range the engine states instead: `ccpr status --json`'s `review_range` field has `base` and `head`.",
    "The review reads the commits `<base>..<head>` and the diff `<base>...<head>`.",
    "It is read from there every time, so nothing is carried over from an earlier session and nothing is recovered from git history.",
    "For a run without a worktree `review_range` is `run_base..HEAD`:",
    "`base` is `RunState.run_base`, the project's `HEAD` when the run itself started,",
    "set once by `runs.start()` and never touched again by any later phase transition (unlike `iteration_base`),",
    "and `head` is `HEAD`.",
    "For a run in a worktree (`ccpr status --json` shows `worktree`) it is the integration branch "
    "(the branch checked out in the main checkout) up to `run/<run id>`: the commits on the run branch that the "
    "integration branch does not reach.",
    "A commit that another run lands on the integration branch while this run is paused, or that a pull brings "
    "in during the run, is not in it.",
    "If the engine cannot determine it, `ccpr status` still shows everything else, `review_range` is `null` and "
    "`review_range_error` has the reason and the way out; the review does not start until it can.",
    "If `review_range`'s `base` is `null` (a run without a worktree that started in a repository without a commit, so "
    "`run_base` is null), the review range has no base and the review does not start.",
    "If the branch checked out in the main checkout does not contain the run's start commit (`run_base`), "
    "`ccpr status` also has `review_range_warning`; the review shows it to the human and goes on only after the "
    "human confirms this range or has switched the main checkout.",
    "`base_commit` is the output of `git merge-base <base> <head>` for that `base` and `head`: the run base for a "
    "run without a worktree, the fork point of the run branch for a run in a worktree.",
    "The review range reviews the whole bugfix run, not just the fix phase's own diff",
    "and that is exactly right here, not a simplification that loses precision: `triage` (the only phase before "
    "`fix`) writes nothing but a documentation note, `.ccpr-docs/bugfix/{run}-triage.md` (see the manifest of the `triage` phase), "
    "never production code,",
    'so the review range and "the fix phase\'s own base commit..HEAD" cover the identical set of production-code changes.',
    "The *target* is always `head` at review time, read fresh -- not a value captured earlier",
    "since `address-findings` may move it during this same phase.",
]

REVIEW_CLAIMS = [
    "Review the whole run's diff (the review range of `ccpr status --json`)",
    "read its `review_range` field, `base` and `head`",
    "is the right range here).",
    "If `review_range` is `null`, the range cannot be determined: stop, do not brief `code-reviewer`, and tell the "
    "human the `review_range_error` (the reason and the way out); go on with step 2 only when `ccpr status --json` "
    "has a `review_range` again.",
    "Capture the sha of `head` (`git rev-parse <head>`) and produce `git diff <base>...<that sha>`",
    "`git log --format='%h %B' <base>..<that sha>`",
    "If `review_range`'s `base` is `null`, stop, do not brief `code-reviewer`, and tell the human that the run started "
    "in a repository without a commit, so its review range has no base.",
    "If `review_range_warning` is present, show it to the human and go on with step 2 only after the human "
    "confirms this range or has switched the main checkout (then read `ccpr status --json` again).",
    "`base_commit`: the output of `git merge-base <base> <head>` for the `base` and `head` read in step 1 above",
    "`git log` messages of the review range (read fresh from `ccpr status --json`, `address-findings`' own commits included)",
]

WORKTREE_SENTENCE = (
    "For a run in a worktree (`ccpr status --json` has a `worktree` field), write the code and the tests in that "
    "worktree and commit there with `git -C <worktree> ...`. The session stays in the main checkout, and the run's "
    "state files (`.ccpr-state/`) are never written in the worktree."
)

WORKTREE_TESTS_SENTENCE = (
    "Run the tests there in a subshell, `(cd <worktree> && <tests command>)`, so the session stays in the main "
    "checkout; the tests command run in the main checkout tests the code without this run's changes."
)

STATUS_PARAGRAPH = (
    "`--json` has `review_range` with `base` and `head`, and the text has the line `review range: <base>..<head>`, "
    "right after the `worktree:` line when there is one, else after `run base:`. A review reads the commits "
    "`<base>..<head>` and the diff `<base>...<head>`. For a run without a worktree it is `run_base..HEAD`: `base` is "
    "the run base and `head` is `HEAD`. For a run in a worktree it is the commits on `run/<run id>` that the branch "
    "checked out in the main checkout does not reach (`base` is `refs/heads/<that branch>`, `head` is "
    "`refs/heads/run/<run id>`), so commits that another run lands on that branch while this run is paused, or that "
    "a pull brings in during the run, are not in it. For a run whose sprint lives in its worktree it is the commits "
    "on `sprint/<name>` that the branch checked out in the main checkout does not reach (`head` is "
    "`refs/heads/sprint/<name>`), so a base that `ccpr runs land` merged into the sprint branch is not in it either. "
    "When the main checkout is on a detached HEAD or has a "
    "`run/*`, `sprint/*` or `item/*` branch checked out, or when the run branch of a run in a worktree, or the "
    "sprint branch of a sprint in its worktree, does not exist, the range "
    "cannot be determined: `ccpr status` still exits `0` and shows everything else, `--json` has `review_range` as "
    "`null` and `review_range_error` with the reason and the way out, and the text has `review range: cannot be "
    "determined -- <reason and way out>` in place of the range. A run without a worktree is not affected. "
    "The review's `base_commit` is the output of `git merge-base <base> <head>`: the run base for a run without a "
    "worktree, the fork point of the run branch for a run in a worktree. For a run in a worktree, or with its sprint "
    "in one, whose integration "
    "branch does not contain the run's start commit (`run_base`), `--json` also has `review_range_warning` with the "
    "reason and the way out and the text has `review range warning: <text>` right after the `review range:` line; "
    "the range is still shown, and the review shows the warning to the human, who confirms the range or switches "
    "the main checkout first. A run without a worktree, without a run base or with an undeterminable range has none."
)

FRESH_HEAD_BULLET = (
    "`fresh_head` compares the report's `reviewed_head` with the tip of `run/<run id>`, not with the `HEAD` of the "
    "main checkout; a run branch that does not exist fails the criterion, naming the branch."
)


@pytest.mark.parametrize("claim", MANIFEST_CLAIMS)
def test_review_manifest_says(claim):
    # RANGE_RUN_WITHOUT, RANGE_WORKTREE, RANGE_OTHER_RUN, RANGE_PULL, RANGE_UNDETERMINABLE above;
    # test_review_manifest_fix_loop_text.py pins the intro paragraph's other claims
    assert _flat(MANIFEST).count(claim) == 1


@pytest.mark.parametrize("claim", REVIEW_CLAIMS)
def test_review_step_says(claim):
    # RANGE_WORKTREE above; the three commands are run in the two test_review_range_commands_* tests below
    assert _flat(REVIEW).count(claim) == 1


def test_review_texts_no_longer_name_run_base_to_head_as_the_range_of_every_run():
    # the old text read `run_base..HEAD`/`<run_base>` as the range of every run
    assert "<run_base>" not in _flat(REVIEW)
    assert "`run_base` field" not in _flat(REVIEW)
    assert "`run_base..HEAD`, effectively" not in _flat(MANIFEST)
    assert "of run_base..HEAD" not in _flat(MANIFEST)
    assert "the project's *current* HEAD" not in _flat(MANIFEST)
    assert "Read it with `ccpr status --json`'s `run_base` field" not in _flat(MANIFEST)


@pytest.mark.parametrize("path", [IMPLEMENT, ADDRESS])
def test_build_steps_say_a_worktree_run_is_written_and_committed_in_its_worktree(path):
    # test_cli_runs_worktree.py::test_status_names_the_worktree_of_a_run_in_a_worktree (the `worktree` field)
    assert _flat(path).count(WORKTREE_SENTENCE) == 1


@pytest.mark.parametrize("path", [IMPLEMENT, ADDRESS])
def test_build_steps_say_the_tests_of_a_worktree_run_run_in_the_worktree_in_a_subshell(path):
    # the subshell form keeps the session in the main checkout (live check of 13.11.2026 recorded in the work
    # item: `cd <worktree> && ...` moved the session's working directory, `(cd <worktree> && ...)` did not);
    # test_cli_bugfix_worktree_run.py::test_a_bugfix_run_reaches_its_dod_in_the_worktree_and_closes_with_a_merge_commit
    # shows the DoD's tests run in the worktree, where the run's changes are
    assert _flat(path).count(WORKTREE_SENTENCE + " " + WORKTREE_TESTS_SENTENCE) == 1


def test_handbook_status_says_the_range_per_run_kind_and_when_it_fails():
    # RANGE_* above; the undeterminable range: RANGE_UNDETERMINABLE
    assert _from(COMMANDS, "### `ccpr status`", "### `ccpr next`").count(STATUS_PARAGRAPH) == 1


def test_handbook_gate_section_says_fresh_head_follows_the_run_branch():
    # test_engine_gate_worktree.py::test_fresh_head_of_a_worktree_run_passes_when_reviewed_head_is_the_run_branch_tip,
    # ::test_fresh_head_of_a_worktree_run_ignores_code_another_run_put_on_the_integration_branch,
    # ::test_fresh_head_of_a_worktree_run_is_stale_when_the_run_branch_moved_after_the_review,
    # ::test_fresh_head_of_a_worktree_run_fails_naming_the_branch_when_it_is_missing,
    # ::test_fresh_head_of_a_run_without_a_worktree_is_still_compared_with_the_projects_head
    section = _from(COMMANDS, "#### Gate criteria of a run in a worktree", "#### The default `unchanged` check")
    assert section.count(FRESH_HEAD_BULLET) == 1


def test_nothing_but_the_pinned_phrases_remains_of_the_changed_manifest_section():
    text = _from(MANIFEST, "Use the review range the engine states", "## The constitution check")
    for claim in MANIFEST_CLAIMS:
        text = text.replace(claim, " ")

    assert text.replace("--", "").replace(",", "").strip() == ""


def test_only_unchanged_old_text_remains_of_the_changed_review_steps():
    text = _from(REVIEW, "1. Run `ccpr status --json`", "Agent, review the given diff")
    for claim in REVIEW_CLAIMS:
        text = text.replace(claim, " ")

    assert " ".join(text.split()) == (
        "1. Run `ccpr status --json` for this run's `run` id and (see this phase manifest's "
        '"Determining the diff range" section for why this, not `iteration_base`, 2. (or the equivalent '
        "changed-file list for a very large diff). 3. Also produce the commit messages of the range: (the reviewer "
        'has no shell). Say explicitly "no constitution file" if `.claude/rules/constitution.md` does not exist, '
        "otherwise hand over its `## Must` rules inline (the reviewer has no shell and must not guess). The baseline "
        "rules are not handed over: `code-reviewer` has them in its start context. Brief "
        "`code-reviewer` with the diff and those messages."
    )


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
