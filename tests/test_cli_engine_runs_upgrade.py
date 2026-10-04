"""`ccpr runs upgrade` (IC-16): the human confirms that a run continues under the
ccpr checkout as it is now, which re-pins `ccpr_ref` and `recipe_version`.
"""

import json
import os

from _cli_engine_test_helpers import git, make_project, run_ccpr
from ccpr.engine import runs

ENV = dict(os.environ, CCPR_SESSION_ID="upgrade-test-session")


def _start(project_root, *extra):
    started = run_ccpr(project_root, "runs", "start", "bugfix", *extra, "--json", env=ENV)
    assert started.returncode == 0, started.stderr
    return json.loads(started.stdout)["run"]


def _move_ccpr_head(project_root, *, bump_bugfix_version=False):
    ccpr_root = project_root / ".ccpr"
    if bump_bugfix_version:
        recipe = ccpr_root / "recipes" / "bugfix.md"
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
