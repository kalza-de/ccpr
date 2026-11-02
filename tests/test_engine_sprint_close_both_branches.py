"""`decide <id> abort` and `runs abandon` on the sprint branch close the run on both
branches: on `sprint/<n>` as always, then on the base branch, which is checked out.
"""

import subprocess
from types import SimpleNamespace

import pytest

from ccpr.engine import flow, gate, gitops, runs
from ccpr.schema.run import Decision

from _engine_test_helpers import FILES_WORK_ITEMS_CONFIG, commit_all, git, init_repo, make_resolution, make_work_item
from test_engine_flow import _ignore_state_locks

SPRINT_BRANCH = "sprint/APP-Sprint-1"
CONFIG = SimpleNamespace(work_items=FILES_WORK_ITEMS_CONFIG)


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


class RecordingProvider:
    """The real provider, with every `set_state` call recorded."""

    def __init__(self, real):
        self._real = real
        self.set_states = []

    def set_state(self, item_id, state):
        self.set_states.append((item_id, state))
        return self._real.set_state(item_id, state)

    def __getattr__(self, name):
        return getattr(self._real, name)


@pytest.fixture
def tracker(monkeypatch):
    """Every provider the engine resolves while closing, recorded."""
    providers = []
    real = runs._work_items_provider

    def resolve(*args, **kwargs):
        provider = RecordingProvider(real(*args, **kwargs))
        providers.append(provider)
        return provider

    monkeypatch.setattr(runs, "_work_items_provider", resolve)
    return providers


def _sprint_run(project):
    """A run with a work item, a started sprint (checkout on its branch) and an open gate decision."""
    _ignore_state_locks(project)
    item = make_work_item(project, state="open")
    commit_all(project, "work item")
    resolution = make_resolution(
        "software-project",
        ["sprint"],
        step_groups={"sprint": [["iterate"]]},
        repeats={"sprint": "per-sprint"},
        work_item_mode="optional",
    )
    state = runs.start(resolution, "software-project", project, work_item=item, work_items_config=FILES_WORK_ITEMS_CONFIG)
    runs.start_sprint(resolution, project, state.run, work_items_config=FILES_WORK_ITEMS_CONFIG, project_key="APP")
    gate_decision = Decision(
        id="decision-gate", question="retry?", options=["retry", "abort"], state="open", kind="phase-gate"
    )
    run_state = runs.load_run(project, state.run)
    runs.update(project, state.run, "test", decisions=[*run_state.decisions, gate_decision])
    return resolution, state.run, item


def _abort(resolution, project, run_id):
    return gate.decide(resolution, project, run_id, "decision-gate", "abort", config=CONFIG)


def _abandon(resolution, project, run_id):
    return runs.abandon(project, run_id, "changed my mind", work_items_config=FILES_WORK_ITEMS_CONFIG)


def _run_file_on(project, branch, run_id):
    text = git(project, "show", f"{branch}:.ccpr-state/runs/{run_id}.md")
    return text


def _run_file_commit_message(project, branch, run_id):
    return git(project, "log", "-1", "--format=%B", branch, "--", f".ccpr-state/runs/{run_id}.md")


def _assert_closed_on_both_branches(project, run_id, item, base, providers, base_tip_before, result):
    assert gitops.current_branch(project) == base
    assert gitops.branch_exists(project, SPRINT_BRANCH)
    for branch in (base, SPRINT_BRANCH):
        shown = _run_file_on(project, branch, run_id)
        assert "status: closed" in shown
    assert runs.load_run(project, run_id).status == "closed"
    assert git(project, "rev-list", "--count", f"{base_tip_before}..{base}").strip() == "1"
    base_message = _run_file_commit_message(project, base, run_id)
    sprint_message = _run_file_commit_message(project, SPRINT_BRANCH, run_id)
    assert f"result: {result}" in base_message and f"result: {result}" in sprint_message
    assert base_message.splitlines()[0] == sprint_message.splitlines()[0]
    mirrored = [call for provider in providers for call in provider.set_states]
    assert mirrored == [(item, "open")]


def test_abort_on_the_sprint_branch_closes_the_run_on_both_branches(project, ccpr_root, tracker):
    base = gitops.current_branch(project)
    resolution, run_id, item = _sprint_run(project)
    tracker.clear()  # what the setup mirrored does not count
    base_tip_before = git(project, "rev-parse", base).strip()

    _abort(resolution, project, run_id)

    _assert_closed_on_both_branches(project, run_id, item, base, tracker, base_tip_before, "aborted")
    assert "decision: decision-gate -> abort" in _run_file_commit_message(project, SPRINT_BRANCH, run_id)


def test_abandon_on_the_sprint_branch_closes_the_run_on_both_branches(project, ccpr_root, tracker):
    base = gitops.current_branch(project)
    resolution, run_id, item = _sprint_run(project)
    tracker.clear()  # what the setup mirrored does not count
    base_tip_before = git(project, "rev-parse", base).strip()

    _abandon(resolution, project, run_id)

    _assert_closed_on_both_branches(project, run_id, item, base, tracker, base_tip_before, "abandoned")
    assert "reason: changed my mind" in _run_file_commit_message(project, base, run_id)
