"""Tests for `ccpr decide` -- resolving an open Decision (a repeat decision,
or one opened after three consecutive gate failures) through
`ccpr.engine.gate.decide()`, which dispatches on the decision's kind.
"""

import json

from _cli_engine_test_helpers import git, make_project, run_ccpr
from ccpr.engine import runs


def _open_decision_id(project_root):
    status = run_ccpr(project_root, "status", "--json")
    [decision_id] = json.loads(status.stdout)["decisions_open"]
    return decision_id


def _fail_triage_gate_three_times(project_root, *start_args):
    run_ccpr(project_root, "runs", "start", "bugfix", *start_args)
    run_ccpr(project_root, "step", "done", "investigate")
    run_ccpr(project_root, "outcome", "bug")
    for _ in range(3):
        run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=fail:not ready")


def test_gate_fails_three_times_opens_a_decision(tmp_path):
    project_root = make_project(tmp_path)
    _fail_triage_gate_three_times(project_root)

    status = run_ccpr(project_root, "status", "--json")
    payload = json.loads(status.stdout)
    [decision_id] = payload["decisions_open"]
    # Like any open decision, it is what `next` reports until it is resolved.
    assert payload["next_action"]["type"] == "decision_pending"
    assert payload["next_action"]["decision"]["id"] == decision_id


def test_gate_while_a_gate_decision_is_open_is_rejected(tmp_path):
    project_root = make_project(tmp_path)
    _fail_triage_gate_three_times(project_root)

    result = run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass")

    assert result.returncode == 1


def test_decide_pass_with_conditions_requires_an_item(tmp_path):
    project_root = make_project(tmp_path)
    _fail_triage_gate_three_times(project_root)

    result = run_ccpr(project_root, "decide", _open_decision_id(project_root), "pass-with-conditions")

    assert result.returncode == 2


import pytest


@pytest.mark.parametrize("flag, value", [("--defer", "follow-up work"), ("--milestone", "sprint-1")])
def test_decide_pass_with_conditions_rejects_the_removed_creation_flags(tmp_path, flag, value):
    project_root = make_project(tmp_path)
    _fail_triage_gate_three_times(project_root)
    decision_id = _open_decision_id(project_root)

    result = run_ccpr(project_root, "decide", decision_id, "pass-with-conditions", "--item", "IC-1", flag, value)

    assert result.returncode == 2
    assert _open_decision_id(project_root) == decision_id
    assert json.loads(run_ccpr(project_root, "status", "--json").stdout)["deferred_items"] == []


def test_decide_rejects_item_on_an_option_other_than_pass_with_conditions(tmp_path):
    project_root = make_project(tmp_path)
    _fail_triage_gate_three_times(project_root)

    result = run_ccpr(project_root, "decide", _open_decision_id(project_root), "retry", "--item", "IC-1")

    assert result.returncode == 2
    assert "--item" in result.stderr


def test_decide_pass_with_conditions_advances_and_records_the_linked_item(tmp_path):
    project_root = make_project(tmp_path)
    _fail_triage_gate_three_times(project_root)
    added = run_ccpr(
        project_root,
        "item",
        "add",
        "--title",
        "add a regression test",
        "--type",
        "task",
        "--priority",
        "medium",
        "--json",
    )
    item_id = json.loads(added.stdout)["fields"]["id"]

    result = run_ccpr(
        project_root,
        "decide",
        _open_decision_id(project_root),
        "pass-with-conditions",
        "--item",
        item_id,
        "--json",
    )

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["closed"] is False
    assert payload["phase"] == "fix"

    status = run_ccpr(project_root, "status", "--json")
    status_payload = json.loads(status.stdout)
    assert status_payload["phase"] == "fix"
    assert status_payload["deferred_items"] == [item_id]


def test_decide_retry_clears_the_decision_and_resets_attempts(tmp_path):
    project_root = make_project(tmp_path)
    _fail_triage_gate_three_times(project_root)

    result = run_ccpr(project_root, "decide", _open_decision_id(project_root), "retry", "--json")

    assert result.returncode == 0
    status = run_ccpr(project_root, "status", "--json")
    payload = json.loads(status.stdout)
    assert payload["decisions_open"] == []
    assert payload["phase"] == "triage"

    # Now judgeable again since the decision was cleared.
    passed = run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass")
    assert passed.returncode == 0


def test_decide_abort_closes_the_run(tmp_path):
    project_root = make_project(tmp_path)
    _fail_triage_gate_three_times(project_root)

    result = run_ccpr(project_root, "decide", _open_decision_id(project_root), "abort", "--json")

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["closed"] is True

    runs_list = run_ccpr(project_root, "runs", "--json")
    assert json.loads(runs_list.stdout)["open"] == []


def test_decide_unknown_decision_id_is_an_engine_error(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")

    result = run_ccpr(project_root, "decide", "no-such-decision", "whatever")

    assert result.returncode == 1
    # gate.decide() looks up the decision via `next((...), None)`
    # and raises the intended GateError for a `None` result -- without
    # that default, a bare StopIteration would also exit 1 here, so the
    # returncode alone can't tell "clean engine error" apart from
    # "crashed with a traceback".
    assert "Traceback" not in result.stderr


def test_decide_gate_decision_with_an_unknown_run_id_is_a_clean_engine_error(tmp_path):
    # gate.decide() starts with runs.load_run(), which raises
    # RunNotFoundError for a bad id -- the gate-decision routing branch
    # must catch it too (a sibling bug to the repeat-decision branch,
    # which already did), never leak an uncaught traceback.
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")

    result = run_ccpr(project_root, "decide", "some-decision", "retry", "--run", "does-not-exist")

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert "does-not-exist" in result.stderr


def test_status_in_the_bound_session_after_abort_says_no_open_run(tmp_path):
    import os

    project_root = make_project(tmp_path)
    env = dict(os.environ, CCPR_SESSION_ID="abort-session")
    run_ccpr(project_root, "runs", "start", "bugfix", env=env)
    run_ccpr(project_root, "step", "done", "investigate", env=env)
    run_ccpr(project_root, "outcome", "bug", env=env)
    for _ in range(3):
        run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=fail:not ready", env=env)
    run_ccpr(project_root, "decide", _open_decision_id(project_root), "abort", env=env)

    status = run_ccpr(project_root, "status", env=env)

    assert status.returncode == 3
    assert "no open run" in status.stderr + status.stdout


def _fail_the_gate_on_a_sprint_branch(project_root, *start_args):
    """The three-strikes decision of a run that is on its sprint branch (what `sprint start` leaves)."""
    _fail_triage_gate_three_times(project_root, *start_args)
    [run_id] = [r["run"] for r in json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"]]
    base = git(project_root, "branch", "--show-current").strip()
    git(project_root, "checkout", "-q", "-b", "sprint/Sprint-1")
    runs.update(project_root, run_id, "sprint", "sprint: Sprint 1", sprint="Sprint 1", sprint_base=base)
    return run_id, base


def test_decide_abort_on_the_sprint_branch_says_it_closed_the_run_on_the_base_too_and_kept_the_branch(tmp_path):
    project_root = make_project(tmp_path)
    run_id, base = _fail_the_gate_on_a_sprint_branch(project_root)

    result = run_ccpr(project_root, "decide", _open_decision_id(project_root), "abort")

    assert result.returncode == 0, result.stderr
    assert f"run {run_id} closed\n" in result.stdout
    assert (
        f"the run is closed on sprint/Sprint-1 and on '{base}', which is checked out now; "
        "sprint/Sprint-1 is kept, deleting it is up to you"
    ) in result.stdout
    assert git(project_root, "branch", "--show-current").strip() == base


def test_decide_abort_json_on_the_sprint_branch_names_the_second_close(tmp_path):
    project_root = make_project(tmp_path)
    _run_id, base = _fail_the_gate_on_a_sprint_branch(project_root)

    result = run_ccpr(project_root, "decide", _open_decision_id(project_root), "abort", "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["closed"] is True
    assert payload["sprint_close"] == {
        "branch": "sprint/Sprint-1",
        "base": base,
        "branch_kept": True,
        "base_skipped": None,
    }


def test_decide_abort_on_the_sprint_branch_says_why_the_base_copy_was_left_alone(tmp_path):
    project_root = make_project(tmp_path)
    run_id, base = _fail_the_gate_on_a_sprint_branch(project_root)
    decision_id = _open_decision_id(project_root)
    git(project_root, "checkout", "-q", base)
    runs.update(project_root, run_id, "closed-by-hand", status="closed")
    git(project_root, "checkout", "-q", "sprint/Sprint-1")

    result = run_ccpr(project_root, "decide", decision_id, "abort")

    assert result.returncode == 0, result.stderr
    assert (
        f"the run is closed on sprint/Sprint-1; '{base}' is checked out now and left alone: "
        "its copy of the run file is already closed; sprint/Sprint-1 is kept, deleting it is up to you"
    ) in result.stdout


def _remove_the_run_file_on_the_base_branch(project_root, run_id, base):
    git(project_root, "checkout", "-q", base)
    git(project_root, "rm", "-q", "--", f".ccpr-state/runs/{run_id}.md")
    git(project_root, "commit", "-q", "-m", "test: no run file on the base branch")
    git(project_root, "checkout", "-q", "sprint/Sprint-1")


def test_decide_abort_on_the_sprint_branch_with_no_base_copy_says_so_and_exits_0(tmp_path):
    project_root = make_project(tmp_path)
    run_id, base = _fail_the_gate_on_a_sprint_branch(project_root)
    decision_id = _open_decision_id(project_root)
    _remove_the_run_file_on_the_base_branch(project_root, run_id, base)

    result = run_ccpr(project_root, "decide", decision_id, "abort")

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert f"run {run_id} closed\n" in result.stdout
    assert (
        f"the run is closed on sprint/Sprint-1; '{base}' is checked out now and left alone: "
        "it has no run file for this run; sprint/Sprint-1 is kept, deleting it is up to you"
    ) in result.stdout


def test_decide_abort_json_on_the_sprint_branch_with_no_base_copy_names_the_skip(tmp_path):
    project_root = make_project(tmp_path)
    run_id, base = _fail_the_gate_on_a_sprint_branch(project_root)
    decision_id = _open_decision_id(project_root)
    _remove_the_run_file_on_the_base_branch(project_root, run_id, base)

    result = run_ccpr(project_root, "decide", decision_id, "abort", "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["closed"] is True
    assert payload["phase"] is None
    assert payload["sprint_close"]["base_skipped"] == "it has no run file for this run"


def test_decide_abort_without_a_sprint_says_nothing_about_a_second_close(tmp_path):
    project_root = make_project(tmp_path)
    _fail_triage_gate_three_times(project_root)

    text = run_ccpr(project_root, "decide", _open_decision_id(project_root), "abort")

    assert text.returncode == 0, text.stderr
    assert text.stdout.splitlines()[1:] == []
    assert text.stdout.startswith("run ") and text.stdout.endswith(" closed\n")


def test_decide_abort_json_without_a_sprint_has_a_null_sprint_close(tmp_path):
    project_root = make_project(tmp_path)
    _fail_triage_gate_three_times(project_root)

    result = run_ccpr(project_root, "decide", _open_decision_id(project_root), "abort", "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert "sprint_close" in payload and payload["sprint_close"] is None


def test_decide_retry_json_has_a_null_sprint_close(tmp_path):
    project_root = make_project(tmp_path)
    _fail_triage_gate_three_times(project_root)

    result = run_ccpr(project_root, "decide", _open_decision_id(project_root), "retry", "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert "sprint_close" in payload and payload["sprint_close"] is None


def test_decide_abort_on_a_dirty_sprint_branch_is_refused_with_exit_1_and_writes_nothing(tmp_path):
    project_root = make_project(tmp_path)
    _run_id, base = _fail_the_gate_on_a_sprint_branch(project_root)
    decision_id = _open_decision_id(project_root)
    with (project_root / "ccpr.config.yml").open("a") as config:
        config.write("# edited\n")
    sprint_tip, base_tip = git(project_root, "rev-parse", "HEAD"), git(project_root, "rev-parse", base)

    result = run_ccpr(project_root, "decide", decision_id, "abort")

    assert result.returncode == 1
    assert (
        f"the checkout has uncommitted changes -- commit or stash them first; closing the run checks out '{base}'"
    ) in result.stderr
    assert result.stdout == ""
    assert git(project_root, "rev-parse", "HEAD") == sprint_tip
    assert git(project_root, "rev-parse", base) == base_tip
    assert git(project_root, "branch", "--show-current").strip() == "sprint/Sprint-1"


def test_decide_abort_with_an_unloadable_base_copy_exits_1_and_names_the_three_steps(tmp_path):
    project_root = make_project(tmp_path)
    added = run_ccpr(project_root, "item", "add", "--title", "t", "--type", "task", "--priority", "medium", "--json")
    item = json.loads(added.stdout)["fields"]["id"]
    git(project_root, "add", "-A")
    git(project_root, "commit", "-q", "-m", "work item")
    run_id, base = _fail_the_gate_on_a_sprint_branch(project_root, "--work-item", item)
    decision_id = _open_decision_id(project_root)
    git(project_root, "checkout", "-q", base)
    run_file = project_root / ".ccpr-state" / "runs" / f"{run_id}.md"
    run_file.write_text(run_file.read_text().replace("gate_attempts:", "legacy_field: 1\ngate_attempts:"))
    git(project_root, "commit", "-q", "-am", "break the run file")
    git(project_root, "checkout", "-q", "sprint/Sprint-1")

    result = run_ccpr(project_root, "decide", decision_id, "abort")

    assert result.returncode == 1
    assert (
        f"The run file on '{base}' does not load. Finish by hand: `git checkout {base}` (if not already there), "
        f"`ccpr runs abandon {run_id} --reason <why>` on '{base}' (removes the broken copy), "
        f"then `ccpr item set {item} --state open` (only if the item is still in-progress). Nothing was undone."
    ) in result.stderr
    assert result.stderr.rstrip("\n").endswith("Nothing was undone.")
    assert "Traceback" not in result.stderr
