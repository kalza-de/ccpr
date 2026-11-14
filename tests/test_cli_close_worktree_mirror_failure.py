"""A run in a worktree that closes without a passed definition of done (an abort decision, an `end:` outcome,
`ccpr runs abandon`) while the tracker mirror fails: the run is closed, the worktree is still cleaned up like in
any such close and the error names what was removed or left, with the way out of each.
"""

import json
import shlex

import pytest

from ccpr import cli
from ccpr.engine import runs as runs_mod

from _cli_engine_test_helpers import ccpr_data_dir, run_ccpr, use_copy_data
from _run_worktree_test_helpers import branches, project as _project, run_named, worktree_of as _wt

PREFIX = "tracker is down. Its branch and worktree: "


def _item(root):
    added = run_ccpr(root, "item", "add", "--title", "build it", "--type", "task", "--priority", "medium", "--json")
    return json.loads(added.stdout)["fields"]["id"]


def _closed(root, run_id):
    return "status: closed" in (root / ".ccpr-state" / "runs" / f"{run_id}.md").read_text(encoding="utf-8")


def _aborting(tmp_path):
    """`(root, run id, argv)` of a run with a work item and an open abort decision; argv takes the abort."""
    root = _project(tmp_path, setup=None, tests="false")
    run_id = json.loads(run_ccpr(root, "runs", "start", "with-dod", "--work-item", _item(root), "--json").stdout)["run"]
    assert run_ccpr(root, "step", "done", "write-retro").returncode == 0
    assert run_ccpr(root, "gate-manual", "--judge", "exit[0]=pass").returncode == 0
    for _ in range(3):
        assert run_ccpr(root, "gate", "--non-interactive").returncode == 1
    [decision] = json.loads(run_ccpr(root, "status", "--json").stdout)["decisions_open"]
    return root, run_id, ["decide", decision, "abort"]


def _ending(tmp_path):
    """`(root, run id, argv)` of a run with a work item whose triage outcome is recorded; argv ends it."""
    root = _project(tmp_path, setup=None)
    recipe = ccpr_data_dir(root) / "recipes" / "with-outcome.md"
    recipe.write_text(recipe.read_text(encoding="utf-8").replace("mode: none", "mode: optional"), encoding="utf-8")
    run_id = json.loads(run_ccpr(root, "runs", "start", "with-outcome", "--work-item", _item(root), "--json").stdout)[
        "run"
    ]
    assert run_ccpr(root, "step", "done", "investigate").returncode == 0
    assert run_ccpr(root, "outcome", "not_reproducible").returncode == 0
    return root, run_id, ["gate-manual", "--judge", "exit[0]=pass"]


def _abandoning(tmp_path):
    root = _project(tmp_path, setup=None)
    run_id = json.loads(run_ccpr(root, "runs", "start", "with-dod", "--work-item", _item(root), "--json").stdout)["run"]
    return root, run_id, ["runs", "abandon", run_id, "--reason", "not needed"]


PATHS = {"abort": _aborting, "end-outcome": _ending, "abandon": _abandoning}


def _with_a_failing_tracker(monkeypatch, root, argv, capsys):
    use_copy_data(monkeypatch, root)

    def tracker_is_down(provider, run_state, mirror, *_way_out):
        raise runs_mod.WorkItemMirrorError("tracker is down")

    monkeypatch.setattr(runs_mod, "_mirror_close", tracker_is_down)
    code = cli.main([*argv, "--project", str(root)])
    return code, capsys.readouterr().err


@pytest.mark.parametrize("path", PATHS)
def test_a_failed_tracker_mirror_still_removes_the_clean_worktree_and_names_the_kept_branch(
    tmp_path, monkeypatch, capsys, path
):
    root, run_id, argv = PATHS[path](tmp_path)
    delete = f"git -C {shlex.quote(str(root))} branch -D run/{run_id}"

    code, err = _with_a_failing_tracker(monkeypatch, root, argv, capsys)

    assert code == 1
    assert PREFIX in err
    assert f"removed worktree {_wt(root, run_id)}; kept branch run/{run_id} -- delete it with `{delete}`" in err
    assert _closed(root, run_id)
    assert not _wt(root, run_id).exists() and f"run/{run_id}" in branches(root)
    assert run_named(err, "branch -D").returncode == 0  # the way out, as printed
    assert f"run/{run_id}" not in branches(root)


@pytest.mark.parametrize("path", PATHS)
def test_a_failed_tracker_mirror_leaves_a_dirty_worktree_and_names_the_way_to_remove_it(
    tmp_path, monkeypatch, capsys, path
):
    root, run_id, argv = PATHS[path](tmp_path)
    (_wt(root, run_id) / "scratch.txt").write_text("loose\n", encoding="utf-8")

    code, err = _with_a_failing_tracker(monkeypatch, root, argv, capsys)

    assert code == 1
    assert PREFIX + f"left the worktree {_wt(root, run_id)} -- remove it by hand: look at what is in it" in err
    assert f"; kept branch run/{run_id} -- delete it with `" in err
    assert _closed(root, run_id)
    assert (_wt(root, run_id) / "scratch.txt").read_text(encoding="utf-8") == "loose\n"
    assert run_named(err, "worktree remove --force").returncode == 0
    assert not _wt(root, run_id).exists()


def test_a_failed_tracker_mirror_of_a_run_without_a_worktree_raises_the_mirror_error_alone(
    tmp_path, monkeypatch, capsys
):
    root = _project(tmp_path, setup=None)
    path = ccpr_data_dir(root) / "recipes" / "with-dod.md"
    path.write_text(path.read_text(encoding="utf-8").replace("worktree: true\n", ""), encoding="utf-8")
    run_id = json.loads(run_ccpr(root, "runs", "start", "with-dod", "--work-item", _item(root), "--json").stdout)["run"]

    code, err = _with_a_failing_tracker(
        monkeypatch, root, ["runs", "abandon", run_id, "--reason", "not needed"], capsys
    )

    assert code == 1
    assert "tracker is down" in err and "Its branch and worktree" not in err
    assert _closed(root, run_id)


def test_a_cleanup_that_raises_after_a_failed_tracker_mirror_keeps_the_mirror_error_and_says_the_run_is_closed(
    tmp_path, monkeypatch, capsys
):
    from ccpr.engine import landing

    root, run_id, argv = _abandoning(tmp_path)

    def cleanup_breaks(_project_root, _run_state):
        raise RuntimeError("cleanup broke")

    monkeypatch.setattr(landing, "abandon_worktree", cleanup_breaks)
    code, err = _with_a_failing_tracker(monkeypatch, root, argv, capsys)

    assert code == 1
    assert "tracker is down. Cleaning up its worktree failed too: cleanup broke" in err
    assert _closed(root, run_id)
