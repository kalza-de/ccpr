"""Tests for session -> run binding: local-only, never committed, so a
Claude Code session can resume "which run am I on" without that
binding polluting the project's git history.
"""

import os

import pytest

from ccpr.engine import gitops, runs, session
from ccpr.hooks.payload import UnsafeSessionId

from _engine_test_helpers import commit_all, git, init_repo, make_resolution


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


@pytest.fixture
def ccpr_root(tmp_path):
    root = tmp_path / "ccpr"
    init_repo(root)
    (root / "README.md").write_text("ccpr\n")
    commit_all(root, "ccpr base")
    return root


@pytest.fixture
def open_run(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    return runs.start(resolution, "bugfix", project, ccpr_root)


def test_bound_run_is_none_for_an_unbound_session(project):
    assert session.bound_run(project, "session-1") is None


def test_bind_then_bound_run_returns_the_run_id(project, open_run):
    session.bind(project, "session-1", open_run.run)

    assert session.bound_run(project, "session-1") == open_run.run


def test_two_sessions_bind_to_two_different_runs(project, ccpr_root, open_run):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    other_run = runs.start(resolution, "bugfix", project, ccpr_root)

    session.bind(project, "session-1", open_run.run)
    session.bind(project, "session-2", other_run.run)

    assert session.bound_run(project, "session-1") == open_run.run
    assert session.bound_run(project, "session-2") == other_run.run


def test_bind_rejects_an_unsafe_session_id(project, open_run):
    with pytest.raises(UnsafeSessionId):
        session.bind(project, "../escape", open_run.run)


def test_bind_rejects_a_nonexistent_run(project):
    with pytest.raises(runs.RunNotFoundError):
        session.bind(project, "session-1", "bugfix-0000")


def test_bind_rejects_a_closed_run(project, open_run):
    # close() deletes the run file entirely (git history is the
    # archive), so the only way a run file can carry `status: closed`
    # is a hand-edited/foreign one -- exactly the case bind() must
    # still reject rather than trust blindly. As of the tamper-check
    # layer (ccpr.engine.integrity), a hand-edited frontmatter is
    # caught even earlier than the status check below: load_run()
    # itself raises RunTamperedError before bind() ever sees a `status`
    # field to inspect -- still a rejection, just a stricter one.
    run_file = project / ".ccpr-state" / "runs" / f"{open_run.run}.md"
    run_file.write_text(run_file.read_text().replace("status: open", "status: closed"))

    with pytest.raises(runs.RunTamperedError):
        session.bind(project, "session-1", open_run.run)


def test_bind_writes_under_the_git_common_dir_not_the_working_tree(project, open_run):
    session.bind(project, "session-1", open_run.run)

    binding_path = gitops.common_dir(project) / "ccpr" / "sessions" / "session-1"
    assert binding_path.is_file()
    assert binding_path.read_text().strip() == open_run.run

    status = git(project, "status", "--porcelain")
    assert status.strip() == ""


def test_unbind_removes_the_binding(project, open_run):
    session.bind(project, "session-1", open_run.run)

    session.unbind(project, "session-1")

    assert session.bound_run(project, "session-1") is None


def test_unbind_is_a_no_op_for_an_unbound_session(project):
    session.unbind(project, "never-bound")  # must not raise


def test_unbind_rejects_an_unsafe_session_id(project):
    with pytest.raises(UnsafeSessionId):
        session.unbind(project, "not safe!")


def test_bound_run_rejects_an_unsafe_session_id(project):
    with pytest.raises(UnsafeSessionId):
        session.bound_run(project, "not safe!")


def test_bind_writes_atomically_leaving_no_tmp_file_behind(project, open_run):
    session.bind(project, "session-1", open_run.run)

    sessions_dir = gitops.common_dir(project) / "ccpr" / "sessions"
    assert sorted(p.name for p in sessions_dir.iterdir()) == ["session-1"]


def test_bind_failure_does_not_corrupt_an_existing_binding(project, ccpr_root, open_run, monkeypatch):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    other_run = runs.start(resolution, "bugfix", project, ccpr_root)
    session.bind(project, "session-1", open_run.run)

    def _boom(*args, **kwargs):
        raise OSError("simulated disk failure")

    monkeypatch.setattr(os, "fsync", _boom)

    with pytest.raises(OSError):
        session.bind(project, "session-1", other_run.run)

    monkeypatch.undo()
    assert session.bound_run(project, "session-1") == open_run.run
