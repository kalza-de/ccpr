"""`ccpr runs abandon <run> --reason <text>` (IC-124): ends a run without
completing it, and is the way out of a run file that no longer loads.
"""

import json
import os
import re

import pytest

from _cli_engine_test_helpers import git, make_project, run_ccpr
from ccpr.engine import runs
from ccpr.engine.integrity import UnverifiedRunCommitWarning

SESSION = "abandon-test-session"


def _env():
    return dict(os.environ, CCPR_SESSION_ID=SESSION)


def _start(project_root, *extra):
    started = run_ccpr(project_root, "runs", "start", "bugfix", *extra, "--json", env=_env())
    assert started.returncode == 0, started.stderr
    return json.loads(started.stdout)["run"]


def _file(run_id):
    return f".ccpr-state/runs/{run_id}.md"


def _abandon(project_root, run_id, reason="changed my mind"):
    return run_ccpr(project_root, "runs", "abandon", run_id, "--reason", reason, env=_env())


def _binding_files(project_root):
    directory = project_root / ".git" / "ccpr" / "sessions"
    return [p for p in directory.iterdir()] if directory.is_dir() else []


def _item(project_root):
    added = run_ccpr(project_root, "item", "add", "--title", "t", "--type", "task", "--priority", "medium", "--json")
    return json.loads(added.stdout)["fields"]["id"]


def _commit_run_file(project_root, run_id, text):
    (project_root / _file(run_id)).write_text(text, encoding="utf-8")
    git(project_root, "add", "--", _file(run_id))
    git(project_root, "commit", "-q", "-m", "hand edit", "--", _file(run_id))


def test_an_open_run_is_closed_in_one_commit_with_the_reason_the_item_goes_back_to_open_and_the_binding_goes(tmp_path):
    project_root = make_project(tmp_path)
    item = _item(project_root)
    run_id = _start(project_root, "--work-item", item)
    assert _binding_files(project_root)
    commits = int(git(project_root, "rev-list", "--count", "HEAD", "--", _file(run_id)))

    result = _abandon(project_root, run_id, "wrong recipe")

    assert result.returncode == 0, result.stderr
    assert int(git(project_root, "rev-list", "--count", "HEAD", "--", _file(run_id))) == commits + 1
    body = git(project_root, "log", "-1", "--format=%B", "--", _file(run_id))
    assert f"chore(ccpr): {run_id} abandon" in body
    assert "reason: wrong recipe" in body
    assert f"work-item: {item}" in body
    assert "mirror: open" in body
    assert runs.load_run(project_root, run_id).status == "closed"
    shown = json.loads(run_ccpr(project_root, "item", "show", item, "--json").stdout)
    assert shown["fields"]["state"] == "open"
    assert _binding_files(project_root) == []
    assert git(project_root, "status", "--porcelain", "--", ".ccpr-state/runs") == ""
    assert run_ccpr(project_root, "runs").stdout.strip() == "no open runs"


def test_an_already_closed_run_is_refused(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    assert _abandon(project_root, run_id).returncode == 0
    commits = git(project_root, "rev-list", "--count", "HEAD")

    again = _abandon(project_root, run_id)

    assert again.returncode != 0
    assert "already closed" in again.stderr
    assert git(project_root, "rev-list", "--count", "HEAD") == commits


def test_a_reason_is_required_and_not_blank(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)

    assert run_ccpr(project_root, "runs", "abandon", run_id).returncode != 0
    blank = _abandon(project_root, run_id, "   ")

    assert blank.returncode != 0
    assert runs.load_run(project_root, run_id).status == "open"


def test_a_run_file_in_an_old_format_is_deleted_in_one_commit_with_the_reason_and_the_binding_goes(tmp_path):
    project_root = make_project(tmp_path)
    item = _item(project_root)
    run_id = _start(project_root, "--work-item", item)
    path = project_root / _file(run_id)
    _commit_run_file(
        project_root, run_id, path.read_text().replace("gate_attempts: 0", "gate_attempts: 0\nlegacy_field: 1")
    )
    assert run_ccpr(project_root, "status", "--run", run_id).returncode != 0
    commits = int(git(project_root, "rev-list", "--count", "HEAD"))

    result = _abandon(project_root, run_id, "format is gone")

    assert result.returncode == 0, result.stderr
    assert not path.exists()
    assert int(git(project_root, "rev-list", "--count", "HEAD")) == commits + 1
    body = git(project_root, "log", "-1", "--format=%B")
    assert f"chore(ccpr): {run_id} abandon" in body
    assert "reason: format is gone" in body
    assert git(project_root, "status", "--porcelain", "--", ".ccpr-state/runs") == ""
    assert _binding_files(project_root) == []
    assert f"ccpr item set {item} --state open" in result.stdout + result.stderr


def test_a_run_file_with_conflict_markers_is_deleted(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    path = project_root / _file(run_id)
    _commit_run_file(project_root, run_id, f"<<<<<<< ours\n{path.read_text()}=======\nx\n>>>>>>> theirs\n")

    result = _abandon(project_root, run_id)

    assert result.returncode == 0, result.stderr
    assert not path.exists()
    assert git(project_root, "status", "--porcelain", "--", ".ccpr-state/runs") == ""


def test_an_untracked_run_file_is_removed_without_a_commit(tmp_path):
    project_root = make_project(tmp_path)
    (project_root / ".ccpr-state" / "runs").mkdir(parents=True)
    run_id = "bugfix-abcd"
    (project_root / _file(run_id)).write_text("garbage\n")
    commits = git(project_root, "rev-list", "--count", "HEAD")

    result = _abandon(project_root, run_id)

    assert result.returncode == 0, result.stderr
    assert not (project_root / _file(run_id)).exists()
    assert git(project_root, "rev-list", "--count", "HEAD") == commits


def test_a_missing_run_file_and_an_invalid_run_id_are_refused_without_touching_anything(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    victim = project_root / "ccpr.config.yml"
    before = git(project_root, "rev-list", "--count", "HEAD")

    missing = _abandon(project_root, "bugfix-ffff")
    traversal = _abandon(project_root, "../../ccpr.config")

    assert missing.returncode != 0 and traversal.returncode != 0
    assert victim.exists()
    assert (project_root / _file(run_id)).exists()
    assert git(project_root, "rev-list", "--count", "HEAD") == before


def test_a_failing_commit_of_the_deletion_puts_the_file_back(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    path = project_root / _file(run_id)
    path.write_text(path.read_text().replace("gate_attempts: 0", "gate_attempts: 2"))
    dirty = path.read_bytes()
    hook = project_root / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)

    result = _abandon(project_root, run_id)

    assert result.returncode != 0
    assert path.read_bytes() == dirty


def test_every_refusal_of_a_run_file_that_cannot_be_loaded_names_abandon_as_a_way_out(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    path = project_root / _file(run_id)
    way_out = f"ccpr runs abandon {run_id} --reason"
    original = path.read_text()

    path.write_text(f"<<<<<<< a\n{original}=======\nb\n>>>>>>> c\n")
    with pytest.raises(runs.RunFileError) as conflicted:
        runs.load_run(project_root, run_id)

    git(project_root, "checkout", "--", _file(run_id))
    _commit_run_file(project_root, run_id, original.replace("gate_attempts: 0", "gate_attempts: 0\nlegacy_field: 1"))
    with pytest.warns(UnverifiedRunCommitWarning, match="last committed with subject 'hand edit'"):
        with pytest.raises(runs.RunFileError) as invalid:
            runs.load_run(project_root, run_id)

    for error in (conflicted, invalid):
        assert way_out in str(error.value)


def test_a_staged_but_never_committed_run_file_leaves_no_index_entry_behind(tmp_path):
    project_root = make_project(tmp_path)
    (project_root / ".ccpr-state" / "runs").mkdir(parents=True)
    run_id = "bugfix-abcd"
    (project_root / _file(run_id)).write_text("garbage\n")
    git(project_root, "add", "--", _file(run_id))

    result = _abandon(project_root, run_id)

    assert result.returncode == 0, result.stderr
    assert git(project_root, "status", "--short", "--", ".ccpr-state") == ""


def test_a_run_file_deleted_by_hand_but_still_in_head_is_abandoned_with_a_deletion_commit(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    (project_root / _file(run_id)).unlink()

    result = _abandon(project_root, run_id, "gone")

    assert result.returncode == 0, result.stderr
    assert git(project_root, "status", "--short", "--", ".ccpr-state") == ""
    assert git(project_root, "ls-tree", "HEAD", "--", _file(run_id)) == ""
    assert "reason: gone" in git(project_root, "log", "-1", "--format=%B")
    assert _binding_files(project_root) == []


def _start_a_sprint_by_hand(project_root, run_id, name="Sprint 1"):
    """What `sprint start` leaves: the sprint branch checked out, the run file there naming sprint and base."""
    base = git(project_root, "branch", "--show-current").strip()
    git(project_root, "checkout", "-q", "-b", f"sprint/{name.replace(' ', '-')}")
    runs.update(project_root, run_id, "sprint", f"sprint: {name}", sprint=name, sprint_base=base)
    return base


def test_abandon_on_the_sprint_branch_says_it_closed_the_run_on_the_base_too_and_kept_the_branch(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    base = _start_a_sprint_by_hand(project_root, run_id)

    result = _abandon(project_root, run_id)

    assert result.returncode == 0, result.stderr
    assert f"abandoned {run_id}\n" in result.stdout
    assert (
        f"the run is closed on sprint/Sprint-1 and on '{base}', which is checked out now; "
        "sprint/Sprint-1 is kept, deleting it is up to you"
    ) in result.stdout
    assert git(project_root, "branch", "--show-current").strip() == base


def test_abandon_json_on_the_sprint_branch_names_the_second_close(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    base = _start_a_sprint_by_hand(project_root, run_id)

    result = run_ccpr(project_root, "runs", "abandon", run_id, "--reason", "x", "--json", env=_env())

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["run"] == run_id and payload["closed"] is True
    assert payload["sprint_close"] == {
        "branch": "sprint/Sprint-1",
        "base": base,
        "branch_kept": True,
        "base_skipped": None,
    }
    assert payload["sprint_branches_open"] == []


def test_abandon_on_the_sprint_branch_says_when_the_base_copy_was_left_alone(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    base = _start_a_sprint_by_hand(project_root, run_id)
    git(project_root, "checkout", "-q", base)
    runs.update(project_root, run_id, "closed-by-hand", status="closed")
    git(project_root, "checkout", "-q", "sprint/Sprint-1")

    text = _abandon(project_root, run_id)
    assert text.returncode == 0, text.stderr
    assert (
        f"the run is closed on sprint/Sprint-1; '{base}' is checked out now and left alone: "
        "its copy of the run file is already closed; sprint/Sprint-1 is kept, deleting it is up to you"
    ) in text.stdout


def test_abandon_json_says_why_the_base_copy_was_left_alone(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    base = _start_a_sprint_by_hand(project_root, run_id)
    git(project_root, "checkout", "-q", base)
    git(project_root, "rm", "-q", _file(run_id))
    git(project_root, "commit", "-q", "-m", "drop the run file")
    git(project_root, "checkout", "-q", "sprint/Sprint-1")

    result = run_ccpr(project_root, "runs", "abandon", run_id, "--reason", "x", "--json", env=_env())

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["sprint_close"]["base_skipped"] == "it has no run file for this run"


def test_abandon_on_the_base_names_the_sprint_branch_that_still_shows_the_run_open(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    base = _start_a_sprint_by_hand(project_root, run_id)
    git(project_root, "checkout", "-q", base)

    result = _abandon(project_root, run_id)

    assert result.returncode == 0, result.stderr
    assert f"abandoned {run_id}\n" in result.stdout
    assert (
        f"the sprint branch sprint/Sprint-1 still shows run {run_id} as open -- the run is closed on this "
        "branch, so sprint/Sprint-1 can be deleted"
    ) in result.stdout


def test_abandon_json_on_the_base_names_the_sprint_branches_that_still_show_the_run_open(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    base = _start_a_sprint_by_hand(project_root, run_id)
    git(project_root, "branch", "sprint/Sprint-2")
    git(project_root, "checkout", "-q", base)

    result = run_ccpr(project_root, "runs", "abandon", run_id, "--reason", "x", "--json", env=_env())

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["sprint_branches_open"] == ["sprint/Sprint-1", "sprint/Sprint-2"]
    assert payload["sprint_close"] is None


def test_abandon_on_the_base_names_every_sprint_branch_that_still_shows_the_run_open(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    base = _start_a_sprint_by_hand(project_root, run_id)
    git(project_root, "branch", "sprint/Sprint-2")
    git(project_root, "checkout", "-q", base)

    result = _abandon(project_root, run_id)

    assert result.returncode == 0, result.stderr
    assert (
        f"the sprint branches sprint/Sprint-1, sprint/Sprint-2 still show run {run_id} as open -- the run is "
        "closed on this branch, so they can be deleted"
    ) in result.stdout


def _abandon_in_process_with_unreadable_sprint_branches(project_root, monkeypatch, run_id, *extra):
    from ccpr.commands import runs_cmd
    from ccpr.errors import EngineError
    from _cli_engine_test_helpers import use_copy_data

    use_copy_data(monkeypatch, project_root)

    def _unreadable(*args, **kwargs):
        raise EngineError("git for-each-ref failed: broken ref store")

    monkeypatch.setattr(runs, "sprint_branches_holding_open_run", _unreadable)
    return runs_cmd.run(["abandon", run_id, "--reason", "x", *extra, "--project", str(project_root)])


def test_abandon_on_the_base_says_when_the_sprint_branches_could_not_be_checked(tmp_path, monkeypatch, capsys):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)

    code = _abandon_in_process_with_unreadable_sprint_branches(project_root, monkeypatch, run_id)

    assert code == 0
    assert capsys.readouterr().out == (
        f"abandoned {run_id}\n"
        f"could not check the sprint branches for an open copy of run {run_id}: "
        "git for-each-ref failed: broken ref store\n"
    )


def test_abandon_json_on_the_base_carries_the_sprint_branch_check_error(tmp_path, monkeypatch, capsys):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)

    code = _abandon_in_process_with_unreadable_sprint_branches(project_root, monkeypatch, run_id, "--json")

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["closed"] is True
    assert payload["sprint_branches_open"] == []
    assert payload["sprint_branches_error"] == "git for-each-ref failed: broken ref store"


def test_abandon_on_the_base_says_nothing_about_branches_when_none_shows_the_run_open(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)

    result = _abandon(project_root, run_id)

    assert result.stdout == f"abandoned {run_id}\n"


def test_abandon_json_of_a_deleted_run_file_names_the_work_item_and_keeps_the_tracker_notice_on_stderr(tmp_path):
    project_root = make_project(tmp_path)
    item = _item(project_root)
    run_id = _start(project_root, "--work-item", item)
    path = project_root / _file(run_id)
    _commit_run_file(
        project_root, run_id, path.read_text().replace("gate_attempts: 0", "gate_attempts: 0\nlegacy_field: 1")
    )

    result = run_ccpr(project_root, "runs", "abandon", run_id, "--reason", "x", "--json", env=_env())

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"run": run_id, "closed": False, "work_item": item}
    assert f"ccpr item set {item} --state open" in result.stderr


def test_abandon_json_without_any_sprint_has_no_close_and_no_open_branches(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)

    result = run_ccpr(project_root, "runs", "abandon", run_id, "--reason", "x", "--json", env=_env())

    assert json.loads(result.stdout) == {
        "run": run_id,
        "closed": True,
        "sprint_close": None,
        "sprint_branches_open": [],
    }


def test_the_help_says_a_run_on_the_sprint_branch_is_closed_on_the_base_branch_too(tmp_path):
    project_root = make_project(tmp_path)

    result = run_ccpr(project_root, "runs", "--help")

    assert result.returncode == 0
    assert "on a sprint branch it is closed on the base branch too, which is checked out then" in " ".join(
        result.stdout.split()
    )


def test_the_help_says_the_item_is_reset_on_the_base_branch_after_the_second_close(tmp_path):
    project_root = make_project(tmp_path)

    result = run_ccpr(project_root, "runs", "--help")

    assert "which is checked out then, and the work item is reset there last" in " ".join(result.stdout.split())


def test_abandon_of_a_deleted_run_file_prints_its_line_on_stdout_and_the_tracker_notice_on_stderr(tmp_path):
    project_root = make_project(tmp_path)
    item = _item(project_root)
    run_id = _start(project_root, "--work-item", item)
    path = project_root / _file(run_id)
    _commit_run_file(
        project_root, run_id, path.read_text().replace("gate_attempts: 0", "gate_attempts: 0\nlegacy_field: 1")
    )

    result = _abandon(project_root, run_id)

    assert result.stdout == f"deleted the run file of {run_id}\n"
    assert f"ccpr item set {item} --state open" in result.stderr


def test_abandon_of_a_deleted_run_file_without_a_work_item_prints_no_tracker_notice(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    path = project_root / _file(run_id)
    old_format = path.read_text().replace("gate_attempts: 0", "gate_attempts: 0\nlegacy_field: 1")
    assert "work_item: null\n" in old_format
    _commit_run_file(project_root, run_id, old_format.replace("work_item: null\n", ""))

    result = _abandon(project_root, run_id)

    assert result.returncode == 0, result.stderr
    assert result.stdout == f"deleted the run file of {run_id}\n"
    assert "item set" not in result.stderr and "tracker" not in result.stderr


def test_abandon_on_a_dirty_sprint_branch_is_refused_with_exit_1_and_writes_nothing(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    base = _start_a_sprint_by_hand(project_root, run_id)
    with (project_root / "ccpr.config.yml").open("a") as config:
        config.write("# edited\n")
    sprint_tip, base_tip = git(project_root, "rev-parse", "HEAD"), git(project_root, "rev-parse", base)

    result = _abandon(project_root, run_id)

    assert result.returncode == 1
    assert (
        f"the checkout has uncommitted changes -- commit or stash them first; closing the run checks out '{base}'"
    ) in result.stderr
    assert result.stdout == ""
    assert git(project_root, "rev-parse", "HEAD") == sprint_tip
    assert git(project_root, "rev-parse", base) == base_tip
    assert git(project_root, "branch", "--show-current").strip() == "sprint/Sprint-1"


def test_abandon_with_an_unloadable_base_copy_exits_1_and_names_the_three_steps(tmp_path):
    project_root = make_project(tmp_path)
    item = _item(project_root)
    git(project_root, "add", "-A")
    git(project_root, "commit", "-q", "-m", "work item")
    run_id = _start(project_root, "--work-item", item)
    base = _start_a_sprint_by_hand(project_root, run_id)
    git(project_root, "checkout", "-q", base)
    path = project_root / _file(run_id)
    _commit_run_file(
        project_root, run_id, path.read_text().replace("gate_attempts: 0", "gate_attempts: 0\nlegacy_field: 1")
    )
    git(project_root, "checkout", "-q", "sprint/Sprint-1")

    result = _abandon(project_root, run_id)

    assert result.returncode == 1
    assert (
        f"The run file on '{base}' does not load. Finish by hand: `git checkout {base}` (if not already there), "
        f"`ccpr runs abandon {run_id} --reason <why>` on '{base}' (removes the broken copy), "
        f"then `ccpr item set {item} --state open` (only if the item is still in-progress). Nothing was undone."
    ) in result.stderr
    assert result.stderr.rstrip("\n").endswith("Nothing was undone.")
    assert "Traceback" not in result.stderr


def test_abandon_json_says_when_the_base_copy_was_already_closed(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    base = _start_a_sprint_by_hand(project_root, run_id)
    git(project_root, "checkout", "-q", base)
    runs.update(project_root, run_id, "closed-by-hand", status="closed")
    git(project_root, "checkout", "-q", "sprint/Sprint-1")

    result = run_ccpr(project_root, "runs", "abandon", run_id, "--reason", "x", "--json", env=_env())

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["sprint_close"]["base_skipped"] == "its copy of the run file is already closed"


def test_abandon_on_the_sprint_branch_with_a_failing_item_reset_exits_1_and_says_both_branches_are_closed(tmp_path):
    project_root = make_project(tmp_path)
    item = _item(project_root)
    git(project_root, "add", "-A")
    git(project_root, "commit", "-q", "-m", "work item")
    run_id = _start(project_root, "--work-item", item)
    base = _start_a_sprint_by_hand(project_root, run_id)
    hook = project_root / ".git" / "hooks" / "pre-commit"
    hook.write_text(f"#!/bin/sh\n! git diff --cached --name-only | grep -q {item}\n")
    hook.chmod(0o755)

    result = _abandon(project_root, run_id)

    assert result.returncode == 1
    assert "the commit of work item" in result.stderr
    assert f"ccpr item set {item} --state open" in result.stderr
    assert result.stderr.rstrip("\n").endswith(
        f". The run is closed on sprint/Sprint-1 and '{base}', and '{base}' is checked out now."
    )
    assert "Traceback" not in result.stderr
    assert git(project_root, "branch", "--show-current").strip() == base

    hook.unlink()
    way_out = re.search(r"`(ccpr item set \S+ --state open)`", result.stderr).group(1)
    assert way_out == f"ccpr item set {item} --state open"
    reset = run_ccpr(project_root, *way_out.split()[1:])
    assert reset.returncode == 0, reset.stderr
    shown = run_ccpr(project_root, "item", "show", item, "--json")
    assert json.loads(shown.stdout)["fields"]["state"] == "open"


def test_abandon_off_the_sprint_branch_with_a_failing_item_reset_exits_1_and_names_the_item_set_way_out(tmp_path):
    project_root = make_project(tmp_path)
    item = _item(project_root)
    git(project_root, "add", "-A")
    git(project_root, "commit", "-q", "-m", "work item")
    run_id = _start(project_root, "--work-item", item)
    hook = project_root / ".git" / "hooks" / "pre-commit"
    hook.write_text(f"#!/bin/sh\n! git diff --cached --name-only | grep -q {item}\n")
    hook.chmod(0o755)

    result = _abandon(project_root, run_id)

    assert result.returncode == 1
    assert f"run '{run_id}' closed, but the commit of work item '{item}' failed" in result.stderr
    assert f"`ccpr item set {item} --state open`" in result.stderr
    assert "Traceback" not in result.stderr
    assert runs.load_run(project_root, run_id).status == "closed"


def _broken_run_with_raw_work_item(project_root, run_id, raw):
    path = project_root / _file(run_id)
    text = path.read_text()
    assert "work_item: null\nmilestone: null\n" in text
    broken = text.replace("work_item: null\n", f"work_item:{raw}\n").replace(
        "gate_attempts: 0", "gate_attempts: 0\nlegacy_field: 1"
    )
    _commit_run_file(project_root, run_id, broken)


@pytest.mark.parametrize(
    "raw",
    [
        " null",
        " Null",
        " NULL",
        " ~",
        "",
        " true",
        " False",
        " 0",
        " 1.5",
        " [unclosed",
        " 2024-13-45",
        " " + "[" * 5000,
    ],
)
def test_abandon_of_an_unloadable_run_file_whose_work_item_is_no_string_names_no_work_item(tmp_path, raw):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    _broken_run_with_raw_work_item(project_root, run_id, raw)

    result = run_ccpr(project_root, "runs", "abandon", run_id, "--reason", "x", "--json", env=_env())

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"run": run_id, "closed": False, "work_item": None}
    assert "item set" not in result.stderr


@pytest.mark.parametrize("raw", [" null", "", " true", " 0", " 2024-13-45", " " + "[" * 5000])
def test_abandon_outcome_of_an_unloadable_run_file_has_no_work_item_for_a_non_string_value(tmp_path, raw):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    _broken_run_with_raw_work_item(project_root, run_id, raw)

    with pytest.warns(UnverifiedRunCommitWarning, match="last committed with subject 'hand edit'"):
        outcome = runs.abandon(project_root, run_id, "x")

    assert outcome.work_item is None


@pytest.mark.parametrize("raw", [" IC-1", " 'IC-1'", ' "IC-1"'])
def test_abandon_of_an_unloadable_run_file_with_a_real_work_item_id_still_prints_the_item_set_hint(tmp_path, raw):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    _broken_run_with_raw_work_item(project_root, run_id, raw)

    outcome_json = run_ccpr(project_root, "runs", "abandon", run_id, "--reason", "x", "--json", env=_env())

    assert json.loads(outcome_json.stdout)["work_item"] == "IC-1"
    assert "ccpr item set IC-1 --state open" in outcome_json.stderr
