"""A closed run stays as a file with `status: closed` (IC-122): closing is an
ordinary write and commit, nothing may advance the run afterwards, listings
count it as history, and its id is never handed out again.
"""

import secrets

import pytest

from ccpr.engine import flow, gitops, runs
from ccpr.engine.workitems.files import FilesWorkItemProvider

from _engine_test_helpers import FILES_WORK_ITEMS_CONFIG, commit_all, git, init_repo, make_resolution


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
def resolution():
    return make_resolution("bugfix", ["fix"], step_groups={"fix": [["implement"]]}, outcomes={"fix": {"done": "continue"}})


@pytest.fixture
def closed_run(project, ccpr_root, resolution):
    state = runs.start(resolution, "bugfix", project, ccpr_root)
    runs.close(project, state.run, "done")
    return state.run


def test_close_keeps_the_run_file_as_closed_in_exactly_one_commit_and_leaves_git_clean(project, ccpr_root, resolution):
    state = runs.start(resolution, "bugfix", project, ccpr_root)
    commits_before = int(git(project, "rev-list", "--count", "HEAD"))

    runs.close(project, state.run, "done", handoff="next-recipe", detail="phase: fix")

    assert runs.load_run(project, state.run).status == "closed"
    assert int(git(project, "rev-list", "--count", "HEAD")) == commits_before + 1
    assert git(project, "log", "-1", "--format=%B").strip() == (
        f"chore(ccpr): {state.run} close\n\nrecipe: bugfix\nresult: done\nhandoff: next-recipe\nphase: fix"
    )
    assert git(project, "show", "--name-only", "--format=", "HEAD").split() == [f".ccpr-state/runs/{state.run}.md"]
    assert git(project, "status", "--porcelain", "--", ".ccpr-state/runs") == ""


def test_close_names_the_work_item_and_the_mirror_in_the_commit_body(project, ccpr_root):
    resolution = make_resolution("bugfix", ["fix"], work_item_mode="optional")
    item = FilesWorkItemProvider(project).create_item(title="t", type="task", priority="medium")
    state = runs.start(
        resolution, "bugfix", project, ccpr_root, work_item=item.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )

    runs.close(project, state.run, "done", work_items_config=FILES_WORK_ITEMS_CONFIG, mirror="done")

    body = git(project, "log", "--grep", f"{state.run} close", "-1", "--format=%B")
    assert f"work-item: {item.fields.id}" in body
    assert "mirror: done" in body
    assert FilesWorkItemProvider(project).get_item(item.fields.id).fields.state == "done"


def test_close_records_a_given_last_gate_in_the_same_commit(project, ccpr_root, resolution):
    from ccpr.schema.run import LastGate

    state = runs.start(resolution, "bugfix", project, ccpr_root)
    gate_result = LastGate(verdict="passed", attempt=1, failed=[], at="2026-10-03T00:00:00+00:00")

    runs.close(project, state.run, "done", last_gate=gate_result)

    assert runs.load_run(project, state.run).last_gate == gate_result


def test_a_close_whose_commit_fails_leaves_the_run_open_and_the_file_as_it_was(project, ccpr_root, resolution):
    state = runs.start(resolution, "bugfix", project, ccpr_root)
    run_file = project / ".ccpr-state" / "runs" / f"{state.run}.md"
    before = run_file.read_text()
    hooks = project / ".git" / "hooks"
    git(project, "config", "core.hooksPath", str(hooks))
    (hooks / "pre-commit").write_text("#!/bin/sh\nexit 1\n")
    (hooks / "pre-commit").chmod(0o755)

    with pytest.raises(gitops.GitError):
        runs.close(project, state.run, "done")

    assert run_file.read_text() == before
    assert runs.load_run(project, state.run).status == "open"


def _writers(project, ccpr_root, resolution, run_id):
    return {
        "update": lambda: runs.update(project, run_id, "test", milestone="m"),
        "close": lambda: runs.close(project, run_id, "again"),
        "step_done": lambda: flow.step_done(resolution, project, run_id, "implement"),
        "record_outcome": lambda: flow.record_outcome(resolution, project, run_id, "done"),
        "gate_passed": lambda: flow.gate_passed(resolution, project, run_id),
        "bind_work_item": lambda: runs.bind_work_item(
            resolution, project, run_id, "x", work_items_config=FILES_WORK_ITEMS_CONFIG
        ),
        "start_sprint": lambda: runs.start_sprint(
            resolution, project, run_id, work_items_config=FILES_WORK_ITEMS_CONFIG
        ),
    }


@pytest.mark.parametrize(
    "writer", ["update", "close", "step_done", "record_outcome", "gate_passed", "bind_work_item", "start_sprint"]
)
def test_every_writer_refuses_a_closed_run_and_changes_nothing(project, ccpr_root, resolution, closed_run, writer):
    head = gitops.rev_parse_head(project)

    with pytest.raises(runs.RunNotOpenError):
        _writers(project, ccpr_root, resolution, closed_run)[writer]()

    assert gitops.rev_parse_head(project) == head
    assert git(project, "status", "--porcelain", "--", ".ccpr-state/runs") == ""


def test_listings_count_only_open_runs_and_a_closed_run_no_longer_blocks_its_work_item(project, ccpr_root):
    resolution = make_resolution("bugfix", ["fix"], work_item_mode="optional")
    item = FilesWorkItemProvider(project).create_item(title="t", type="task", priority="medium")
    first = runs.start(
        resolution, "bugfix", project, ccpr_root, work_item=item.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )
    runs.close(project, first.run, "done", work_items_config=FILES_WORK_ITEMS_CONFIG, mirror="open")
    second = runs.start(
        resolution, "bugfix", project, ccpr_root, work_item=item.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )

    assert [r.run for r in runs.list_open(project).runs] == [second.run]
    assert {r.run: r.status for r in runs.runs_for_work_item(project, item.fields.id).runs} == {
        first.run: "closed",
        second.run: "open",
    }


def test_a_closed_runs_id_is_never_handed_out_again(project, ccpr_root, resolution, closed_run, monkeypatch):
    suffix = closed_run.rsplit("-", 1)[1]
    suffixes = iter([suffix, suffix, "ffff"])
    monkeypatch.setattr(secrets, "token_hex", lambda _n: next(suffixes))

    state = runs.start(resolution, "bugfix", project, ccpr_root)

    assert state.run == "bugfix-ffff"
    assert runs.load_run(project, closed_run).status == "closed"


# -- a run file that is not what HEAD holds is an issue, not a run ---------------


def _edit_uncommitted(project, run_id, old, new):
    path = project / ".ccpr-state" / "runs" / f"{run_id}.md"
    path.write_text(path.read_text().replace(old, new))


def test_a_run_file_edited_to_closed_but_not_committed_is_reported_as_an_issue_with_the_fix_named(
    project, ccpr_root, resolution
):
    state = runs.start(resolution, "bugfix", project, ccpr_root)
    _edit_uncommitted(project, state.run, "status: open", "status: closed")

    for result in (runs.list_open(project), runs.runs_for_work_item(project, "x")):
        assert result.runs == []
        [issue] = result.issues
        assert state.run in issue.format()
        assert f"git checkout -- .ccpr-state/runs/{state.run}.md" in issue.format()


def test_an_uncommitted_new_run_file_is_reported_as_an_issue(project, ccpr_root, resolution):
    state = runs.start(resolution, "bugfix", project, ccpr_root)
    git(project, "reset", "-q", "--soft", "HEAD~1")
    git(project, "rm", "-q", "--cached", f".ccpr-state/runs/{state.run}.md")

    [issue] = runs.list_open(project).issues

    assert "is not committed" in issue.format()


def test_a_second_run_on_the_item_of_a_run_closed_only_in_the_working_tree_is_refused(project, ccpr_root):
    resolution = make_resolution("bugfix", ["fix"], work_item_mode="optional")
    item = FilesWorkItemProvider(project).create_item(title="t", type="task", priority="medium")
    first = runs.start(
        resolution, "bugfix", project, ccpr_root, work_item=item.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )
    _edit_uncommitted(project, first.run, "status: open", "status: closed")

    with pytest.raises(runs.WorkItemClaimedError):
        runs.start(
            resolution, "bugfix", project, ccpr_root, work_item=item.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
        )


def test_the_mirror_reset_leaves_the_item_alone_while_another_run_file_is_in_doubt(project, ccpr_root):
    resolution = make_resolution("bugfix", ["fix"], work_item_mode="optional")
    item = FilesWorkItemProvider(project).create_item(title="t", type="task", priority="medium")
    first = runs.start(
        resolution, "bugfix", project, ccpr_root, work_item=item.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )
    second = runs.start(
        resolution, "bugfix", project, ccpr_root, work_item=item.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG,
        take_over=True,
    )
    _edit_uncommitted(project, first.run, "status: open", "status: closed")

    warnings = runs.close(
        project, second.run, "abort", work_items_config=FILES_WORK_ITEMS_CONFIG, mirror="open"
    )

    assert warnings and "could not be trusted" in warnings[0]
    assert FilesWorkItemProvider(project).get_item(item.fields.id).fields.state == "in-progress"


def test_a_run_file_with_only_its_body_edited_still_lists_as_a_run_like_integrity_accepts_it(project, ccpr_root, resolution):
    state = runs.start(resolution, "bugfix", project, ccpr_root)
    path = project / ".ccpr-state" / "runs" / f"{state.run}.md"
    path.write_text(path.read_text() + "Handover notes added by hand.\n")

    result = runs.list_open(project)

    assert [r.run for r in result.runs] == [state.run]
    assert result.issues == []
    assert runs.load_run(project, state.run).run == state.run  # the very same verdict from the verified read


def test_a_git_failure_while_checking_the_run_files_fails_closed_as_a_scan_issue(project, ccpr_root, resolution, monkeypatch):
    state = runs.start(resolution, "bugfix", project, ccpr_root)

    def _boom(*args, **kwargs):
        raise gitops.GitError("git status failed")

    monkeypatch.setattr(runs.gitops, "uncommitted_paths", _boom)

    result = runs.list_open(project)

    assert result.runs == []
    [issue] = result.issues
    assert "git status failed" in issue.format()
    assert issue in result.doubts
    assert state.run  # the run exists, it is just not vouched for


def _two_runs_on_one_item(project, ccpr_root):
    resolution = make_resolution("bugfix", ["fix"], work_item_mode="optional")
    item = FilesWorkItemProvider(project).create_item(title="t", type="task", priority="medium")
    start = lambda: runs.start(  # noqa: E731
        resolution, "bugfix", project, ccpr_root, work_item=item.fields.id,
        work_items_config=FILES_WORK_ITEMS_CONFIG, take_over=True,
    )
    return item.fields.id, start(), start()


def test_a_committed_closed_run_file_that_fails_validation_does_not_block_the_reset_to_open(project, ccpr_root):
    item, first, second = _two_runs_on_one_item(project, ccpr_root)
    runs.close(project, first.run, "done")
    _edit_uncommitted(project, first.run, "iteration: 0", "iteration: -1")
    git(project, "commit", "-q", "-m", "hand edit", "--", f".ccpr-state/runs/{first.run}.md")

    warnings = runs.close(project, second.run, "abort", work_items_config=FILES_WORK_ITEMS_CONFIG, mirror="open")

    assert warnings == []
    assert FilesWorkItemProvider(project).get_item(item).fields.state == "open"
