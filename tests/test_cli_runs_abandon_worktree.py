"""`ccpr runs abandon` of a run in a worktree: the worktree goes unless it holds uncommitted work, the branch stays."""

import json
import shlex
import shutil

from _cli_engine_test_helpers import git, run_ccpr
from _run_worktree_test_helpers import branches, commit_file, project as _project, push_with_upstream, remote_branches
from _run_worktree_test_helpers import run_named, start as _start
from _run_worktree_test_helpers import worktree_of as _wt


def _abandon(root, run_id, *args):
    return run_ccpr(root, "runs", "abandon", run_id, "--reason", "not needed", *args)


def _started(tmp_path):
    root = _project(tmp_path, setup=None)
    return root, _start(root)["run"]


def test_abandoning_a_clean_worktree_run_removes_the_worktree_keeps_the_branch_and_names_how_to_delete_it(tmp_path):
    root, run_id = _started(tmp_path)
    tip = commit_file(_wt(root, run_id), "feature.txt", "feature\n")
    delete = f"git -C {shlex.quote(str(root))} branch -D run/{run_id}"

    result = _abandon(root, run_id)

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        f"abandoned {run_id}",
        f"removed worktree {_wt(root, run_id)}",
        f"kept branch run/{run_id} -- delete it with `{delete}`",
    ]
    assert not _wt(root, run_id).exists()
    assert git(root, "rev-parse", f"refs/heads/run/{run_id}").strip() == tip  # the built work is not lost
    assert git(root, "worktree", "list", "--porcelain").count("worktree ") == 1
    assert run_named(result.stdout, "branch -D").returncode == 0  # the way out, as printed
    assert f"run/{run_id}" not in branches(root)


def test_abandoning_a_worktree_run_prints_the_worktree_and_the_branch_as_json(tmp_path):
    root, run_id = _started(tmp_path)

    result = _abandon(root, run_id, "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["run"] == run_id and payload["closed"] is True
    assert payload["worktree_close"] == {
        "branch": f"run/{run_id}",
        "worktree": str(_wt(root, run_id)),
        "integration_branch": None,
        "merge_commit": None,
        "worktree_removed": True,
        "branch_deleted": False,
        "left": [],
        "branch_kept": True,
        "delete_branch": f"git -C {shlex.quote(str(root))} branch -D run/{run_id}",
    }


def test_a_worktree_with_uncommitted_work_stays_and_is_named_with_the_way_to_remove_it(tmp_path):
    root, run_id = _started(tmp_path)
    (_wt(root, run_id) / "scratch.txt").write_text("loose\n", encoding="utf-8")

    result = _abandon(root, run_id)

    assert result.returncode == 0, result.stderr
    assert "status: closed" in (root / ".ccpr-state" / "runs" / f"{run_id}.md").read_text(encoding="utf-8")
    assert (_wt(root, run_id) / "scratch.txt").read_text(encoding="utf-8") == "loose\n"
    lines = result.stdout.splitlines()
    assert lines[0] == f"abandoned {run_id}"
    assert lines[1].startswith(f"left the worktree {_wt(root, run_id)} -- remove it by hand: look at what is in it")
    assert lines[2].startswith(f"kept branch run/{run_id} -- delete it with ")
    assert run_named(result.stdout, "worktree remove --force").returncode == 0  # the way out, as printed
    assert not _wt(root, run_id).exists()


def test_a_worktree_directory_that_is_already_gone_is_forgotten_by_git_without_a_leftover(tmp_path):
    root, run_id = _started(tmp_path)
    shutil.rmtree(_wt(root, run_id))

    result = _abandon(root, run_id, "--json")

    assert result.returncode == 0, result.stderr
    closed = json.loads(result.stdout)["worktree_close"]
    assert (closed["worktree_removed"], closed["left"]) == (True, [])
    assert git(root, "worktree", "list", "--porcelain").count("worktree ") == 1


def test_abandoning_a_run_without_a_worktree_prints_what_it_always_did(tmp_path):
    root = _project(tmp_path, setup=None)
    run_id = _start(root, "plain")["run"]

    plain = _abandon(root, run_id)
    other = _start(root, "plain")["run"]
    as_json = json.loads(_abandon(root, other, "--json").stdout)

    assert plain.stdout.splitlines() == [f"abandoned {run_id}"]
    assert "worktree_close" not in as_json


def test_the_kept_branch_line_is_free_of_terminal_escapes():
    from ccpr.engine import landing

    closure = {
        "branch": "run/x\x1b[31m",
        "worktree": "/w",
        "integration_branch": None,
        "merge_commit": None,
        "worktree_removed": True,
        "branch_deleted": False,
        "left": [],
        "branch_kept": True,
        "delete_branch": "git -C /p branch -D run/x\x1b[31m",
    }

    lines = landing.closure_lines(closure)

    assert lines[-1].startswith("kept branch run/x")
    assert not any("\x1b" in line for line in lines)


def test_abandon_output_and_json_name_remote_delete(tmp_path, monkeypatch):
    root, run_id = _started(tmp_path)
    bare = push_with_upstream(root, run_id)
    delete = f"git push origin --delete run/{run_id}"

    result = _abandon(root, run_id, "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["worktree_close"]["delete_remote_branch"] == delete
    monkeypatch.chdir(root)
    assert run_named(f"`{delete}`", "git push origin --delete").returncode == 0
    assert f"run/{run_id}" not in remote_branches(bare)


def test_abandon_text_names_remote_delete(tmp_path):
    root, run_id = _started(tmp_path)
    push_with_upstream(root, run_id)

    result = _abandon(root, run_id)

    assert result.returncode == 0, result.stderr
    assert (
        f"kept the remote branch of run/{run_id} -- delete it with `git push origin --delete run/{run_id}`"
        in result.stdout.splitlines()
    )
