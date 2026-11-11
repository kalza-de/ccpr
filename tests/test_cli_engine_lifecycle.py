"""End-to-end: drive a complete `bugfix` run only through the CLI, from
`runs start` to a closed run -- both the happy DoD path (the `tests`
command configured as `true`) and the DoD-gate-fails-three-times ->
`decide ... pass-with-conditions` path (`tests` configured as `false`).
"""

import json

from _cli_engine_test_helpers import DEFAULT_CONFIG, make_project, run_ccpr

_FAILING_CONFIG = DEFAULT_CONFIG.replace('tests: "true"', 'tests: "false"')


def _open_decision_id(project_root):
    status = run_ccpr(project_root, "status", "--json")
    [decision_id] = json.loads(status.stdout)["decisions_open"]
    return decision_id


def _advance_through_every_phase(project_root, *, work_item=None):
    start_args = ("runs", "start", "bugfix") + (("--work-item", work_item) if work_item else ())
    run_ccpr(project_root, *start_args)
    run_ccpr(project_root, "step", "done", "investigate")
    run_ccpr(project_root, "outcome", "bug")
    run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass")  # triage -> fix

    run_ccpr(project_root, "step", "done", "implement")
    run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass")  # fix -> review

    run_ccpr(project_root, "step", "done", "code-review")
    run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass")  # review -> retro

    run_ccpr(project_root, "step", "done", "write-retro")
    run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass")  # retro gate -> DoD due


def test_full_run_closes_via_the_cli_when_the_dod_command_passes(tmp_path):
    project_root = make_project(tmp_path)  # commands.tests = "true"
    _advance_through_every_phase(project_root)

    status = run_ccpr(project_root, "status", "--json")
    assert json.loads(status.stdout)["next_action"]["type"] == "dod_due"

    dod = run_ccpr(project_root, "gate", "--json")

    assert dod.returncode == 0
    assert json.loads(dod.stdout)["verdict"] == "passed"

    runs_list = run_ccpr(project_root, "runs", "--json")
    assert json.loads(runs_list.stdout)["open"] == []


def test_full_run_via_dod_fail_three_times_then_pass_with_conditions(tmp_path):
    project_root = make_project(tmp_path, config=_FAILING_CONFIG)
    _advance_through_every_phase(project_root)
    added = run_ccpr(
        project_root,
        "item",
        "add",
        "--title",
        "follow up on the flaky test command",
        "--type",
        "task",
        "--priority",
        "medium",
        "--json",
    )
    item_id = json.loads(added.stdout)["fields"]["id"]

    for _ in range(3):
        failed = run_ccpr(project_root, "gate", "--json")
        assert failed.returncode == 1
        assert json.loads(failed.stdout)["verdict"] == "failed"

    status = run_ccpr(project_root, "status", "--json")
    payload = json.loads(status.stdout)
    assert len(payload["decisions_open"]) == 1

    decided = run_ccpr(
        project_root,
        "decide",
        _open_decision_id(project_root),
        "pass-with-conditions",
        "--item",
        item_id,
        "--json",
    )

    assert decided.returncode == 0
    assert json.loads(decided.stdout)["closed"] is True

    runs_list = run_ccpr(project_root, "runs", "--json")
    assert json.loads(runs_list.stdout)["open"] == []

    # The linked item survives the run's own close and stays open.
    shown = run_ccpr(project_root, "item", "show", item_id, "--json")
    assert json.loads(shown.stdout)["fields"]["state"] == "open"
