"""End-to-end: resolve and walk the real, shipped `bugfix` recipe
(IC-28) -- not a fixture copy -- through the real `python -m ccpr` entry
point as a subprocess.

Like `test_cli_engine_tutor_recipe.py` (IC-27), the ccpr copy built by
`make_real_project()` (imported from `_bugfix_recipe_test_helpers`, where it
calls `make_project(source_root=SHIPPED_DATA_ROOT)`) copies the shipped data
under `src/ccpr/data/` (`agents/`, `recipes/` and `phases/`), not
`tests/fixtures/engine_cli/`'s fixture set -- so a regression in the actual
shipped `bugfix` files themselves (not just in generic engine behaviour) fails
these tests.

The `tests` command is configured per test (`config()` in
`_bugfix_recipe_test_helpers`) so the `command: tests` exit/DoD criterion can
be exercised both passing and failing without touching any real project source.
"""

import json

import _bugfix_recipe_test_helpers
from _bugfix_recipe_test_helpers import (
    current_phase,
    do_test_env_steps,
    judge,
    make_real_project,
    finish_retro_phase,
    reach_dod_due,
    reach_fix_phase,
    reach_retro_phase,
    write_sections,
)
from _cli_engine_test_helpers import git, run_ccpr, run_step_done
from _run_worktree_test_helpers import branches, commit_file, worktree_of

from ccpr.paths import data_root
from ccpr.resolver import resolve

_TESTS_FAIL = "python3 -c 'import sys; sys.exit(1)'"

# Fails only once a marker file exists in the project root -- lets a
# single test walk the whole recipe with tests genuinely green, then
# flip the *DoD*'s own `command: tests` criterion (dod[1]) to failing
# without also tripping the fix phase's identically-configured exit[0]
# earlier in the same run (a single always-failing command can never
# tell those two apart -- it blocks at `fix` before the DoD is ever
# reached).
_DOD_FAIL_MARKER = "dod-tests-should-fail"
_TESTS_FAIL_ONCE_MARKED = f"sh -c 'test ! -f {_DOD_FAIL_MARKER}'"


def test_bugfix_recipe_walks_bug_outcome_start_to_close_via_the_cli(tmp_path):
    project_root = make_real_project(tmp_path)

    started = run_ccpr(project_root, "runs", "start", "bugfix", "--json")
    assert started.returncode == 0
    run_state = json.loads(started.stdout)
    run_id = run_state["run"]
    assert run_state["recipe"] == "bugfix"
    assert run_state["phase"] == "triage"

    # -- triage: artifact (exit[0]) is machine-checked once the note
    # exists with the right sections; exit[1] (a review by
    # senior-developer, not on this phase's team) needs a judgement. --
    reach_fix_phase(project_root, run_id)

    reach_dod_due(project_root, run_id)

    # -- dod: dod[0] (a review by debugger -- "a regression test
    # exists") and dod[2] (a review by code-reviewer) are judged;
    # dod[1] (command: tests) is machine-checked. --
    closed = run_ccpr(
        project_root,
        "gate",
        "--judge",
        "dod[0]=pass",
        "--judge",
        "dod[2]=pass",
        "--non-interactive",
        "--json",
    )
    assert closed.returncode == 0
    assert json.loads(closed.stdout)["verdict"] == "passed"

    runs_list = run_ccpr(project_root, "runs", "--json")
    assert json.loads(runs_list.stdout)["open"] == []


def test_bugfix_recipe_each_passed_gate_moves_the_run_to_exactly_the_next_phase_of_the_recipe(tmp_path, monkeypatch):
    project_root = make_real_project(tmp_path)
    recipe_phases = [entry.use for entry in resolve(data_root(), project_root=project_root).recipe("bugfix").phases]
    started = run_ccpr(project_root, "runs", "start", "bugfix", "--json")
    run_state = json.loads(started.stdout)
    phases_seen = [run_state["phase"]]

    def recording_current_phase(root):
        phase = current_phase(root)
        phases_seen.append(phase)
        return phase

    monkeypatch.setattr(_bugfix_recipe_test_helpers, "current_phase", recording_current_phase)

    reach_fix_phase(project_root, run_state["run"])
    reach_retro_phase(project_root, run_state["run"])
    finish_retro_phase(project_root, run_state["run"])

    assert phases_seen == recipe_phases


def test_bugfix_recipe_dod_still_passes_after_an_instinct_commit_in_the_retro(tmp_path):
    # The instinct commits land after the review's gate; nothing in the
    # definition of done is tied to HEAD, so they must not invalidate it.
    project_root = make_real_project(tmp_path)
    run_id = json.loads(run_ccpr(project_root, "runs", "start", "bugfix", "--json").stdout)["run"]
    reach_fix_phase(project_root, run_id)
    reach_dod_due(project_root, run_id, instinct_commit=".claude/rules/testing.md")

    closed = run_ccpr(
        project_root, "gate", "--judge", "dod[0]=pass", "--judge", "dod[2]=pass", "--non-interactive", "--json"
    )

    assert closed.returncode == 0, closed.stdout
    assert json.loads(closed.stdout)["verdict"] == "passed"


def test_bugfix_recipe_retro_gate_fails_without_the_report(tmp_path):
    project_root = make_real_project(tmp_path)
    run_id = json.loads(run_ccpr(project_root, "runs", "start", "bugfix", "--json").stdout)["run"]
    reach_fix_phase(project_root, run_id)
    reach_retro_phase(project_root, run_id)
    assert run_step_done(project_root, "reflect").returncode == 0
    report = f".ccpr-docs/retros/{run_id}-retro-0.md"
    git(project_root, "rm", "-q", report)
    git(project_root, "commit", "-q", "-m", "remove the report")

    gate = run_ccpr(project_root, "gate", "--non-interactive", "--json")

    assert gate.returncode == 1
    failing = [c for c in json.loads(gate.stdout)["criteria"] if c["status"] == "fail"]
    assert [c["type"] for c in failing] == ["artifact"]


def _assert_closed_like_an_abandon(project_root, run_id, gate_report):
    """The worktree is removed (it was clean), `run/<run id>` stays and its delete command is named."""
    assert not worktree_of(project_root, run_id).exists()
    assert f"run/{run_id}" in branches(project_root)
    assert gate_report["worktree_close"]["branch_kept"] is True
    assert gate_report["worktree_close"]["delete_branch"].endswith(f" branch -D run/{run_id}")


def test_bugfix_recipe_change_request_outcome_ends_the_run(tmp_path):
    project_root = make_real_project(tmp_path)

    started = run_ccpr(project_root, "runs", "start", "bugfix", "--json")
    run_id = json.loads(started.stdout)["run"]

    write_sections(
        project_root, f".ccpr-docs/bugfix/{run_id}-triage.md", ["Reproduction", "Root Cause", "Classification"]
    )
    run_step_done(project_root, "reproduce")
    assert run_ccpr(project_root, "outcome", "change_request").returncode == 0

    gate = judge(project_root, "exit[1]")
    assert gate.returncode == 0
    gate_report = json.loads(gate.stdout)
    assert gate_report["verdict"] == "passed"

    # A non-`continue` outcome's target ends the run: `gate_passed()`
    # closes it as soon as this phase's own exit criteria pass (see
    # `ccpr.engine.flow.gate_passed()`'s docstring), and this same
    # `ccpr gate` call reports it -- the run is closed, so there is
    # nothing left to check status of.
    assert gate_report["closed"] is True
    assert gate_report["result"] == "change-request"
    assert gate_report["handoff"] is None
    _assert_closed_like_an_abandon(project_root, run_id, gate_report)

    runs_list = run_ccpr(project_root, "runs", "--json")
    assert json.loads(runs_list.stdout)["open"] == []

    status = run_ccpr(project_root, "status", "--json")
    assert status.returncode == 3


def test_bugfix_recipe_not_reproducible_outcome_ends_the_run(tmp_path):
    project_root = make_real_project(tmp_path)

    started = run_ccpr(project_root, "runs", "start", "bugfix", "--json")
    run_id = json.loads(started.stdout)["run"]

    write_sections(
        project_root, f".ccpr-docs/bugfix/{run_id}-triage.md", ["Reproduction", "Root Cause", "Classification"]
    )
    run_step_done(project_root, "reproduce")
    assert run_ccpr(project_root, "outcome", "not_reproducible").returncode == 0

    gate = judge(project_root, "exit[1]")
    assert gate.returncode == 0
    gate_report = json.loads(gate.stdout)
    assert gate_report["verdict"] == "passed"
    assert gate_report["closed"] is True
    assert gate_report["result"] == "rejected"
    assert gate_report["handoff"] is None
    _assert_closed_like_an_abandon(project_root, run_id, gate_report)

    runs_list = run_ccpr(project_root, "runs", "--json")
    assert json.loads(runs_list.stdout)["open"] == []

    next_result = run_ccpr(project_root, "next", "--json")
    assert next_result.returncode == 3


def test_bugfix_recipe_fix_phase_command_criterion_failing_blocks_progress(tmp_path):
    """A permanently failing `tests` command blocks the *fix* phase's
    own `exit[0]` (the same `command: tests` criterion `dod[1]` also
    uses) long before the DoD is ever reached -- see the next test for
    the DoD's own `command: tests` criterion specifically.
    """
    project_root = make_real_project(tmp_path, tests_command=_TESTS_FAIL)
    started = run_ccpr(project_root, "runs", "start", "bugfix", "--json")
    run_id = json.loads(started.stdout)["run"]

    reach_fix_phase(project_root, run_id)
    do_test_env_steps(project_root, run_id)
    assert run_step_done(project_root, "implement").returncode == 0

    gate = run_ccpr(project_root, "gate", "--judge", "exit[1]=pass", "--non-interactive", "--json")
    assert gate.returncode == 1
    report = json.loads(gate.stdout)
    assert report["verdict"] == "failed"
    failing = [c for c in report["criteria"] if c["id"] == "exit[0]"][0]
    assert failing["status"] == "fail"
    assert current_phase(project_root) == "fix"


def test_bugfix_recipe_dod_command_criterion_failing_blocks_the_dod(tmp_path):
    # The configured `tests` command stays green through every phase
    # (fix's own exit[0] uses the identical criterion, so a command
    # that failed from the start would never let this run reach the
    # DoD at all -- see the previous test); only once the DoD gate is
    # actually due does a marker file flip it to failing, isolating
    # `dod[1]` specifically.
    project_root = make_real_project(tmp_path, tests_command=_TESTS_FAIL_ONCE_MARKED)
    started = run_ccpr(project_root, "runs", "start", "bugfix", "--json")
    run_id = json.loads(started.stdout)["run"]

    reach_fix_phase(project_root, run_id)
    reach_dod_due(project_root, run_id)

    # The DoD's command criteria run in the run's worktree, so the marker goes there (committed, so the
    # worktree stays clean).
    commit_file(worktree_of(project_root, run_id), _DOD_FAIL_MARKER, "", "make the tests fail")

    gate = run_ccpr(
        project_root, "gate", "--judge", "dod[0]=pass", "--judge", "dod[2]=pass", "--non-interactive", "--json"
    )
    assert gate.returncode == 1
    report = json.loads(gate.stdout)
    assert report["verdict"] == "failed"
    failing = [c for c in report["criteria"] if c["id"] == "dod[1]"][0]
    assert failing["status"] == "fail"

    # The run stays open -- a failed DoD gate never closes it.
    runs_list = run_ccpr(project_root, "runs", "--json")
    assert len(json.loads(runs_list.stdout)["open"]) == 1


def test_bugfix_recipe_accepts_but_does_not_require_a_work_item(tmp_path):
    project_root = make_real_project(tmp_path)
    added = run_ccpr(
        project_root, "item", "add", "--title", "Crash on save", "--type", "bug", "--priority", "high", "--json"
    )
    assert added.returncode == 0
    item_id = json.loads(added.stdout)["fields"]["id"]

    with_item = run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", item_id, "--json")
    assert with_item.returncode == 0
    assert json.loads(with_item.stdout)["work_item"] == item_id

    # start() mirrors the referenced item to "in-progress" (IC-17).
    shown = run_ccpr(project_root, "item", "show", item_id, "--json")
    assert json.loads(shown.stdout)["fields"]["state"] == "in-progress"

    without_item = run_ccpr(project_root, "runs", "start", "bugfix", "--json")
    assert without_item.returncode == 0
    assert json.loads(without_item.stdout)["work_item"] is None


def test_bugfix_recipe_rejects_a_work_item_of_the_wrong_type(tmp_path):
    project_root = make_real_project(tmp_path)
    added = run_ccpr(
        project_root, "item", "add", "--title", "New dashboard", "--type", "task", "--priority", "low", "--json"
    )
    item_id = json.loads(added.stdout)["fields"]["id"]

    result = run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", item_id)

    assert result.returncode == 1
    assert "type" in (result.stdout + result.stderr).lower()
    assert json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"] == []


def test_bugfix_recipe_rejects_a_milestone(tmp_path):
    # bugfix.md declares no `milestone:` policy at all -- resolves to
    # the schema default MilestonePolicy(mode="none"), exercised here
    # against the real, shipped recipe.
    project_root = make_real_project(tmp_path)

    result = run_ccpr(project_root, "runs", "start", "bugfix", "--milestone", "sprint-1")

    assert result.returncode == 1
    assert "milestone" in (result.stdout + result.stderr).lower()
    assert json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"] == []


def test_bugfix_recipe_mirrors_the_work_item_to_open_on_an_end_outcome(tmp_path):
    project_root = make_real_project(tmp_path)
    added = run_ccpr(
        project_root, "item", "add", "--title", "Crash on save", "--type", "bug", "--priority", "high", "--json"
    )
    item_id = json.loads(added.stdout)["fields"]["id"]

    started = run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", item_id, "--json")
    run_id = json.loads(started.stdout)["run"]

    write_sections(
        project_root, f".ccpr-docs/bugfix/{run_id}-triage.md", ["Reproduction", "Root Cause", "Classification"]
    )
    assert run_step_done(project_root, "reproduce").returncode == 0
    assert run_ccpr(project_root, "outcome", "not_reproducible").returncode == 0
    gate = judge(project_root, "exit[1]")
    assert json.loads(gate.stdout)["verdict"] == "passed"

    # not_reproducible ends the run via "end:rejected" -- an end:<reason>
    # outcome mirrors a work item back to "open" the same way an abort
    # does (PO decision), not just DoD-pass/abort as originally scoped.
    shown = run_ccpr(project_root, "item", "show", item_id, "--json")
    assert json.loads(shown.stdout)["fields"]["state"] == "open"
