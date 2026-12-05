"""A run in a worktree that closes without a passed definition of done (an abort decision, an `end:` or a
`handoff:` outcome) is treated like `ccpr runs abandon`: its worktree goes unless it holds uncommitted work, its
branch stays and the command that deletes it is named, in the text and the JSON of each command."""

import json
import shlex

from _cli_engine_test_helpers import ccpr_data_dir, git, run_ccpr
from _run_worktree_test_helpers import branches, commit_file, project as _project, push_with_upstream, reach_dod
from _run_worktree_test_helpers import run_named, start as _start
from _run_worktree_test_helpers import worktree_of as _wt


def _gate(root, *args):
    return run_ccpr(root, "gate", "--non-interactive", *args)


def _delete_command(root, run_id):
    return f"git -C {shlex.quote(str(root))} branch -D run/{run_id}"


def _aborted_run(tmp_path):
    """A run in a worktree whose definition of done failed three times, so an abort decision is open."""
    root = _project(tmp_path, setup=None, tests="false")
    run_id = reach_dod(root)
    commit_file(_wt(root, run_id), "feature.txt", "feature\n")
    for _ in range(3):
        assert _gate(root).returncode == 1
    [decision] = json.loads(run_ccpr(root, "status", "--json").stdout)["decisions_open"]
    return root, run_id, decision


def _run_ended_by(tmp_path, outcome, *flags):
    """A run of `with-outcome` whose triage phase records `outcome`; returns `(root, run id, gate result)`."""
    root = _project(tmp_path, setup=None)
    run_id = _start(root, "with-outcome")["run"]
    assert run_ccpr(root, "step", "done", "investigate").returncode == 0
    assert run_ccpr(root, "outcome", outcome).returncode == 0
    return root, run_id, run_ccpr(root, "gate-manual", "--judge", "exit[0]=pass", *flags)


def _closed(root, run_id):
    return "status: closed" in (root / ".ccpr-state" / "runs" / f"{run_id}.md").read_text(encoding="utf-8")


def _kept_payload(root, run_id):
    return {
        "branch": f"run/{run_id}",
        "worktree": str(_wt(root, run_id)),
        "integration_branch": None,
        "merge_commit": None,
        "worktree_removed": True,
        "branch_deleted": False,
        "left": [],
        "branch_kept": True,
        "delete_branch": _delete_command(root, run_id),
    }


def test_an_abort_decision_removes_the_worktree_keeps_the_branch_and_names_how_to_delete_it_as_json(tmp_path):
    root, run_id, decision = _aborted_run(tmp_path)

    result = run_ccpr(root, "decide", decision, "abort", "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["worktree_close"] == _kept_payload(root, run_id)
    assert _closed(root, run_id)
    assert not _wt(root, run_id).exists() and f"run/{run_id}" in branches(root)


def test_an_abort_decision_prints_what_was_removed_and_kept_and_the_way_out_works(tmp_path):
    root, run_id, decision = _aborted_run(tmp_path)

    result = run_ccpr(root, "decide", decision, "abort")

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        f"run {run_id} closed",
        f"removed worktree {_wt(root, run_id)}",
        f"kept branch run/{run_id} -- delete it with `{_delete_command(root, run_id)}`",
    ]
    assert run_named(result.stdout, "branch -D").returncode == 0
    assert f"run/{run_id}" not in branches(root)


def test_an_abort_decision_leaves_a_worktree_with_uncommitted_work_and_names_the_way_to_remove_it(tmp_path):
    root, run_id, decision = _aborted_run(tmp_path)
    (_wt(root, run_id) / "scratch.txt").write_text("loose\n", encoding="utf-8")

    result = run_ccpr(root, "decide", decision, "abort")

    assert result.returncode == 0, result.stderr
    assert _closed(root, run_id)
    assert (_wt(root, run_id) / "scratch.txt").read_text(encoding="utf-8") == "loose\n"
    lines = result.stdout.splitlines()
    assert lines[1].startswith(f"left the worktree {_wt(root, run_id)} -- remove it by hand: look at what is in it")
    assert lines[2].startswith(f"kept branch run/{run_id} -- delete it with ")
    assert run_named(result.stdout, "worktree remove --force").returncode == 0
    assert not _wt(root, run_id).exists()


def test_an_end_outcome_removes_the_worktree_keeps_the_branch_and_names_how_to_delete_it_as_json(tmp_path):
    root, run_id, result = _run_ended_by(tmp_path, "not_reproducible", "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["result"] == "rejected"
    assert payload["worktree_close"] == _kept_payload(root, run_id)
    assert _closed(root, run_id)
    assert not _wt(root, run_id).exists() and f"run/{run_id}" in branches(root)


def test_an_end_outcome_prints_what_was_removed_and_kept_and_the_way_out_works(tmp_path):
    root, run_id, result = _run_ended_by(tmp_path, "not_reproducible")

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-3:] == [
        "run closed: rejected",
        f"removed worktree {_wt(root, run_id)}",
        f"kept branch run/{run_id} -- delete it with `{_delete_command(root, run_id)}`",
    ]
    assert run_named(result.stdout, "branch -D").returncode == 0
    assert f"run/{run_id}" not in branches(root)


def test_an_end_outcome_leaves_a_worktree_with_uncommitted_work_and_names_the_way_to_remove_it(tmp_path):
    root = _project(tmp_path, setup=None)
    run_id = _start(root, "with-outcome")["run"]
    (_wt(root, run_id) / "scratch.txt").write_text("loose\n", encoding="utf-8")
    assert run_ccpr(root, "step", "done", "investigate").returncode == 0
    assert run_ccpr(root, "outcome", "not_reproducible").returncode == 0

    result = run_ccpr(root, "gate-manual", "--judge", "exit[0]=pass")

    assert result.returncode == 0, result.stderr
    assert _closed(root, run_id)
    assert (_wt(root, run_id) / "scratch.txt").read_text(encoding="utf-8") == "loose\n"
    lines = result.stdout.splitlines()
    assert lines[-3] == "run closed: rejected"
    assert lines[-2].startswith(f"left the worktree {_wt(root, run_id)} -- remove it by hand: look at what is in it")
    assert lines[-1].startswith(f"kept branch run/{run_id} -- delete it with ")
    assert run_named(result.stdout, "worktree remove --force").returncode == 0
    assert not _wt(root, run_id).exists()


def test_a_handoff_outcome_removes_the_worktree_keeps_the_branch_and_names_how_to_delete_it(tmp_path):
    root, run_id, as_json = _run_ended_by(tmp_path, "change_request", "--json")

    assert as_json.returncode == 0, as_json.stderr
    payload = json.loads(as_json.stdout)
    assert (payload["result"], payload["handoff"]) == ("handoff", "plain")
    assert payload["worktree_close"] == _kept_payload(root, run_id)
    assert not _wt(root, run_id).exists() and f"run/{run_id}" in branches(root)


def test_a_handoff_outcome_prints_what_was_removed_and_kept_in_plain_text(tmp_path):
    root, run_id, result = _run_ended_by(tmp_path, "change_request")

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-3:] == [
        "run closed: handoff (handoff: plain)",
        f"removed worktree {_wt(root, run_id)}",
        f"kept branch run/{run_id} -- delete it with `{_delete_command(root, run_id)}`",
    ]


def test_a_run_without_a_worktree_that_ends_by_an_outcome_prints_what_it_always_did(tmp_path):
    root = _project(tmp_path, setup=None)
    path = ccpr_data_dir(root) / "recipes" / "with-outcome.md"
    path.write_text(path.read_text(encoding="utf-8").replace("worktree: true\n", ""), encoding="utf-8")
    run_id = _start(root, "with-outcome")["run"]
    assert run_ccpr(root, "step", "done", "investigate").returncode == 0
    assert run_ccpr(root, "outcome", "not_reproducible").returncode == 0

    plain = run_ccpr(root, "gate-manual", "--judge", "exit[0]=pass")

    assert plain.returncode == 0, plain.stderr
    assert plain.stdout.splitlines()[-1] == "run closed: rejected"
    assert "worktree" not in plain.stdout
    assert _closed(root, run_id)
    assert git(root, "branch", "--list", "run/*").strip() == ""


def test_an_abort_decision_of_a_run_without_a_worktree_prints_what_it_always_did(tmp_path):
    root = _project(tmp_path, setup=None, tests="false")
    path = ccpr_data_dir(root) / "recipes" / "with-dod.md"
    path.write_text(path.read_text(encoding="utf-8").replace("worktree: true\n", ""), encoding="utf-8")
    run_id = reach_dod(root)
    for _ in range(3):
        assert _gate(root).returncode == 1
    [decision] = json.loads(run_ccpr(root, "status", "--json").stdout)["decisions_open"]

    plain = run_ccpr(root, "decide", decision, "abort")
    assert plain.returncode == 0, plain.stderr
    assert plain.stdout.splitlines() == [f"run {run_id} closed"]


def test_an_abort_decision_names_the_remote_delete(tmp_path):
    root, run_id, decision = _aborted_run(tmp_path)
    push_with_upstream(root, run_id)
    delete = f"git push origin --delete run/{run_id}"

    as_json = run_ccpr(root, "decide", decision, "abort", "--json")

    assert as_json.returncode == 0, as_json.stderr
    assert json.loads(as_json.stdout)["worktree_close"]["delete_remote_branch"] == delete


def test_an_abort_decision_prints_the_remote_delete(tmp_path):
    root, run_id, decision = _aborted_run(tmp_path)
    push_with_upstream(root, run_id)

    result = run_ccpr(root, "decide", decision, "abort")

    assert result.returncode == 0, result.stderr
    assert (
        f"kept the remote branch of run/{run_id} -- delete it with `git push origin --delete run/{run_id}`"
        in result.stdout.splitlines()
    )


def test_an_end_outcome_names_the_remote_delete(tmp_path):
    root = _project(tmp_path, setup=None)
    run_id = _start(root, "with-outcome")["run"]
    push_with_upstream(root, run_id)
    assert run_ccpr(root, "step", "done", "investigate").returncode == 0
    assert run_ccpr(root, "outcome", "not_reproducible").returncode == 0

    result = run_ccpr(root, "gate-manual", "--judge", "exit[0]=pass", "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["worktree_close"]["delete_remote_branch"] == (
        f"git push origin --delete run/{run_id}"
    )
