"""Closing a run in a worktree through the DoD gate: merge into the integration branch, close, remove the
worktree, delete the branch; and what a failure at each step leaves."""

import json
import re
import shlex

from _cli_engine_test_helpers import ccpr_data_dir, git, run_ccpr
from _run_worktree_test_helpers import branches, commit_file, commits, land, project as _project, reach_dod
from _run_worktree_test_helpers import push_with_upstream, remote_branches, run_named, worktree_of as _wt


def _ready(tmp_path, **kwargs):
    """A run in a worktree with one commit of its own, at its definition of done."""
    root = _project(tmp_path, setup=None, **kwargs)
    run_id = reach_dod(root)
    own = commit_file(_wt(root, run_id), "feature.txt", "feature\n", "add the feature")
    return root, run_id, own


def _q(path):
    return shlex.quote(str(path))


def _gate(root, *args):
    return run_ccpr(root, "gate", "--json", *args)


def _status_of(root, run_id):
    return (root / ".ccpr-state" / "runs" / f"{run_id}.md").read_text(encoding="utf-8")


def test_a_passed_dod_merges_the_run_branch_closes_the_run_and_removes_worktree_and_branch(tmp_path):
    root, run_id, own = _ready(tmp_path)
    before = git(root, "rev-parse", "HEAD").strip()

    result = _gate(root)

    assert result.returncode == 0, result.stderr
    log = commits(root)
    assert log[0][0] == f"chore(ccpr): {run_id} close"
    merge_subject, merge_parents = log[1]
    assert merge_subject == f"Merge branch 'run/{run_id}' into main"
    assert merge_parents == [before, own]
    body = git(root, "log", "-1", "--format=%b", "HEAD~1").strip()
    assert body.splitlines() == [f"run: {run_id}"]
    assert (root / "feature.txt").read_text(encoding="utf-8") == "feature\n"
    assert "status: closed" in _status_of(root, run_id)
    assert not _wt(root, run_id).exists()
    assert f"run/{run_id}" not in branches(root)
    assert git(root, "worktree", "list", "--porcelain").count("worktree ") == 1
    closed = json.loads(result.stdout)["worktree_close"]
    assert closed == {
        "branch": f"run/{run_id}",
        "worktree": str(_wt(root, run_id)),
        "integration_branch": "main",
        "merge_commit": git(root, "rev-parse", "HEAD~1").strip(),
        "worktree_removed": True,
        "branch_deleted": True,
        "left": [],
    }


def test_the_merge_commit_of_a_run_with_a_work_item_carries_both_trailer_lines(tmp_path):
    root = _project(tmp_path, setup=None)
    item = json.loads(
        run_ccpr(root, "item", "add", "--title", "build it", "--type", "task", "--priority", "medium", "--json").stdout
    )["fields"]["id"]
    run_id = json.loads(run_ccpr(root, "runs", "start", "with-dod", "--work-item", item, "--json").stdout)["run"]
    run_ccpr(root, "step", "done", "write-retro")
    run_ccpr(root, "gate-manual", "--judge", "exit[0]=pass")
    commit_file(_wt(root, run_id), "feature.txt", "feature\n")

    result = _gate(root)

    assert result.returncode == 0, result.stderr
    assert git(root, "log", "--merges", "-1", "--format=%b").strip().splitlines() == [
        f"run: {run_id}",
        f"work-item: {item}",
    ]


def test_the_plain_output_of_a_close_names_what_was_merged_removed_and_deleted(tmp_path):
    root, run_id, _own = _ready(tmp_path)

    result = run_ccpr(root, "gate")

    assert result.returncode == 0, result.stderr
    merge = git(root, "rev-parse", "HEAD~1").strip()
    lines = result.stdout.splitlines()
    assert lines[-4:] == [
        "run closed: done",
        f"merged run/{run_id} into main ({merge})",
        f"removed worktree {_wt(root, run_id)}",
        f"deleted branch run/{run_id}",
    ]


def test_a_run_branch_without_commits_of_its_own_closes_with_nothing_to_merge(tmp_path):
    root = _project(tmp_path, setup=None)
    run_id = reach_dod(root)
    heads = commits(root)

    result = _gate(root)

    assert result.returncode == 0, result.stderr
    assert [subject for subject, _ in commits(root)][1:] == [subject for subject, _ in heads]
    closed = json.loads(result.stdout)["worktree_close"]
    assert (closed["merge_commit"], closed["worktree_removed"], closed["branch_deleted"]) == (None, True, True)
    assert f"run/{run_id}" not in branches(root)


def test_a_failed_dod_merges_and_removes_nothing(tmp_path):
    root = _project(tmp_path, setup=None, tests="false")
    run_id = reach_dod(root)
    commit_file(_wt(root, run_id), "feature.txt", "feature\n")
    main = git(root, "rev-parse", "HEAD").strip()

    result = _gate(root)

    assert result.returncode == 1
    assert "worktree_close" not in json.loads(result.stdout)
    assert git(root, "log", "--format=%s", "-1").startswith(f"chore(ccpr): {run_id} gate-fail")
    assert git(root, "rev-parse", "HEAD~1").strip() == main
    assert _wt(root, run_id).is_dir() and f"run/{run_id}" in branches(root)


def test_a_dod_whose_integration_branch_moved_after_the_landing_fails_naming_the_way_out_and_lands_after_it(tmp_path):
    root, run_id, own = _ready(tmp_path)
    assert land(root).returncode == 0
    moved = commit_file(root, "other.txt", "other\n", "moved on main")

    failed = _gate(root)

    assert failed.returncode == 1
    landed = next(c for c in json.loads(failed.stdout)["criteria"] if c["id"] == "landed")
    assert landed["status"] == "fail"
    assert "run `ccpr runs land`, then the gate again" in landed["detail"]
    assert _wt(root, run_id).is_dir()  # nothing merged, nothing removed
    assert land(root).returncode == 0  # the way out, as named
    passed = _gate(root)
    assert passed.returncode == 0, passed.stderr
    assert (root / "other.txt").read_text(encoding="utf-8") == "other\n"
    assert (root / "feature.txt").read_text(encoding="utf-8") == "feature\n"
    merge_parents = commits(root)[1][1]
    assert git(root, "rev-parse", f"{merge_parents[1]}^1").strip() == own
    assert moved in git(root, "log", "--format=%H", merge_parents[1]).split()


def test_a_merge_that_fails_leaves_the_run_open_with_no_close_commit_and_the_gate_works_again_after_the_fix(tmp_path):
    root = _project(tmp_path, setup=None)
    run_id = reach_dod(root)
    commit_file(_wt(root, run_id), "shared.txt", "run side\n")
    (root / "shared.txt").write_text("edited and not committed\n", encoding="utf-8")
    head = git(root, "rev-parse", "HEAD").strip()
    state_before = _status_of(root, run_id)

    failed = run_ccpr(root, "gate")

    assert failed.returncode == 1
    assert f"run {run_id} stays open: merging run/{run_id} into main failed" in failed.stderr
    assert "nothing was merged" in failed.stderr
    assert "fix the cause, then run `ccpr gate` again" in failed.stderr
    assert git(root, "rev-parse", "HEAD").strip() == head  # no merge commit, no close commit, no gate-fail
    assert _status_of(root, run_id) == state_before
    assert _wt(root, run_id).is_dir() and f"run/{run_id}" in branches(root)
    assert (root / "shared.txt").read_text(encoding="utf-8") == "edited and not committed\n"  # untouched

    (root / "shared.txt").unlink()  # the fix
    again = run_ccpr(root, "gate", "--json")

    assert again.returncode == 0, again.stderr
    assert "status: closed" in _status_of(root, run_id)
    assert (root / "shared.txt").read_text(encoding="utf-8") == "run side\n"


def test_an_unusable_tracker_is_found_before_the_merge_so_nothing_is_merged_and_the_run_stays_open(tmp_path):
    root = _project(tmp_path, setup=None)
    item = json.loads(
        run_ccpr(root, "item", "add", "--title", "build it", "--type", "task", "--priority", "medium", "--json").stdout
    )["fields"]["id"]
    run_id = json.loads(run_ccpr(root, "runs", "start", "with-dod", "--work-item", item, "--json").stdout)["run"]
    run_ccpr(root, "step", "done", "write-retro")
    run_ccpr(root, "gate-manual", "--judge", "exit[0]=pass")
    commit_file(_wt(root, run_id), "feature.txt", "feature\n")
    item_file = next((root / ".ccpr-state" / "workitems").glob(f"{item}*"))
    item_file.write_text("---\n: [not a valid item\n---\n", encoding="utf-8")
    head = git(root, "rev-parse", "HEAD").strip()
    state_before = _status_of(root, run_id)

    failed = run_ccpr(root, "gate")

    assert failed.returncode == 1
    assert "the work-item tracker is not reachable/usable" in failed.stderr
    assert git(root, "rev-parse", "HEAD").strip() == head  # no merge commit, no close commit, no gate-fail
    assert git(root, "log", "--merges", "--format=%H").strip() == ""
    assert _status_of(root, run_id) == state_before
    assert _wt(root, run_id).is_dir() and f"run/{run_id}" in branches(root)


AGENT_MEMORY_FILE = ".claude/agent-memory/senior-developer/MEMORY.md"


def _leave_agent_memory(worktree):
    """The one kind of uncommitted file the `landed` criterion lets through, and `git worktree remove` keeps."""
    path = worktree / AGENT_MEMORY_FILE
    path.parent.mkdir(parents=True)
    path.write_text("loose\n", encoding="utf-8")


def test_a_worktree_with_uncommitted_files_stays_and_is_named_while_the_merge_and_the_close_stand(tmp_path):
    root, run_id, own = _ready(tmp_path)
    _leave_agent_memory(_wt(root, run_id))

    result = _gate(root)

    assert result.returncode == 0, result.stderr
    assert "status: closed" in _status_of(root, run_id)
    assert commits(root)[1][1][1] == own  # the merge stands
    closed = json.loads(result.stdout)["worktree_close"]
    assert (closed["worktree_removed"], closed["branch_deleted"]) == (False, False)
    assert [item["what"] for item in closed["left"]] == [f"the worktree {_wt(root, run_id)}", f"branch run/{run_id}"]
    assert (_wt(root, run_id) / AGENT_MEMORY_FILE).read_text(encoding="utf-8") == "loose\n"
    assert f"run/{run_id}" in branches(root)


def test_the_way_out_of_a_left_worktree_works_through_the_cli_from_the_output_text(tmp_path):
    root, run_id, _own = _ready(tmp_path)
    _leave_agent_memory(_wt(root, run_id))
    plain = run_ccpr(root, "gate").stdout
    assert f"left the worktree {_wt(root, run_id)} -- remove it by hand: look at what is in it" in plain
    assert (
        f"left branch run/{run_id} -- remove it by hand: `git -C {_q(root)} branch -D run/{run_id}`, once the worktree is gone"
        in plain
    )

    assert run_named(plain, "worktree remove --force").returncode == 0
    assert run_named(plain, "branch -D").returncode == 0

    assert not _wt(root, run_id).exists()
    assert f"run/{run_id}" not in branches(root)


def test_a_branch_that_cannot_be_deleted_is_named_after_the_worktree_went(tmp_path):
    root, run_id, _own = _ready(tmp_path)
    git_dir = git(root, "rev-parse", "--git-common-dir").strip()
    lock = (root / git_dir / "refs" / "heads" / "run" / f"{run_id}.lock").resolve()
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text("", encoding="utf-8")  # git cannot lock the ref it is to delete

    result = _gate(root)

    assert result.returncode == 0, result.stderr
    closed = json.loads(result.stdout)["worktree_close"]
    assert (closed["worktree_removed"], closed["branch_deleted"]) == (True, False)
    assert [item["what"] for item in closed["left"]] == [f"branch run/{run_id}"]
    assert closed["merge_commit"] in closed["left"][0]["how"]
    assert not _wt(root, run_id).exists()
    lock.unlink()
    assert run_named("\n".join(item["how"] for item in closed["left"]), "branch -D").returncode == 0
    assert f"run/{run_id}" not in branches(root)


def test_the_json_of_a_gate_of_a_run_without_a_worktree_has_no_worktree_close_key(tmp_path):
    root = _project(tmp_path, setup=None)
    run_ccpr(root, "runs", "start", "bugfix")
    for step in ("investigate", "implement", "code-review", "write-retro"):
        run_ccpr(root, "step", "done", step)
        if step == "investigate":
            run_ccpr(root, "outcome", "bug")
        run_ccpr(root, "gate-manual", "--judge", "exit[0]=pass")

    result = _gate(root)
    plain = json.loads(result.stdout)

    assert result.returncode == 0, result.stderr
    assert plain["closed"] is True and "worktree_close" not in plain


def _failing_dod_until_a_decision(root, run_id):
    commit_file(_wt(root, run_id), "feature.txt", "feature\n")
    for _ in range(3):
        assert _gate(root).returncode == 1
    added = run_ccpr(root, "item", "add", "--title", "follow up", "--type", "task", "--priority", "medium", "--json")
    [decision] = json.loads(run_ccpr(root, "status", "--json").stdout)["decisions_open"]
    return decision, json.loads(added.stdout)["fields"]["id"]


def test_pass_with_conditions_on_the_dod_merges_closes_and_cleans_up_like_a_pass(tmp_path):
    root = _project(tmp_path, setup=None, tests="false")
    run_id = reach_dod(root)
    decision, item = _failing_dod_until_a_decision(root, run_id)

    result = run_ccpr(root, "decide", decision, "pass-with-conditions", "--item", item, "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["closed"] is True
    merge = git(root, "rev-parse", "HEAD~1").strip()
    assert payload["worktree_close"]["merge_commit"] == merge
    assert (payload["worktree_close"]["worktree_removed"], payload["worktree_close"]["branch_deleted"]) == (True, True)
    assert commits(root)[1][0] == f"Merge branch 'run/{run_id}' into main"
    assert git(root, "log", "-1", "--format=%s", f"{merge}^1").strip() == f"chore(ccpr): {run_id} gate-decision"
    assert git(root, "log", "-1", "--format=%s", f"{merge}^2").strip() == "add a file"
    assert not _wt(root, run_id).exists() and f"run/{run_id}" not in branches(root)
    assert "status: closed" in _status_of(root, run_id)


def test_pass_with_conditions_prints_what_was_merged_removed_and_deleted_in_plain_text(tmp_path):
    root = _project(tmp_path, setup=None, tests="false")
    run_id = reach_dod(root)
    decision, item = _failing_dod_until_a_decision(root, run_id)

    result = run_ccpr(root, "decide", decision, "pass-with-conditions", "--item", item)

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        f"run {run_id} closed",
        f"merged run/{run_id} into main ({git(root, 'rev-parse', 'HEAD~1').strip()})",
        f"removed worktree {_wt(root, run_id)}",
        f"deleted branch run/{run_id}",
    ]


def test_pass_with_conditions_whose_merge_fails_keeps_the_run_open_and_says_how_to_go_on(tmp_path):
    root = _project(tmp_path, setup=None, tests="false")
    run_id = reach_dod(root)
    decision, item = _failing_dod_until_a_decision(root, run_id)
    (root / "feature.txt").write_text("in the way\n", encoding="utf-8")  # untracked, and the run adds it
    head = git(root, "rev-parse", "HEAD").strip()

    result = run_ccpr(root, "decide", decision, "pass-with-conditions", "--item", item)

    assert result.returncode == 1
    assert "was recorded" in result.stderr and "but closing the run failed" in result.stderr
    assert f"run {run_id} stays open: merging run/{run_id} into main failed" in result.stderr
    assert "retry with an ordinary gate call" in result.stderr
    assert "status: open" in _status_of(root, run_id)
    assert _wt(root, run_id).is_dir() and f"run/{run_id}" in branches(root)
    assert git(root, "log", "--format=%s", f"{head}..HEAD").splitlines() == [f"chore(ccpr): {run_id} gate-decision"]


def test_the_way_out_of_a_pass_with_conditions_whose_merge_failed_works_through_the_cli_from_the_message_text(
    tmp_path,
):
    root = _project(tmp_path, setup=None, tests="false")
    run_id = reach_dod(root)
    decision, item = _failing_dod_until_a_decision(root, run_id)
    (root / "feature.txt").write_text("in the way\n", encoding="utf-8")  # untracked, and the run adds it
    failed = run_ccpr(root, "decide", decision, "pass-with-conditions", "--item", item)
    assert failed.returncode == 1
    assert f"(work item(s) ['{item}'] linked)" in failed.stderr
    assert "retry with an ordinary gate call once the problem is fixed" in failed.stderr
    assert "link the item(s) above with --item if a new gate decision opens in the meantime" in failed.stderr

    (root / "feature.txt").unlink()  # fix the cause
    retried = run_ccpr(root, "gate", "--json")  # the ordinary gate call; the waived criterion still fails
    assert retried.returncode == 1
    [new_decision] = json.loads(run_ccpr(root, "status", "--json").stdout)["decisions_open"]
    assert new_decision != decision
    linked = re.search(r"work item\(s\) \['([^']+)'\]", failed.stderr).group(1)  # "the item(s) above"
    closed = run_ccpr(root, "decide", new_decision, "pass-with-conditions", "--item", linked)

    assert closed.returncode == 0, closed.stderr
    assert "status: closed" in _status_of(root, run_id)
    assert commits(root)[1][0] == f"Merge branch 'run/{run_id}' into main"
    assert (root / "feature.txt").read_text(encoding="utf-8") == "feature\n"
    assert not _wt(root, run_id).exists() and f"run/{run_id}" not in branches(root)


def _hook(root, name, script):
    path = root / ".git" / "hooks" / name
    path.write_text("#!/bin/sh\n" + script, encoding="utf-8")
    path.chmod(0o755)


def test_a_close_commit_that_fails_after_the_merge_keeps_the_merge_and_the_gate_closes_the_run_on_the_next_call(
    tmp_path,
):
    root, run_id, own = _ready(tmp_path)
    _hook(root, "pre-commit", f'[ -e "{root}/block" ] && echo "commit blocked" >&2 && exit 1\nexit 0\n')
    (root / "block").write_text("", encoding="utf-8")

    failed = run_ccpr(root, "gate")

    assert failed.returncode == 1
    assert (
        f"run {run_id} is merged into main (" in failed.stderr and ") but not closed; the merge stays" in failed.stderr
    )
    assert "fix the cause, then run `ccpr gate` again" in failed.stderr
    assert commits(root)[0][0] == f"Merge branch 'run/{run_id}' into main"
    assert "status: open" in _status_of(root, run_id)
    assert _wt(root, run_id).is_dir() and f"run/{run_id}" in branches(root)

    (root / "block").unlink()  # the fix
    again = run_ccpr(root, "gate", "--json")

    assert again.returncode == 0, again.stderr
    assert [s for s, _p in commits(root)].count(f"Merge branch 'run/{run_id}' into main") == 1  # merged once
    assert "status: closed" in _status_of(root, run_id)
    assert not _wt(root, run_id).exists() and f"run/{run_id}" not in branches(root)
    assert json.loads(again.stdout)["worktree_close"]["merge_commit"] is None


def test_a_failed_tracker_mirror_still_cleans_up_the_worktree_and_names_what_was_done(tmp_path, monkeypatch, capsys):
    from ccpr import cli
    from ccpr.engine import runs as runs_mod

    from _cli_engine_test_helpers import use_copy_data

    root = _project(tmp_path, setup=None)
    item = json.loads(
        run_ccpr(root, "item", "add", "--title", "build it", "--type", "task", "--priority", "medium", "--json").stdout
    )["fields"]["id"]
    run_id = json.loads(run_ccpr(root, "runs", "start", "with-dod", "--work-item", item, "--json").stdout)["run"]
    run_ccpr(root, "step", "done", "write-retro")
    run_ccpr(root, "gate-manual", "--judge", "exit[0]=pass")
    commit_file(_wt(root, run_id), "feature.txt", "feature\n")
    use_copy_data(monkeypatch, root)

    def tracker_is_down(provider, run_state, mirror, *_way_out):
        raise runs_mod.WorkItemMirrorError("tracker is down")

    monkeypatch.setattr(runs_mod, "_mirror_close", tracker_is_down)

    code = cli.main(["gate", "--project", str(root)])

    err = capsys.readouterr().err
    merge = git(root, "log", "--merges", "-1", "--format=%H").strip()
    assert code == 1
    assert "tracker is down. Its branch and worktree: " in err
    assert (
        f"merged run/{run_id} into main ({merge}); removed worktree {_wt(root, run_id)}; deleted branch run/{run_id}"
        in err
    )
    assert not _wt(root, run_id).exists() and f"run/{run_id}" not in branches(root)
    assert "status: closed" in _status_of(root, run_id)


def test_ignored_files_in_the_worktree_do_not_keep_it_from_being_removed(tmp_path):
    root = _project(tmp_path, setup=None)
    commit_file(root, ".gitignore", "ignored.txt\n")
    run_id = reach_dod(root)
    (_wt(root, run_id) / "ignored.txt").write_text("setup output\n", encoding="utf-8")

    result = _gate(root)

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["worktree_close"]["worktree_removed"] is True
    assert not _wt(root, run_id).exists()


PLAIN_DOD_RECIPE = """\
---
id: plain-dod
version: 1
title: Without a worktree, with a definition of done
summary: A recipe without a worktree whose definition of done runs the tests.
work_item:
  mode: optional
phases:
  - use: retro
dod:
  - type: command
    run: tests
---
# Without a worktree, with a definition of done
"""


def _plain_at_dod(tmp_path):
    """A run without a worktree at its definition of done."""
    root = _project(tmp_path, setup=None)
    (ccpr_data_dir(root) / "recipes" / "plain-dod.md").write_text(PLAIN_DOD_RECIPE, encoding="utf-8")
    item = json.loads(
        run_ccpr(root, "item", "add", "--title", "build it", "--type", "task", "--priority", "medium", "--json").stdout
    )["fields"]["id"]
    out = run_ccpr(root, "runs", "start", "plain-dod", "--work-item", item, "--json")
    run_id = json.loads(out.stdout)["run"]
    assert run_ccpr(root, "step", "done", "write-retro").returncode == 0
    assert run_ccpr(root, "gate-manual", "--judge", "exit[0]=pass").returncode == 0
    return root, run_id


def test_a_close_that_fails_for_a_run_without_a_worktree_raises_its_own_error_unwrapped(tmp_path):
    root, run_id = _plain_at_dod(tmp_path)
    _hook(root, "pre-commit", 'echo "commit blocked" >&2\nexit 1\n')

    failed = run_ccpr(root, "gate")

    assert failed.returncode == 1
    assert "commit blocked" in failed.stderr
    assert "merged into" not in failed.stderr and "Traceback" not in failed.stderr
    assert "status: open" in _status_of(root, run_id)


def test_a_close_that_fails_for_a_run_with_nothing_to_merge_raises_its_own_error_unwrapped(tmp_path):
    root = _project(tmp_path, setup=None)
    run_id = reach_dod(root)
    _hook(root, "pre-commit", 'echo "commit blocked" >&2\nexit 1\n')

    failed = run_ccpr(root, "gate")

    assert failed.returncode == 1
    assert "commit blocked" in failed.stderr
    assert "merged into" not in failed.stderr and "but not closed" not in failed.stderr
    assert "status: open" in _status_of(root, run_id)


def test_an_os_error_while_closing_after_the_merge_keeps_the_merge_and_names_how_to_go_on(
    tmp_path, monkeypatch, capsys
):
    from ccpr import cli
    from ccpr.engine import runs as runs_mod

    from _cli_engine_test_helpers import use_copy_data

    root, run_id, _own = _ready(tmp_path)
    use_copy_data(monkeypatch, root)

    def disk_full(*args, **kwargs):
        raise OSError("disk is full")

    monkeypatch.setattr(runs_mod, "close", disk_full)

    code = cli.main(["gate", "--project", str(root)])

    err = capsys.readouterr().err
    assert code == 1
    assert "disk is full -- run " + run_id + " is merged into main (" in err
    assert ") but not closed; the merge stays: fix the cause, then run `ccpr gate` again" in err
    assert commits(root)[0][0] == f"Merge branch 'run/{run_id}' into main"


def test_a_failed_tracker_mirror_of_a_run_without_a_worktree_raises_the_mirror_error_alone(
    tmp_path, monkeypatch, capsys
):
    from ccpr import cli
    from ccpr.engine import runs as runs_mod

    from _cli_engine_test_helpers import use_copy_data

    root, _run_id = _plain_at_dod(tmp_path)
    use_copy_data(monkeypatch, root)

    def tracker_is_down(provider, run_state, mirror, *_way_out):
        raise runs_mod.WorkItemMirrorError("tracker is down")

    monkeypatch.setattr(runs_mod, "_mirror_close", tracker_is_down)

    code = cli.main(["gate", "--project", str(root)])

    err = capsys.readouterr().err
    assert code == 1
    assert "tracker is down" in err
    assert "Its branch and worktree" not in err and "Traceback" not in err


def test_the_way_out_of_a_merge_conflict_at_close_works_through_the_cli_from_the_message_text(
    tmp_path, monkeypatch, capsys
):
    from ccpr import cli
    from ccpr.engine import landing

    from _cli_engine_test_helpers import use_copy_data
    from _run_worktree_test_helpers import way_out_commands

    root = _project(tmp_path, setup=None)
    run_id = reach_dod(root)
    commit_file(_wt(root, run_id), "shared.txt", "run side\n")
    commit_file(root, "shared.txt", "main side\n")  # the race `landed` cannot see: moved after its check
    with monkeypatch.context() as patched:
        use_copy_data(patched, root)
        patched.setattr(landing, "not_landed_reason", lambda project_root, run_state: None)
        code = cli.main(["gate", "--project", str(root)])

    err = capsys.readouterr().err
    assert code == 1 and "conflicts in shared.txt" in err
    land_command, gate_command = [c for c in way_out_commands(err) if c.startswith("ccpr ")]
    assert (land_command, gate_command) == ("ccpr runs land", "ccpr gate")
    conflicted = run_ccpr(root, *land_command.split()[1:])
    assert conflicted.returncode == 1
    (_wt(root, run_id) / "shared.txt").write_text("resolved\n", encoding="utf-8")
    assert run_named(conflicted.stderr, " add ", files="shared.txt").returncode == 0
    assert run_named(conflicted.stderr, "commit --no-edit").returncode == 0
    assert run_ccpr(root, *land_command.split()[1:]).returncode == 0

    closed = run_ccpr(root, *gate_command.split()[1:])

    assert closed.returncode == 0, closed.stderr
    assert (root / "shared.txt").read_text(encoding="utf-8") == "resolved\n"
    assert "status: closed" in _status_of(root, run_id)


def test_dod_close_output_and_json_name_remote_delete(tmp_path, monkeypatch):
    root, run_id, _own = _ready(tmp_path)
    bare = push_with_upstream(root, run_id)
    delete = f"git push origin --delete run/{run_id}"

    as_json = _gate(root)

    assert as_json.returncode == 0, as_json.stderr
    assert json.loads(as_json.stdout)["worktree_close"]["delete_remote_branch"] == delete
    assert f"run/{run_id}" not in branches(root)  # the local branch is gone: the upstream was read before
    monkeypatch.chdir(root)
    assert run_named(f"`{delete}`", "git push origin --delete").returncode == 0
    assert f"run/{run_id}" not in remote_branches(bare)


def test_dod_close_text_names_remote_delete(tmp_path):
    root, run_id, _own = _ready(tmp_path)
    push_with_upstream(root, run_id)

    result = run_ccpr(root, "gate")

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == (
        f"kept the remote branch of run/{run_id} -- delete it with `git push origin --delete run/{run_id}`"
    )


def test_pass_with_conditions_close_names_remote_delete(tmp_path):
    root = _project(tmp_path, setup=None, tests="false")
    run_id = reach_dod(root)
    decision, item = _failing_dod_until_a_decision(root, run_id)
    push_with_upstream(root, run_id)

    result = run_ccpr(root, "decide", decision, "pass-with-conditions", "--item", item, "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["worktree_close"]["delete_remote_branch"] == (
        f"git push origin --delete run/{run_id}"
    )
