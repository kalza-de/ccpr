"""`ccpr runs upgrade` (IC-16): the human confirms that a run continues under the
ccpr checkout as it is now, which re-pins `ccpr_ref` and `recipe_version`.
"""

import json
import os

from _cli_engine_test_helpers import ccpr_copy_root, ccpr_data_dir_of, git, make_project, run_ccpr
from ccpr.engine import runs

ENV = dict(os.environ, CCPR_SESSION_ID="upgrade-test-session")


def _start(project_root, *extra):
    started = run_ccpr(project_root, "runs", "start", "bugfix", *extra, "--json", env=ENV)
    assert started.returncode == 0, started.stderr
    return json.loads(started.stdout)["run"]


def _move_ccpr_head(project_root, *, bump_bugfix_version=False):
    ccpr_root = ccpr_copy_root(project_root)
    if bump_bugfix_version:
        recipe = ccpr_data_dir_of(ccpr_root) / "recipes" / "bugfix.md"
        recipe.write_text(recipe.read_text(encoding="utf-8").replace("version: 1\n", "version: 2\n", 1), encoding="utf-8")
        git(ccpr_root, "commit", "-q", "-am", "bump the bugfix recipe")
    else:
        git(ccpr_root, "commit", "-q", "--allow-empty", "-m", "ccpr moves on")
    return git(ccpr_root, "rev-parse", "HEAD").strip()


def _run_file(run_id):
    return f".ccpr-state/runs/{run_id}.md"


def test_upgrade_re_pins_the_ref_in_one_commit_that_names_old_and_new_ref(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    old_ref = runs.load_run(project_root, run_id).ccpr_ref
    new_ref = _move_ccpr_head(project_root)
    commits = int(git(project_root, "rev-list", "--count", "HEAD", "--", _run_file(run_id)))

    result = run_ccpr(project_root, "runs", "upgrade", env=ENV)

    assert result.returncode == 0, result.stderr
    assert runs.load_run(project_root, run_id).ccpr_ref == new_ref
    assert int(git(project_root, "rev-list", "--count", "HEAD", "--", _run_file(run_id))) == commits + 1
    message = git(project_root, "log", "-1", "--format=%B", "--", _run_file(run_id))
    assert f"chore(ccpr): {run_id} upgrade" in message
    assert f"ccpr_ref: {old_ref} -> {new_ref}" in message
    assert "recipe_version" not in message
    assert git(project_root, "status", "--porcelain", "--", ".ccpr-state/runs") == ""


def test_upgrade_re_pins_the_recipe_version_when_the_recipe_changed(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    assert runs.load_run(project_root, run_id).recipe_version == 1
    _move_ccpr_head(project_root, bump_bugfix_version=True)

    result = run_ccpr(project_root, "runs", "upgrade", env=ENV)

    assert result.returncode == 0, result.stderr
    assert runs.load_run(project_root, run_id).recipe_version == 2
    message = git(project_root, "log", "-1", "--format=%B", "--", _run_file(run_id))
    assert "recipe_version: 1 -> 2" in message


def test_upgrade_without_drift_has_nothing_to_do_and_commits_nothing(tmp_path):
    project_root = make_project(tmp_path)
    _start(project_root)
    head = git(project_root, "rev-parse", "HEAD")

    result = run_ccpr(project_root, "runs", "upgrade", env=ENV)

    assert result.returncode == 3
    assert "no drift" in result.stderr
    assert git(project_root, "rev-parse", "HEAD") == head


def test_upgrade_takes_the_run_to_act_on_from_the_run_flag(tmp_path):
    project_root = make_project(tmp_path)
    first = _start(project_root)
    second = _start(project_root)
    new_ref = _move_ccpr_head(project_root)

    result = run_ccpr(project_root, "runs", "upgrade", "--run", first)

    assert result.returncode == 0, result.stderr
    assert runs.load_run(project_root, first).ccpr_ref == new_ref
    assert runs.load_run(project_root, second).ccpr_ref != new_ref


def _commit_in_ccpr(project_root, message, edit):
    ccpr_root = ccpr_copy_root(project_root)
    edit(ccpr_root)
    git(ccpr_root, "add", "-A")
    git(ccpr_root, "commit", "-q", "-m", message)


def test_upgrade_of_a_closed_run_is_refused_as_not_open_not_as_no_drift(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    _move_ccpr_head(project_root)
    assert run_ccpr(project_root, "runs", "abandon", run_id, "--reason", "x", env=ENV).returncode == 0
    head = git(project_root, "rev-parse", "HEAD")

    result = run_ccpr(project_root, "runs", "upgrade", "--run", run_id, env=ENV)

    assert result.returncode == 1
    assert "not open" in result.stderr
    assert "no drift" not in result.stderr
    assert git(project_root, "rev-parse", "HEAD") == head


def test_upgrade_when_the_recipe_is_gone_names_abandon_and_a_start_at_a_phase_as_the_way_out(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    _commit_in_ccpr(project_root, "drop the recipe", lambda root: (ccpr_data_dir_of(root) / "recipes" / "bugfix.md").unlink())
    head = git(project_root, "rev-parse", "HEAD")

    result = run_ccpr(project_root, "runs", "upgrade", env=ENV)

    assert result.returncode == 1
    assert "unknown recipe" in result.stderr
    assert f"ccpr runs abandon {run_id} --reason <why>" in result.stderr
    assert "ccpr runs start <recipe> --at-phase <phase> --reason <why>" in result.stderr
    assert "runs start bugfix" not in result.stderr
    assert git(project_root, "rev-parse", "HEAD") == head


def test_the_way_out_of_a_run_with_a_work_item_restarts_it_on_the_same_item(tmp_path):
    project_root = make_project(tmp_path)
    added = run_ccpr(project_root, "item", "add", "--title", "t", "--type", "task", "--priority", "medium", "--json")
    item = json.loads(added.stdout)["fields"]["id"]
    _start(project_root, "--work-item", item)
    _commit_in_ccpr(project_root, "drop the recipe", lambda root: (ccpr_data_dir_of(root) / "recipes" / "bugfix.md").unlink())

    result = run_ccpr(project_root, "runs", "upgrade", env=ENV)

    assert f"ccpr runs start <recipe> --work-item {item} --at-phase <phase> --reason <why>" in result.stderr


def test_upgrade_when_the_current_phase_is_gone_refuses_names_the_way_out_and_writes_nothing(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)

    def drop_current_phase(root):
        recipe = ccpr_data_dir_of(root) / "recipes" / "bugfix.md"
        text = recipe.read_text(encoding="utf-8")
        start, end = text.index("  - use: triage"), text.index("  - use: fix")
        recipe.write_text(text[:start] + text[end:], encoding="utf-8")

    _commit_in_ccpr(project_root, "drop the phase", drop_current_phase)
    head = git(project_root, "rev-parse", "HEAD")
    before = (project_root / _run_file(run_id)).read_text(encoding="utf-8")

    result = run_ccpr(project_root, "runs", "upgrade", env=ENV)

    assert result.returncode == 1
    assert "phase 'triage' no longer exists in recipe 'bugfix'" in result.stderr
    assert f"ccpr runs abandon {run_id} --reason <why>" in result.stderr
    assert "ccpr runs start bugfix --at-phase <phase> --reason <why>" in result.stderr
    assert git(project_root, "rev-parse", "HEAD") == head
    assert (project_root / _run_file(run_id)).read_text(encoding="utf-8") == before
