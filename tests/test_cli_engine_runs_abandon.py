"""`ccpr runs abandon <run> --reason <text>` (IC-124): ends a run without
completing it, and is the way out of a run file that no longer loads.
"""

import json
import os

import pytest

from _cli_engine_test_helpers import git, make_project, run_ccpr
from ccpr.engine import runs

SESSION = "abandon-test-session"
ENV = dict(os.environ, CCPR_SESSION_ID=SESSION)


def _start(project_root, *extra):
    started = run_ccpr(project_root, "runs", "start", "bugfix", *extra, "--json", env=ENV)
    assert started.returncode == 0, started.stderr
    return json.loads(started.stdout)["run"]


def _file(run_id):
    return f".ccpr-state/runs/{run_id}.md"


def _abandon(project_root, run_id, reason="changed my mind"):
    return run_ccpr(project_root, "runs", "abandon", run_id, "--reason", reason, env=ENV)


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
    _commit_run_file(project_root, run_id, path.read_text().replace("gate_attempts: 0", "gate_attempts: 0\nlegacy_field: 1"))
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


def test_a_run_file_that_differs_from_head_is_deleted_and_head_records_the_deletion(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    path = project_root / _file(run_id)
    path.write_text(path.read_text().replace("gate_attempts: 0", "gate_attempts: 2"))

    result = _abandon(project_root, run_id)

    assert result.returncode == 0, result.stderr
    assert not path.exists()
    assert git(project_root, "status", "--porcelain", "--", ".ccpr-state/runs") == ""
    assert git(project_root, "ls-tree", "HEAD", "--", _file(run_id)) == ""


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


@pytest.mark.filterwarnings("ignore::ccpr.engine.integrity.UnverifiedRunCommitWarning")  # the scenario hand-commits a run file
def test_every_refusal_of_a_run_file_that_cannot_be_trusted_or_loaded_names_abandon_as_a_way_out(tmp_path):
    project_root = make_project(tmp_path)
    run_id = _start(project_root)
    path = project_root / _file(run_id)
    way_out = f"ccpr runs abandon {run_id} --reason"
    original = path.read_text()

    path.write_text(original.replace("gate_attempts: 0", "gate_attempts: 2"))  # differs from HEAD
    with pytest.raises(runs.RunTamperedError) as differs:
        runs.load_run(project_root, run_id)

    path.write_text(f"<<<<<<< a\n{original}=======\nb\n>>>>>>> c\n")
    with pytest.raises(runs.RunFileError) as conflicted:
        runs.load_run(project_root, run_id)

    git(project_root, "checkout", "--", _file(run_id))
    _commit_run_file(project_root, run_id, original.replace("gate_attempts: 0", "gate_attempts: 0\nlegacy_field: 1"))
    with pytest.raises(runs.RunFileError) as invalid:
        runs.load_run(project_root, run_id)

    git(project_root, "rm", "-q", "--cached", "--", _file(run_id))
    git(project_root, "commit", "-q", "-m", "untrack")
    with pytest.raises(runs.RunTamperedError) as untracked:
        runs.load_run(project_root, run_id)

    for error in (differs, conflicted, invalid, untracked):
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
