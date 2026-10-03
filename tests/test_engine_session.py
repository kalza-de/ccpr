"""Tests for session -> run binding: local-only, never committed, so a
Claude Code session can resume "which run am I on" without that
binding polluting the project's git history.
"""

import os

import pytest

from ccpr.engine import bindings, gitops, runs, session, workitems
from ccpr.sessionid import UnsafeSessionId

from _engine_test_helpers import (
    FILES_WORK_ITEMS_CONFIG,
    commit_all,
    git,
    init_repo,
    make_resolution,
    make_work_item,
    mark_run_closed,
)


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
    assert bindings.bound_run(project, "session-1") is None


def test_bind_then_bound_run_returns_the_run_id(project, open_run):
    session.bind(project, "session-1", open_run.run)

    assert bindings.bound_run(project, "session-1") == open_run.run


def test_two_sessions_bind_to_two_different_runs(project, ccpr_root, open_run):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    other_run = runs.start(resolution, "bugfix", project, ccpr_root)

    session.bind(project, "session-1", open_run.run)
    session.bind(project, "session-2", other_run.run)

    assert bindings.bound_run(project, "session-1") == open_run.run
    assert bindings.bound_run(project, "session-2") == other_run.run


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


def test_bound_run_rejects_an_unsafe_session_id(project):
    with pytest.raises(UnsafeSessionId):
        bindings.bound_run(project, "not safe!")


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
    assert bindings.bound_run(project, "session-1") == open_run.run


def test_close_unbinds_every_session_bound_to_the_run(project, ccpr_root, open_run):
    other_run = runs.start(make_resolution("bugfix", ["p5-implementation"]), "bugfix", project, ccpr_root)
    session.bind(project, "session-1", open_run.run)
    session.bind(project, "session-2", open_run.run)
    session.bind(project, "session-3", other_run.run)

    runs.close(project, open_run.run, "end:done")

    assert bindings.bound_run(project, "session-1") is None
    assert bindings.bound_run(project, "session-2") is None
    assert bindings.bound_run(project, "session-3") == other_run.run


def test_bound_run_is_read_only_and_returns_the_id_even_when_the_run_file_is_absent(project, open_run):
    session.bind(project, "session-1", open_run.run)
    (project / ".ccpr-state" / "runs" / f"{open_run.run}.md").unlink()

    assert bindings.bound_run(project, "session-1") == open_run.run
    sessions_dir = gitops.common_dir(project) / "ccpr" / "sessions"
    assert (sessions_dir / "session-1").exists()


def test_bound_run_keeps_a_binding_to_a_corrupt_run_file(project, open_run):
    session.bind(project, "session-1", open_run.run)
    (project / ".ccpr-state" / "runs" / f"{open_run.run}.md").write_text("garbage\n")

    assert bindings.bound_run(project, "session-1") == open_run.run
    with pytest.raises(runs.RunFileError):
        runs.load_run(project, open_run.run)


def test_unbind_run_leaves_symlinked_binding_files_alone(project, open_run, tmp_path):
    sessions_dir = gitops.common_dir(project) / "ccpr" / "sessions"
    sessions_dir.mkdir(parents=True, exist_ok=True)
    target = tmp_path / "target"
    target.write_text(open_run.run)
    (sessions_dir / "linked").symlink_to(target)

    bindings.unbind_run(project, open_run.run)

    assert target.read_text() == open_run.run
    assert (sessions_dir / "linked").is_symlink()


def test_close_still_mirrors_when_a_binding_file_is_not_utf8(project, ccpr_root):

    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")
    item_id = make_work_item(project, state="open")
    state = runs.start(
        resolution, "bugfix", project, ccpr_root, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )
    session.bind(project, "good", state.run)
    sessions_dir = gitops.common_dir(project) / "ccpr" / "sessions"
    (sessions_dir / "broken").write_bytes(b"\xff")

    runs.close(project, state.run, "done", work_items_config=FILES_WORK_ITEMS_CONFIG, mirror="done")

    assert workitems.FilesWorkItemProvider(project).get_item(item_id).fields.state == "done"
    assert not (sessions_dir / "good").exists()


def test_unbind_session_removes_only_that_sessions_binding(project, open_run):
    session.bind(project, "session-1", open_run.run)
    session.bind(project, "session-2", open_run.run)

    bindings.unbind_session(project, "session-1")

    assert bindings.bound_run(project, "session-1") is None
    assert bindings.bound_run(project, "session-2") == open_run.run


def test_unbind_session_of_an_unbound_session_is_a_no_op(project):
    bindings.unbind_session(project, "session-1")


def test_unbind_session_rejects_an_unsafe_session_id(project):
    with pytest.raises(UnsafeSessionId):
        bindings.unbind_session(project, "not safe!")


def test_bound_open_run_is_the_state_of_an_open_bound_run(project, open_run):
    session.bind(project, "session-1", open_run.run)

    assert session.bound_open_run(project, "session-1").run == open_run.run


def test_bound_open_run_is_none_when_unbound_missing_or_closed(project, open_run):
    assert session.bound_open_run(project, "session-1") is None

    session.bind(project, "session-1", open_run.run)
    mark_run_closed(project, open_run.run)
    assert session.bound_open_run(project, "session-1") is None

    (project / ".ccpr-state" / "runs" / f"{open_run.run}.md").unlink()
    assert session.bound_open_run(project, "session-1") is None
    assert bindings.bound_run(project, "session-1") == open_run.run


def test_bound_open_run_raises_for_an_invalid_run_file(project, open_run):
    session.bind(project, "session-1", open_run.run)
    (project / ".ccpr-state" / "runs" / f"{open_run.run}.md").write_text("garbage\n")

    with pytest.raises(runs.RunFileError):
        session.bound_open_run(project, "session-1")


def test_drop_binding_to_closed_run_removes_it_and_names_the_run(project, open_run):
    session.bind(project, "session-1", open_run.run)
    mark_run_closed(project, open_run.run)

    assert session.drop_binding_to_closed_run(project, "session-1") == open_run.run
    assert bindings.bound_run(project, "session-1") is None


def test_drop_binding_to_closed_run_keeps_open_and_missing_run_bindings(project, open_run):
    session.bind(project, "session-1", open_run.run)
    assert session.drop_binding_to_closed_run(project, "session-1") is None

    (project / ".ccpr-state" / "runs" / f"{open_run.run}.md").unlink()
    assert session.drop_binding_to_closed_run(project, "session-1") is None
    assert bindings.bound_run(project, "session-1") == open_run.run
