"""A git failure while comparing against the base fails the `unchanged`
and `read-only` criteria closed instead of escaping the gate.
"""

from types import SimpleNamespace

import pytest

from ccpr.engine import gate

from _engine_test_helpers import commit_all, init_repo

UNKNOWN_BASE = "0" * 40


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


@pytest.mark.parametrize("criterion_type", ["unchanged", "read-only"])
def test_unknown_base_gives_an_error_result_not_a_pass(project, criterion_type):
    result = gate._evaluate_unchanged("c", criterion_type, UNKNOWN_BASE, ["."], project)

    assert result.status == "error"
    assert result.type == criterion_type
    assert result.detail


def test_read_only_check_with_an_unusable_baseline_gives_an_error_result(project):
    run_state = SimpleNamespace(
        phase="review",
        read_only_baseline=SimpleNamespace(phase="review", tree=UNKNOWN_BASE),
        worktree=False,
        sprint_worktree=False,
        sprint=None,
        worktree_iteration_content_base=None,
    )

    result = gate._evaluate_read_only(run_state, project)

    assert result.status == "error"


def test_default_check_with_an_unusable_base_gives_an_error_result(project):
    run_state = SimpleNamespace(
        iteration_base=None,
        iteration_content_base=UNKNOWN_BASE,
        worktree=False,
        sprint_worktree=False,
        sprint=None,
        worktree_iteration_content_base=None,
    )
    entry = SimpleNamespace(manifest=SimpleNamespace(may_change=()))

    result = gate._evaluate_default_unchanged(run_state, entry, project)

    assert result.status == "error"


def _raise_os_error(*args, **kwargs):
    raise OSError(28, "No space left on device")


@pytest.mark.parametrize("criterion_type", ["unchanged", "read-only"])
def test_a_filesystem_failure_while_staging_the_working_tree_gives_an_error_result(
    project, monkeypatch, criterion_type
):
    monkeypatch.setattr("ccpr.engine.readonly._stage_working_tree", _raise_os_error)

    result = gate._evaluate_unchanged("c", criterion_type, "HEAD", ["."], project)

    assert result.status == "error"
    assert result.type == criterion_type


def test_an_unexpected_failure_gives_an_error_result(project, monkeypatch):
    monkeypatch.setattr("ccpr.engine.readonly.changed_path_ids", lambda *a, **k: 1 / 0)

    result = gate._evaluate_unchanged("c", "unchanged", "HEAD", ["."], project)

    assert result.status == "error"


def test_a_keyboard_interrupt_is_not_swallowed(project, monkeypatch):
    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr("ccpr.engine.readonly.changed_path_ids", interrupt)

    with pytest.raises(KeyboardInterrupt):
        gate._evaluate_unchanged("c", "unchanged", "HEAD", ["."], project)
