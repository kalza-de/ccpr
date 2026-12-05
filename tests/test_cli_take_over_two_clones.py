"""A run handed over between two clones of one bare origin, through the real CLI: clone A starts the run and
pushes `main` and `run/<id>`; clone B is told how to take it over, does so, sees the review range, lands and
closes the run, and deletes the remote branch with the command the close output names. ccpr itself never pushes
or fetches here: every git transfer is a plain git command of the test.
"""

import json
import subprocess
import sys

from _cli_engine_test_helpers import ccpr_env, copy_src_root, git
from _run_worktree_test_helpers import commit_file, project as _project, remote_branches, run_named, start as _start
from _run_worktree_test_helpers import worktree_of as _wt


def _clone_b(tmp_path, bare):
    """A second clone of `bare`, set up as a developer's machine would be: an identity, and the worktree
    directory ignored (what the managed `.gitignore` block does in a real project)."""
    clone = tmp_path / "clone-b"
    git(tmp_path, "clone", "-q", str(bare), str(clone))
    git(clone, "config", "user.email", "other@example.com")
    git(clone, "config", "user.name", "Other")
    with (clone / ".git" / "info" / "exclude").open("a", encoding="utf-8") as handle:
        handle.write(".ccpr-worktrees/\n")
    return clone


def test_handover_between_two_clones(tmp_path, monkeypatch):
    # Clone A: start a run with its own commit and give it away with two plain pushes.
    root_a = _project(tmp_path, setup=None)
    bare = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", str(bare))
    git(root_a, "remote", "add", "origin", str(bare))
    run_id = _start(root_a, "with-dod")["run"]
    commit_file(_wt(root_a, run_id), "feature.txt", "feature\n", "add the feature")
    git(root_a, "push", "-q", "-u", "origin", "main")
    git(_wt(root_a, run_id), "push", "-q", "-u", "origin", f"run/{run_id}")

    # Clone B runs the same ccpr as A (the copy next to A's project).
    clone_b = _clone_b(tmp_path, bare)
    env = ccpr_env(copy_src_root(root_a))

    def ccpr_b(*args):
        return subprocess.run(
            [sys.executable, "-m", "ccpr", *args], capture_output=True, text=True, cwd=str(clone_b), env=env
        )

    before = ccpr_b("status")
    assert before.returncode == 0, before.stderr
    assert f"ccpr runs take-over {run_id}" in before.stdout

    taken = ccpr_b("runs", "take-over", run_id, "--json")
    assert taken.returncode == 0, taken.stderr
    assert json.loads(taken.stdout)["source"] == "remote-branch"
    assert _wt(clone_b, run_id).is_dir()
    assert (_wt(clone_b, run_id) / "feature.txt").read_text(encoding="utf-8") == "feature\n"

    after = ccpr_b("status")
    assert after.returncode == 0, after.stderr
    assert f"review range: refs/heads/main..refs/heads/run/{run_id}" in after.stdout.splitlines()

    # B finishes the run: the definition of done merges the run branch, closes the run and names the delete.
    assert ccpr_b("step", "done", "write-retro").returncode == 0
    assert ccpr_b("gate-manual", "--judge", "exit[0]=pass").returncode == 0
    closed = ccpr_b("gate")
    assert closed.returncode == 0, closed.stderr
    assert (clone_b / "feature.txt").read_text(encoding="utf-8") == "feature\n"
    assert f"run/{run_id}" in remote_branches(bare)

    monkeypatch.chdir(clone_b)
    deleted = run_named(closed.stdout, "git push origin --delete")
    assert deleted.returncode == 0, deleted.stderr
    assert f"run/{run_id}" not in remote_branches(bare)
