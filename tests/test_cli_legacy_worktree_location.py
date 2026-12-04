"""A run, a sprint or an item whose worktree is still in the old sibling directory `<project>.worktrees` is refused by
every command that uses it, with the commands that move it; running those commands makes the command work.
"""

import json
import os
import re
import shlex
import shutil
import subprocess

from ccpr.engine import worktrees

from _cli_engine_test_helpers import git, run_ccpr
from _run_worktree_test_helpers import branches, commit_file, land, project as _project, reach_dod, start
from _run_worktree_test_helpers import worktree_of as _wt
from _sprint_worktree_test_helpers import started_sprint


def _to_the_old_location(root, name):
    old = worktrees.legacy_worktrees_dir(root) / name
    old.parent.mkdir(exist_ok=True)
    git(root, "worktree", "move", str(_wt(root, name)), str(old))
    return old


def _follow_the_move_commands(text):
    """Run the backticked commands of the message `text` as written, from the state a legacy run is in."""
    line = next(line for line in text.splitlines() if "worktree move" in line)
    commands = re.findall(r"`([^`]+)`", line)
    assert [shlex.split(c)[0] for c in commands] == ["mkdir", "git"], text
    for command in commands:
        done = subprocess.run(shlex.split(command), capture_output=True, text=True)
        assert done.returncode == 0, done.stderr


def _run_text(root, run_id):
    return (root / ".ccpr-state" / "runs" / f"{run_id}.md").read_text(encoding="utf-8")


def _legacy_run(tmp_path):
    root = _project(tmp_path, setup=None)
    run_id = start(root)["run"]
    return root, run_id, _to_the_old_location(root, run_id)


def test_status_shows_the_move_commands_as_the_review_range_error_and_goes_on(tmp_path):
    root, run_id, _old = _legacy_run(tmp_path)

    result = run_ccpr(root, "status", "--json")

    assert result.returncode == 0, result.stderr
    error = json.loads(result.stdout)["review_range_error"]
    assert "worktree move" in error and "git switch main" not in error
    _follow_the_move_commands(error)
    assert "review_range_error" not in json.loads(run_ccpr(root, "status", "--json").stdout)


def test_status_in_plain_text_prints_the_reason(tmp_path):
    root, _run_id, _old = _legacy_run(tmp_path)

    result = run_ccpr(root, "status")

    assert result.returncode == 0, result.stderr
    assert "worktree move" in result.stdout


def test_runs_land_refuses_a_run_in_the_old_location_and_the_move_makes_it_work(tmp_path):
    root, run_id, old = _legacy_run(tmp_path)

    refused = land(root)

    assert refused.returncode == 1
    assert "worktree move" in refused.stderr and "Traceback" not in refused.stderr
    assert old.is_dir() and not _wt(root, run_id).exists()
    _follow_the_move_commands(refused.stderr)
    assert land(root).returncode == 0


def test_the_dod_gate_does_not_close_a_run_in_the_old_location_and_the_move_makes_it_pass(tmp_path):
    root = _project(tmp_path, setup=None)
    run_id = reach_dod(root)
    commit_file(_wt(root, run_id), "feature.txt", "feature\n", "add the feature")
    old = _to_the_old_location(root, run_id)

    refused = run_ccpr(root, "gate", "--json")

    assert refused.returncode != 0
    assert "worktree move" in refused.stdout + refused.stderr and "Traceback" not in refused.stderr
    assert "Merge branch" not in git(root, "log", "--format=%s")
    assert not (root / "feature.txt").exists()
    assert "status: open" in _run_text(root, run_id)
    assert old.is_dir() and f"run/{run_id}" in branches(root)
    command_text = json.loads(refused.stdout)["criteria"]
    reason = next(c["detail"] for c in command_text if "worktree move" in c.get("detail", ""))
    _follow_the_move_commands(reason)
    passed = run_ccpr(root, "gate", "--json")
    assert passed.returncode == 0, passed.stdout + passed.stderr
    assert (root / "feature.txt").is_file() and not _wt(root, run_id).exists()


def test_runs_abandon_refuses_before_closing_anything_and_the_move_makes_it_work(tmp_path):
    root, run_id, old = _legacy_run(tmp_path)
    head = git(root, "rev-parse", "HEAD").strip()

    refused = run_ccpr(root, "runs", "abandon", run_id, "--reason", "no longer needed")

    assert refused.returncode == 1
    assert "worktree move" in refused.stderr and "Traceback" not in refused.stderr
    assert git(root, "rev-parse", "HEAD").strip() == head
    assert "status: open" in _run_text(root, run_id)
    assert old.is_dir() and f"run/{run_id}" in branches(root)
    _follow_the_move_commands(refused.stderr)
    done = run_ccpr(root, "runs", "abandon", run_id, "--reason", "no longer needed")
    assert done.returncode == 0, done.stderr
    assert not _wt(root, run_id).exists()


def test_runs_abandon_refuses_a_sprint_run_in_the_old_location_before_closing_anything_and_the_move_makes_it_work(
    tmp_path,
):
    root, run_id, _worktree = started_sprint(tmp_path)
    old = _to_the_old_location(root, run_id)
    head = git(root, "rev-parse", "HEAD").strip()
    run_file = _run_text(root, run_id)

    refused = run_ccpr(root, "runs", "abandon", run_id, "--reason", "no longer needed")

    assert refused.returncode == 1
    assert "worktree move" in refused.stderr and "Traceback" not in refused.stderr
    assert git(root, "rev-parse", "HEAD").strip() == head
    assert _run_text(root, run_id) == run_file and "status: open" in run_file
    assert old.is_dir() and not _wt(root, run_id).exists()
    _follow_the_move_commands(refused.stderr)
    done = run_ccpr(root, "runs", "abandon", run_id, "--reason", "no longer needed")
    assert done.returncode == 0, done.stderr
    assert "status: open" not in _run_text(root, run_id)
    assert not _wt(root, run_id).exists()


def test_sprint_worktree_refuses_an_item_in_the_old_location_and_the_move_makes_it_work(tmp_path):
    root = _project(tmp_path, setup=None)
    assert run_ccpr(root, "sprint", "worktree", "IC-1").returncode == 0
    old = _to_the_old_location(root, "IC-1")
    before = branches(root)

    refused = run_ccpr(root, "sprint", "worktree", "IC-1")

    assert refused.returncode == 1
    assert "worktree move" in refused.stderr and "Traceback" not in refused.stderr
    assert branches(root) == before and old.is_dir() and not _wt(root, "IC-1").exists()
    _follow_the_move_commands(refused.stderr)
    again = run_ccpr(root, "sprint", "worktree", "IC-1", "--json")
    assert again.returncode == 0, again.stderr
    assert json.loads(again.stdout)["created"] is False


def test_sprint_run_refuses_a_sprint_worktree_in_the_old_location_before_any_session(tmp_path):
    root, run_id, _worktree = started_sprint(tmp_path, recipe="unattended-loop")
    old = _to_the_old_location(root, run_id)
    env = {**os.environ, "CCPR_CLAUDE_BIN": shutil.which("true")}

    refused = run_ccpr(root, "sprint", "run", env=env)

    assert refused.returncode == 1
    assert "worktree move" in refused.stderr and "Traceback" not in refused.stderr
    assert old.is_dir()
    _follow_the_move_commands(refused.stderr)
    assert "worktree move" not in run_ccpr(root, "sprint", "run", env=env).stderr


def test_sprint_worktree_refuses_while_the_sprint_worktree_is_in_the_old_location_and_the_move_makes_it_work(
    tmp_path,
):
    root, run_id, _worktree = started_sprint(tmp_path)
    old = _to_the_old_location(root, run_id)
    before = branches(root)

    refused = run_ccpr(root, "sprint", "worktree", "IC-1")

    assert refused.returncode == 1
    assert "worktree move" in refused.stderr and "Traceback" not in refused.stderr
    assert branches(root) == before and "item/IC-1" not in branches(root)
    assert not _wt(root, "IC-1").exists() and old.is_dir()
    _follow_the_move_commands(refused.stderr)
    done = run_ccpr(root, "sprint", "worktree", "IC-1", "--json")
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["created"] is True
