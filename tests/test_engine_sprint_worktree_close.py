"""A run in a worktree that leaves its sprint branch when it closes without a passed definition of done (an abort
decision, an `end:` outcome): the worktree is removed without force and the branch `run/<run id>` stays, and the
cleanup works from the run state read before the close, because the close takes the run file off the sprint
branch's checkout.
"""

from types import SimpleNamespace

import pytest

from ccpr.engine import flow, gate, gitops, runs, worktrees
from ccpr.schema.run import Decision

from _cli_engine_test_helpers import DEFAULT_CONFIG
from _legacy_sprint import start_legacy_sprint
from _engine_test_helpers import FILES_WORK_ITEMS_CONFIG, commit_all, git, init_repo, make_resolution, make_work_item
from test_engine_flow import _ignore_state_locks

SPRINT_BRANCH = "sprint/APP-Sprint-1"
CONFIG = SimpleNamespace(work_items=FILES_WORK_ITEMS_CONFIG)


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "README.md").write_text("project\n")
    (root / "ccpr.config.yml").write_text(DEFAULT_CONFIG, encoding="utf-8")
    commit_all(root, "initial project state")
    return root


def _worktree_run_on_its_sprint_branch(project):
    """`(resolution, run id)` of a run in a worktree with a started sprint (checkout on its branch) and an open
    abort decision.
    """
    _ignore_state_locks(project)
    item = make_work_item(project, state="open")
    commit_all(project, "work item")
    resolution = make_resolution(
        "software-project",
        ["sprint"],
        step_groups={"sprint": [["iterate"]]},
        repeats={"sprint": "per-sprint"},
        work_item_mode="optional",
        worktree=True,
    )
    state = runs.start(
        resolution, "software-project", project, work_item=item, work_items_config=FILES_WORK_ITEMS_CONFIG
    )
    start_legacy_sprint(resolution, project, state.run, work_items_config=FILES_WORK_ITEMS_CONFIG, project_key="APP")
    decision = Decision(
        id="decision-gate", question="retry?", options=["retry", "abort"], state="open", kind="phase-gate"
    )
    runs.update(project, state.run, "test", decisions=[*runs.load_run(project, state.run).decisions, decision])
    assert gitops.current_branch(project) == SPRINT_BRANCH
    return resolution, state.run


def _base_branch_without_the_run_file(project, run_id):
    """Take the run file off the base branch and come back to the sprint branch: the close then leaves the sprint
    branch for a checkout that has no run file.
    """
    run_file = f".ccpr-state/runs/{run_id}.md"
    base = runs.load_run(project, run_id).sprint_base
    git(project, "checkout", "-q", base)
    git(project, "rm", "-q", "--", run_file)
    git(project, "commit", "-q", "-m", "drop the run file from the base")
    git(project, "checkout", "-q", SPRINT_BRANCH)
    assert (project / run_file).is_file()


def test_an_abort_on_the_sprint_branch_removes_the_worktree_of_the_run_and_keeps_its_branch(project):
    resolution, run_id = _worktree_run_on_its_sprint_branch(project)
    _base_branch_without_the_run_file(project, run_id)
    path = worktrees.run_worktree_path(project, run_id)
    assert path.is_dir()

    outcome = gate.decide(resolution, project, run_id, "decision-gate", "abort", config=CONFIG)

    assert outcome.sprint_close is not None
    assert not path.exists()
    assert gitops.branch_exists(project, f"run/{run_id}")
    assert outcome.worktree_close["worktree_removed"] is True and outcome.worktree_close["branch_kept"] is True


def test_an_ending_outcome_on_the_sprint_branch_cleans_up_from_the_state_read_before_the_close(project, monkeypatch):
    resolution, run_id = _worktree_run_on_its_sprint_branch(project)
    _base_branch_without_the_run_file(project, run_id)
    path = worktrees.run_worktree_path(project, run_id)

    def gate_passed_ending_the_run(_resolution, project_root, closing_run_id, **_kwargs):
        flow.close_leaving_the_sprint_branch(
            project_root,
            runs.load_run(project_root, closing_run_id),
            result="rejected",
            work_items_config=FILES_WORK_ITEMS_CONFIG,
            mirror="open",
        )
        return flow.RunFinished("rejected")

    monkeypatch.setattr(flow, "gate_passed", gate_passed_ending_the_run)

    closed, result, handoff, worktree_close = gate._advance(
        resolution, project, run_id, "phase", CONFIG, last_gate=None
    )

    assert (closed, result, handoff) == (True, "rejected", None)
    assert worktree_close["worktree_removed"] is True and worktree_close["branch_kept"] is True
    assert not path.exists() and gitops.branch_exists(project, f"run/{run_id}")
    assert gitops.current_branch(project) != SPRINT_BRANCH
    assert git(project, "worktree", "list", "--porcelain").count("worktree ") == 1


def test_an_abort_on_the_sprint_branch_whose_tracker_mirror_fails_still_removes_the_worktree(project, monkeypatch):
    resolution, run_id = _worktree_run_on_its_sprint_branch(project)
    _base_branch_without_the_run_file(project, run_id)
    path = worktrees.run_worktree_path(project, run_id)

    def tracker_is_down(provider, run_state, mirror, *_way_out):
        raise runs.WorkItemMirrorError("tracker is down")

    monkeypatch.setattr(runs, "_mirror_close", tracker_is_down)

    with pytest.raises(runs.WorkItemMirrorError) as raised:
        gate.decide(resolution, project, run_id, "decision-gate", "abort", config=CONFIG)

    told = str(raised.value)
    assert told.startswith("tracker is down. The run is closed on ")  # the sprint close's own text stays first
    assert ".. " not in told
    assert f". Its branch and worktree: removed worktree {path}; kept branch run/{run_id}" in told
    assert not path.exists() and gitops.branch_exists(project, f"run/{run_id}")
