"""The local record of which sessions served a run: written by `session.record_session()` where a session acts
on a run (never by `session.record_session()`), kept after the run closes, never committed, and never a reason to fail.
"""

import errno
import os

import pytest

from ccpr.engine import bindings, gitops, runs, session
from ccpr.sessionid import UnsafeSessionId

from _engine_test_helpers import commit_all, git, init_repo, make_resolution


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


@pytest.fixture
def open_run(project):
    return runs.start(make_resolution("bugfix", ["p5-implementation"]), "bugfix", project)


def _record_path(project, run_id, session_id):
    return gitops.common_dir(project) / "ccpr" / "run-sessions" / run_id / session_id


def test_record_session_records_the_session_for_the_run(project, open_run):
    session.record_session(project, "session-1", open_run.run)

    assert _record_path(project, open_run.run, "session-1").is_file()
    assert bindings.recorded_sessions(project, open_run.run) == ["session-1"]


def test_the_record_is_local_and_never_committed(project, open_run):
    session.record_session(project, "session-1", open_run.run)

    assert git(project, "status", "--porcelain").strip() == ""


def test_the_record_survives_the_close_that_removes_the_binding(project, open_run):
    session.record_session(project, "session-1", open_run.run)

    runs.close(project, open_run.run, "end:done")

    assert bindings.bound_run(project, "session-1") is None
    assert bindings.recorded_sessions(project, open_run.run) == ["session-1"]


def test_the_record_survives_an_abandon(project, open_run):
    session.record_session(project, "session-1", open_run.run)

    runs.abandon(project, open_run.run, "not needed")

    assert bindings.recorded_sessions(project, open_run.run) == ["session-1"]


def test_recording_for_another_run_keeps_the_old_record_and_adds_one(project, open_run):
    other_run = runs.start(make_resolution("bugfix", ["p5-implementation"]), "bugfix", project)
    session.record_session(project, "session-1", open_run.run)

    session.record_session(project, "session-1", other_run.run)

    assert bindings.recorded_sessions(project, open_run.run) == ["session-1"]
    assert bindings.recorded_sessions(project, other_run.run) == ["session-1"]


def test_a_second_record_of_the_same_session_and_run_keeps_one_record(project, open_run):
    session.record_session(project, "session-1", open_run.run)
    first = _record_path(project, open_run.run, "session-1").read_text()

    session.record_session(project, "session-1", open_run.run)

    assert bindings.recorded_sessions(project, open_run.run) == ["session-1"]
    assert _record_path(project, open_run.run, "session-1").read_text() == first
    leftovers = [p.name for p in _record_path(project, open_run.run, "x").parent.iterdir()]
    assert leftovers == ["session-1"]


def test_several_sessions_are_listed_sorted(project, open_run):
    session.record_session(project, "session-b", open_run.run)
    session.record_session(project, "session-a", open_run.run)

    assert bindings.recorded_sessions(project, open_run.run) == ["session-a", "session-b"]


def test_a_run_without_a_record_lists_no_sessions(project, open_run):
    assert bindings.recorded_sessions(project, open_run.run) == []


def test_names_that_are_not_safe_session_ids_or_not_files_are_ignored_when_listing(project, open_run, tmp_path):
    session.record_session(project, "session-1", open_run.run)
    directory = _record_path(project, open_run.run, "x").parent
    (directory / "not safe!").write_text("x")
    (directory / "a-directory").mkdir()
    outside = tmp_path / "outside"
    outside.write_text("x")
    (directory / "a-link").symlink_to(outside)

    assert bindings.recorded_sessions(project, open_run.run) == ["session-1"]


def test_recorded_sessions_rejects_an_unsafe_run_id(project):
    with pytest.raises(UnsafeSessionId):
        bindings.recorded_sessions(project, "../escape")


def test_record_session_does_not_raise_when_the_record_directory_cannot_be_made(project, open_run):
    blocker = gitops.common_dir(project) / "ccpr" / "run-sessions"
    blocker.parent.mkdir(parents=True, exist_ok=True)
    blocker.write_text("a file where the directory should be")

    session.record_session(project, "session-1", open_run.run)

    assert bindings.recorded_sessions(project, open_run.run) == []


@pytest.mark.parametrize("error", [OSError(errno.EPERM, "no hard links"), NotImplementedError("no os.link")])
def test_record_session_does_not_raise_on_a_filesystem_that_cannot_hard_link(project, open_run, monkeypatch, error):
    def _no_link(*args, **kwargs):
        raise error

    monkeypatch.setattr(os, "link", _no_link)

    session.record_session(project, "session-1", open_run.run)

    assert bindings.recorded_sessions(project, open_run.run) == []


def test_bind_binds_without_recording_that_the_session_served_the_run(project, open_run):
    session.bind(project, "session-1", open_run.run)

    assert bindings.bound_run(project, "session-1") == open_run.run
    assert bindings.recorded_sessions(project, open_run.run) == []


@pytest.mark.parametrize("unsafe", ["../escape", "", "with space"])
def test_record_session_writes_nothing_for_an_unsafe_session_id(project, open_run, unsafe):
    session.record_session(project, unsafe, open_run.run)

    assert bindings.recorded_sessions(project, open_run.run) == []
    assert not _record_path(project, open_run.run, "x").parent.exists()
