"""End-to-end: drive a complete `bugfix` run only through the CLI, from
`runs start` to a closed run -- both the happy DoD path (the `tests`
command configured as `true`) and the DoD-gate-fails-three-times ->
`decide ... pass-with-conditions` path (`tests` configured as `false`).
"""

import json

from _cli_engine_test_helpers import DEFAULT_CONFIG, make_project, run_ccpr

_FAILING_CONFIG = DEFAULT_CONFIG.replace('tests: "true"', 'tests: "false"')


def _advance_through_every_phase(project_root):
    run_ccpr(project_root, "runs", "start", "bugfix")
    run_ccpr(project_root, "step", "done", "investigate")
    run_ccpr(project_root, "outcome", "bug")
    run_ccpr(project_root, "gate", "--judge", "exit[0]=pass")  # triage -> fix

    run_ccpr(project_root, "step", "done", "implement")
    run_ccpr(project_root, "gate", "--judge", "exit[0]=pass")  # fix -> review

    run_ccpr(project_root, "step", "done", "code-review")
    run_ccpr(project_root, "gate", "--judge", "exit[0]=pass")  # review -> postmortem

    run_ccpr(project_root, "step", "done", "write-postmortem")
    run_ccpr(project_root, "gate", "--judge", "exit[0]=pass")  # postmortem gate -> DoD due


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

    for _ in range(3):
        failed = run_ccpr(project_root, "gate", "--json")
        assert failed.returncode == 1
        assert json.loads(failed.stdout)["verdict"] == "failed"

    status = run_ccpr(project_root, "status", "--json")
    payload = json.loads(status.stdout)
    assert payload["decisions_open"] == ["gate-dod-postmortem-attempt-3"]

    decided = run_ccpr(
        project_root,
        "decide",
        "gate-dod-postmortem-attempt-3",
        "pass-with-conditions",
        "--defer",
        "follow up on the flaky test command",
        "--json",
    )

    assert decided.returncode == 0
    assert json.loads(decided.stdout)["closed"] is True

    runs_list = run_ccpr(project_root, "runs", "--json")
    assert json.loads(runs_list.stdout)["open"] == []

    # The deferred item survives the run's own close -- it lives in the
    # tracker, not in the (now-deleted) run file (IC-52).
    items = run_ccpr(project_root, "item", "list", "--json")
    titles = [item["fields"]["title"] for item in json.loads(items.stdout)]
    assert "follow up on the flaky test command" in titles
