"""ccpr drift (IC-16): a run that was started under another ccpr `HEAD` than the
checkout has now is refused by every command that acts on it, at the entry,
before anything is written, committed or created; a human confirms with
`ccpr runs upgrade`.
"""

import json
import os

import pytest

from _cli_engine_test_helpers import (
    ccpr_copy_root,
    ccpr_data_dir,
    ccpr_data_dir_of,
    git,
    make_project,
    run_ccpr,
    run_step_done,
)
from ccpr.engine import runs

ENV = dict(os.environ, CCPR_SESSION_ID="drift-test-session")

# Every command that writes the run or acts on its behalf. `status`, `next`, `runs select`,
# `sprint next-item` (read-only), `inbox ...` (no run) and `runs abandon` (the emergency exit)
# are deliberately absent.
REFUSED_ON_DRIFT = [
    ["step", "done", "investigate"],
    ["outcome", "bug"],
    ["gate"],
    ["gate", "--judge", "dod[1]=pass:ok"],
    ["decide", "gate-1", "retry"],
    ["runs", "bind", "EPIC-1"],
    ["sprint", "start"],
    ["sprint", "run"],
]


def _start_and_drift(tmp_path):
    project_root = make_project(tmp_path)
    started = run_ccpr(project_root, "runs", "start", "bugfix", "--json", env=ENV)
    assert started.returncode == 0, started.stderr
    run_id = json.loads(started.stdout)["run"]
    git(ccpr_copy_root(project_root), "commit", "-q", "--allow-empty", "-m", "ccpr moves on")
    return project_root, run_id


@pytest.mark.parametrize("command", REFUSED_ON_DRIFT, ids=[" ".join(c) for c in REFUSED_ON_DRIFT])
def test_a_run_affecting_command_is_refused_with_exit_4_before_anything_is_written(tmp_path, command):
    project_root, run_id = _start_and_drift(tmp_path)
    head = git(project_root, "rev-parse", "HEAD")

    result = run_ccpr(project_root, *command, env=ENV)

    assert result.returncode == 4, result.stderr
    assert f"ccpr runs upgrade --run {run_id}" in result.stderr
    assert f"ccpr runs abandon {run_id} --reason <why>" in result.stderr
    assert "ccpr runs start bugfix --at-phase <phase> --reason <why>" in result.stderr
    assert git(project_root, "rev-parse", "HEAD") == head
    assert git(project_root, "status", "--porcelain", "--", ".ccpr-state") == ""


def test_the_refusal_comes_before_step_outputs_are_stubbed_or_committed(tmp_path):
    project_root, _ = _start_and_drift(tmp_path)
    head = git(project_root, "rev-parse", "HEAD")

    result = run_step_done(project_root, "investigate")

    assert result.returncode == 4, result.stderr
    assert git(project_root, "rev-parse", "HEAD") == head


def test_the_read_only_commands_and_abandon_still_work_under_drift(tmp_path):
    project_root, run_id = _start_and_drift(tmp_path)

    assert run_ccpr(project_root, "status", env=ENV).returncode == 0
    assert run_ccpr(project_root, "next", env=ENV).returncode == 0
    assert run_ccpr(project_root, "runs", env=ENV).returncode == 0
    assert run_ccpr(project_root, "runs", "select", run_id, env=ENV).returncode == 0
    abandoned = run_ccpr(project_root, "runs", "abandon", run_id, "--reason", "drifted", env=ENV)
    assert abandoned.returncode == 0, abandoned.stderr
    assert runs.load_run(project_root, run_id).status == "closed"


def test_a_closed_run_is_not_reported_as_drifted(tmp_path):
    project_root, run_id = _start_and_drift(tmp_path)
    assert run_ccpr(project_root, "runs", "abandon", run_id, "--reason", "x", env=ENV).returncode == 0

    result = run_ccpr(project_root, "step", "done", "investigate", "--run", run_id, env=ENV)

    assert result.returncode == 1
    assert "is not open" in result.stderr
    assert "runs upgrade" not in result.stderr


def test_after_the_upgrade_the_run_goes_on(tmp_path):
    project_root, _ = _start_and_drift(tmp_path)
    assert run_ccpr(project_root, "runs", "upgrade", env=ENV).returncode == 0

    result = run_step_done(project_root, "investigate")

    assert result.returncode == 0, result.stderr


def test_status_says_nothing_and_has_a_null_field_without_drift(tmp_path):
    project_root = make_project(tmp_path)
    assert run_ccpr(project_root, "runs", "start", "bugfix", env=ENV).returncode == 0

    text = run_ccpr(project_root, "status", env=ENV)
    payload = json.loads(run_ccpr(project_root, "status", "--json", env=ENV).stdout)

    assert "drift" not in text.stdout
    assert payload["ccpr_drift"] is None


def test_status_names_head_the_runs_ref_and_the_confirm_command_under_drift(tmp_path):
    project_root, run_id = _start_and_drift(tmp_path)
    head = git(ccpr_copy_root(project_root), "rev-parse", "HEAD").strip()
    run_ref = runs.load_run(project_root, run_id).ccpr_ref

    text = run_ccpr(project_root, "status", env=ENV)
    payload = json.loads(run_ccpr(project_root, "status", "--json", env=ENV).stdout)

    assert text.returncode == 0, text.stderr
    (line,) = [line for line in text.stdout.splitlines() if line.startswith("ccpr drift:")]
    assert head[:12] in line and run_ref[:12] in line and head not in line and run_ref not in line
    assert f"ccpr runs upgrade --run {run_id}" in line
    assert payload["ccpr_drift"] == {"head": head, "run_ref": run_ref, "confirm": f"ccpr runs upgrade --run {run_id}"}


def _drop_recipe(root):
    (ccpr_data_dir_of(root) / "recipes" / "bugfix.md").unlink()


def _drop_current_phase(root):
    recipe = ccpr_data_dir_of(root) / "recipes" / "bugfix.md"
    text = recipe.read_text(encoding="utf-8")
    start = text.index("  - use: triage")
    end = text.index("  - use: fix")
    recipe.write_text(text[:start] + text[end:], encoding="utf-8")


@pytest.mark.parametrize("command", [["status"], ["next"]])
@pytest.mark.parametrize("change", [_drop_recipe, _drop_current_phase], ids=["recipe gone", "phase gone"])
def test_status_and_next_name_the_drift_and_the_way_out_when_the_recipe_or_phase_vanished(tmp_path, command, change):
    project_root, run_id = _start_and_drift(tmp_path)
    change(ccpr_copy_root(project_root))
    git(ccpr_copy_root(project_root), "add", "-A")
    git(ccpr_copy_root(project_root), "commit", "-q", "-m", "recipe changes")
    head = git(ccpr_copy_root(project_root), "rev-parse", "HEAD").strip()

    result = run_ccpr(project_root, *command, env=ENV)

    assert result.returncode == 1
    assert head[:12] in result.stderr
    assert f"ccpr runs abandon {run_id} --reason <why>" in result.stderr
    recipe = "<recipe>" if change is _drop_recipe else "bugfix"  # a gone recipe is not named: a start on it fails again
    assert f"ccpr runs start {recipe} --at-phase <phase> --reason <why>" in result.stderr
    assert "runs upgrade" not in result.stderr


def test_status_of_a_vanished_recipe_without_drift_keeps_its_plain_error(tmp_path):
    project_root = make_project(tmp_path)
    run_id = json.loads(run_ccpr(project_root, "runs", "start", "bugfix", "--json", env=ENV).stdout)["run"]
    (ccpr_data_dir(project_root) / "recipes" / "bugfix.md").unlink()  # uncommitted: HEAD unchanged

    result = run_ccpr(project_root, "status", "--run", run_id, env=ENV)

    assert result.returncode == 1
    assert "unknown recipe" in result.stderr
    assert "abandon" not in result.stderr
