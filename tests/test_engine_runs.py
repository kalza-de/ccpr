"""Tests for the run-file lifecycle: `ccpr.engine.runs`.

Every run of a playbook has exactly one file,
`.ccpr-state/runs/<run>.md`; the engine is the only writer, and every
boundary (start, gate, close) is committed to git as exactly that one
path (see `ccpr.engine.gitops.commit_only`).
"""

import re

import pytest

from ccpr.engine import gitops, runs
from ccpr.schema.run import RunState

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


def test_start_writes_a_valid_run_file(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation", "p6-qa"])

    state = runs.start(resolution, "bugfix", project, ccpr_root)

    run_file = project / ".ccpr-state" / "runs" / f"{state.run}.md"
    assert run_file.is_file()
    assert re.match(r"\Abugfix-[0-9a-f]{4}\Z", state.run)
    assert state.status == "open"
    assert state.playbook == "bugfix"
    assert state.playbook_version == 1
    assert state.ccpr_ref == gitops.rev_parse_head(ccpr_root)
    assert state.phase == "p5-implementation"
    assert state.iteration == 0
    assert state.gate_attempts == 0
    assert state.decisions == []
    assert state.conditions == []
    assert state.step is None
    assert state.work_item is None


def test_start_writes_a_file_that_round_trips_through_the_schema(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])

    state = runs.start(resolution, "bugfix", project, ccpr_root)

    loaded = runs.load_run(project, state.run)
    assert loaded == state


def test_start_commits_the_run_file_exactly_once(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])

    state = runs.start(resolution, "bugfix", project, ccpr_root)

    log = git(project, "log", "--oneline").strip().splitlines()
    assert len(log) == 2  # the fixture's "initial project state" + this boundary
    assert f"{state.run} start" in log[0]

    show = git(project, "show", "--stat", "HEAD")
    assert f".ccpr-state/runs/{state.run}.md" in show
    assert show.count("|") == 1  # exactly one file touched


def test_start_leaves_unrelated_staged_change_staged(project, ccpr_root):
    (project / "unrelated.txt").write_text("staged-change\n")
    git(project, "add", "unrelated.txt")
    resolution = make_resolution("bugfix", ["p5-implementation"])

    runs.start(resolution, "bugfix", project, ccpr_root)

    status = git(project, "status", "--porcelain")
    assert "A  unrelated.txt" in status


def test_start_raises_when_playbook_is_unknown(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])

    with pytest.raises(runs.PlaybookNotFoundError):
        runs.start(resolution, "no-such-playbook", project, ccpr_root)


def test_start_requires_a_work_item_when_playbook_mode_is_required(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="required")

    with pytest.raises(runs.WorkItemModeError):
        runs.start(resolution, "bugfix", project, ccpr_root)


def test_start_accepts_a_work_item_when_mode_is_required(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="required")

    state = runs.start(resolution, "bugfix", project, ccpr_root, work_item="BUG-1")

    assert state.work_item == "BUG-1"


def test_start_rejects_a_work_item_when_playbook_mode_is_none(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="none")

    with pytest.raises(runs.WorkItemModeError):
        runs.start(resolution, "bugfix", project, ccpr_root, work_item="BUG-1")


def test_start_allows_omitting_a_work_item_when_mode_is_optional(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")

    state = runs.start(resolution, "bugfix", project, ccpr_root)

    assert state.work_item is None


def test_start_raises_when_project_root_is_not_a_git_repo(tmp_path, ccpr_root):
    plain = tmp_path / "plain"
    plain.mkdir()
    resolution = make_resolution("bugfix", ["p5-implementation"])

    with pytest.raises(gitops.GitError):
        runs.start(resolution, "bugfix", plain, ccpr_root)


def test_start_raises_when_ccpr_root_is_not_a_git_repo(project, tmp_path):
    plain_ccpr = tmp_path / "plain-ccpr"
    plain_ccpr.mkdir()
    resolution = make_resolution("bugfix", ["p5-implementation"])

    with pytest.raises(gitops.GitError):
        runs.start(resolution, "bugfix", project, plain_ccpr)


def test_start_retries_the_run_id_on_collision(project, ccpr_root, monkeypatch):
    resolution = make_resolution("bugfix", ["p5-implementation"])

    tokens = iter(["aaaa", "aaaa", "bbbb"])
    monkeypatch.setattr(runs.secrets, "token_hex", lambda n: next(tokens))

    first = runs.start(resolution, "bugfix", project, ccpr_root)
    assert first.run == "bugfix-aaaa"

    second = runs.start(resolution, "bugfix", project, ccpr_root)
    assert second.run == "bugfix-bbbb"


def test_load_run_raises_run_not_found_for_a_missing_run(project):
    with pytest.raises(runs.RunNotFoundError):
        runs.load_run(project, "bugfix-0000")
