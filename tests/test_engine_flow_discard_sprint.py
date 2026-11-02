"""`discard-sprint`: the third option of the per-sprint repeat decision. It records
the decision on the sprint branch, checks out the base branch and merges nothing.
"""

import subprocess
from types import SimpleNamespace

import pytest

from ccpr.engine import flow, gate, gitops, runs
from ccpr.engine.workitems.files import FilesWorkItemProvider
from ccpr.errors import EngineError
from ccpr.schema.run import Decision

from _engine_test_helpers import FILES_WORK_ITEMS_CONFIG, commit_all, git, init_repo
from test_engine_flow import _commit_on, _sprint_run_with_a_started_sprint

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


def _discard(resolution, project, run_id, decision_id, config=CONFIG):
    return gate.decide(resolution, project, run_id, decision_id, "discard-sprint", config=config)


def test_a_started_sprint_offers_discard_sprint_as_a_third_option(project, ccpr_root):
    _resolution, run_id, _decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)

    options = runs.load_run(project, run_id).decisions[0].options

    assert options == ["next-iteration", "phase-complete", "discard-sprint"]


def test_discard_sprint_checks_out_the_base_and_keeps_the_sprint_branch_with_the_decision_on_it(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    _commit_on(project, SPRINT_BRANCH, "built-in-the-sprint.md")
    sprint_tip_before = git(project, "rev-parse", SPRINT_BRANCH).strip()
    base_tip_before = git(project, "rev-parse", base).strip()
    base_log_before = git(project, "log", "--format=%H", base)

    _discard(resolution, project, run_id, decision_id)

    assert gitops.current_branch(project) == base
    assert git(project, "rev-parse", base).strip() == base_tip_before
    assert git(project, "log", "--format=%H", base) == base_log_before
    assert gitops.branch_exists(project, SPRINT_BRANCH)
    assert git(project, "rev-list", "--count", f"{sprint_tip_before}..{SPRINT_BRANCH}").strip() == "1"
    assert git(project, "rev-parse", f"{SPRINT_BRANCH}^").strip() == sprint_tip_before
    message = git(project, "log", "-1", "--format=%B", SPRINT_BRANCH, "--")
    assert message.splitlines()[0] == f"chore(ccpr): {run_id} decision"
    assert f"decision: {decision_id} -> discard-sprint" in message
    assert not (project / "built-in-the-sprint.md").exists()


def test_after_discard_sprint_the_run_on_the_base_has_no_sprint_and_no_decision(project, ccpr_root):
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)

    _discard(resolution, project, run_id, decision_id)

    on_base = runs.load_run(project, run_id)
    assert on_base.sprint is None and on_base.sprint_base is None
    assert on_base.decisions == [] and on_base.gate_passed is False


def test_discard_sprint_does_not_need_the_base_merged_into_the_sprint_branch(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    _commit_on(project, base, "moved-on-the-base.md")
    git(project, "checkout", "-q", SPRINT_BRANCH)

    _discard(resolution, project, run_id, decision_id)

    assert gitops.current_branch(project) == base
    assert gitops.branch_exists(project, SPRINT_BRANCH)


def _nothing_was_written(project, run_id, head, branch, refs):
    assert gitops.rev_parse_head(project) == head
    assert gitops.current_branch(project) == branch
    assert git(project, "for-each-ref") == refs
    assert [d.state for d in runs.load_run(project, run_id).decisions] == ["open"]


def _dirty_checkout(project, base):
    (project / "README.md").write_text("edited\n")


def _untracked_agent_memory(project, base):
    memory = project / ".claude" / "agent-memory" / "qa" / "new.md"
    memory.parent.mkdir(parents=True)
    memory.write_text("new\n")


def _base_branch_deleted(project, base):
    git(project, "branch", "-D", base)


def _other_branch(project, base):
    git(project, "checkout", "-q", "-b", "scratch")


def _detached_head(project, base):
    git(project, "checkout", "-q", "--detach")


def _merge_in_progress(project, base):
    (project / "CLASH.md").write_text("sprint side\n")
    commit_all(project, "clash on the sprint branch")
    git(project, "checkout", "-q", "-b", "other", base)
    (project / "CLASH.md").write_text("other side\n")
    commit_all(project, "clash on another branch")
    git(project, "checkout", "-q", SPRINT_BRANCH)
    subprocess.run(["git", "-C", str(project), "merge", "other"], capture_output=True, text=True)


@pytest.mark.parametrize(
    ("break_precondition", "error", "key_text"),
    [
        (_dirty_checkout, flow.SprintMergeRefusedError, "uncommitted changes"),
        (_untracked_agent_memory, flow.SprintMergeRefusedError, ".claude/agent-memory/qa/new.md"),
        (_base_branch_deleted, flow.SprintMergeRefusedError, "no longer exists"),
        (_other_branch, flow.SprintMergeRefusedError, "git checkout sprint/APP-Sprint-1"),
        (_detached_head, flow.SprintMergeRefusedError, "detached HEAD"),
        (_merge_in_progress, EngineError, "merge is in progress"),
    ],
    ids=["dirty", "agent-memory", "base-missing", "other-branch", "detached-head", "git-busy"],
)
def test_discard_sprint_is_refused_before_anything_is_written(
    project, ccpr_root, break_precondition, error, key_text
):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    break_precondition(project, base)
    head, branch = gitops.rev_parse_head(project), gitops.current_branch(project)
    refs = git(project, "for-each-ref")

    with pytest.raises(error) as caught:
        _discard(resolution, project, run_id, decision_id)

    assert key_text in str(caught.value)
    _nothing_was_written(project, run_id, head, branch, refs)


def test_a_refused_discard_sprint_names_discarding_not_merging(project, ccpr_root):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    _dirty_checkout(project, base)

    with pytest.raises(flow.SprintMergeRefusedError) as caught:
        _discard(resolution, project, run_id, decision_id)

    assert f"discarding checks out {base!r}" in str(caught.value)
    assert "merges" not in str(caught.value)


def test_discard_sprint_is_not_offered_and_refused_when_the_run_has_no_sprint(project, ccpr_root):
    from _engine_test_helpers import make_resolution

    resolution = make_resolution(
        "software-project", ["sprint"], step_groups={"sprint": [["iterate"]]}, repeats={"sprint": "per-sprint"}
    )
    state = runs.start(resolution, "software-project", project)
    flow.step_done(resolution, project, state.run, "iterate")
    flow.gate_passed(resolution, project, state.run)
    decision = runs.load_run(project, state.run).decisions[0]
    head = gitops.rev_parse_head(project)

    with pytest.raises(gate.GateError, match="'discard-sprint' is not one of decision"):
        _discard(resolution, project, state.run, decision.id)

    assert gitops.rev_parse_head(project) == head


def test_discard_sprint_is_refused_on_a_gate_decision(project, ccpr_root):
    resolution, run_id, _decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    gate_decision = Decision(
        id="decision-gate", question="retry?", options=["retry", "abort"], state="open", kind="phase-gate"
    )
    run_state = runs.load_run(project, run_id)
    runs.update(project, run_id, "test", decisions=[*run_state.decisions, gate_decision])
    head = gitops.rev_parse_head(project)

    with pytest.raises(gate.GateError, match="'discard-sprint' is not one of decision 'decision-gate'"):
        _discard(resolution, project, run_id, "decision-gate")

    assert gitops.rev_parse_head(project) == head


@pytest.mark.parametrize("cleared", ["sprint_base", "sprint"])
def test_discard_sprint_is_refused_when_the_run_lost_its_sprint_or_base_although_the_decision_offers_it(
    project, ccpr_root, cleared
):
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    runs.update(project, run_id, "test", **{cleared: None})
    head = gitops.rev_parse_head(project)

    with pytest.raises(flow.IllegalTransitionError, match="needs a sprint with a base branch"):
        _discard(resolution, project, run_id, decision_id)

    assert gitops.rev_parse_head(project) == head
    assert [d.state for d in runs.load_run(project, run_id).decisions] == ["open"]


def test_the_repeat_decision_recorder_does_not_read_discard_sprint_as_phase_complete(project, ccpr_root):
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    decision = runs.load_run(project, run_id).decisions[0]
    head = gitops.rev_parse_head(project)

    with pytest.raises(flow.IllegalTransitionError, match="discard-sprint"):
        flow.apply_repeat_decision(resolution, project, run_id, decision, "discard-sprint")

    assert gitops.rev_parse_head(project) == head


def test_a_failed_checkout_after_discard_sprint_was_recorded_says_what_state_the_repo_is_in(
    project, ccpr_root, monkeypatch
):
    base = gitops.current_branch(project)
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    real_run = gitops.run

    def run(repo_root, args, **kwargs):
        if args[:1] == ["checkout"]:
            raise gitops.GitError("git checkout failed: simulated")
        return real_run(repo_root, args, **kwargs)

    monkeypatch.setattr(gitops, "run", run)

    with pytest.raises(flow.SprintMergeIncompleteError) as caught:
        _discard(resolution, project, run_id, decision_id)

    message = str(caught.value)
    assert f"decision {decision_id} is recorded on {SPRINT_BRANCH}, but checking out {base!r} failed" in message
    assert "simulated" in message
    assert f"checked out now: {SPRINT_BRANCH!r}" in message
    assert f"Finish by hand: `git checkout {base}`" in message
    assert "merge" not in message.replace("merges", "")
    assert "nothing was undone" in message
    assert gitops.current_branch(project) == SPRINT_BRANCH
    assert runs.load_run(project, run_id).decisions[0].choice == "discard-sprint"


def _item_of_the_sprint(project, sprint, state, title):
    provider = FilesWorkItemProvider(project)
    item = provider.create_item(title=title, type="task", priority="medium", sprint=sprint, state=state)
    commit_all(project, f"add {title}")
    return item.fields.id


def test_discard_sprint_lists_the_sprint_items_the_tracker_reads_as_done(project, ccpr_root):
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    finished = _item_of_the_sprint(project, "APP Sprint 1", "done", "finished")
    _item_of_the_sprint(project, "APP Sprint 1", "open", "unfinished")
    _item_of_the_sprint(project, None, "done", "finished outside the sprint")

    outcome = _discard(resolution, project, run_id, decision_id)

    assert [item.fields.id for item in outcome.discarded.done_items] == [finished]
    assert outcome.discarded.sprint == "APP Sprint 1"
    assert outcome.discarded.branch == SPRINT_BRANCH
    assert outcome.discarded.base == gitops.current_branch(project)


def test_discard_sprint_lists_nothing_for_a_sprint_without_finished_items(project, ccpr_root):
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)

    outcome = _discard(resolution, project, run_id, decision_id)

    assert outcome.discarded.done_items == []


def test_discard_sprint_lists_the_done_items_of_the_youtrack_provider(project, ccpr_root, monkeypatch):
    from ccpr.engine import workitems
    from ccpr.engine.workitems.youtrack import YouTrackWorkItemProvider
    from ccpr.schema.config import WorkItemsConfig
    from test_engine_workitems_youtrack import _FakeYouTrack, make_config

    tracker = _FakeYouTrack()
    monkeypatch.setattr(
        workitems,
        "YouTrackWorkItemProvider",
        lambda root, config: YouTrackWorkItemProvider(root, config, token=tracker.token, request_json=tracker),
    )
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    provider = YouTrackWorkItemProvider(project, make_config(), token=tracker.token, request_json=tracker)
    sprint = provider.create_sprint("TESTPROJ Sprint 1")
    finished = provider.create_item(title="finished", type="task", priority="medium", sprint=sprint.name, state="done")
    provider.create_item(title="unfinished", type="task", priority="medium", sprint=sprint.name, state="open")
    config = SimpleNamespace(work_items=WorkItemsConfig(provider="youtrack", youtrack=make_config()))
    runs.update(project, run_id, "test", sprint=sprint.name)
    git(project, "branch", "-m", SPRINT_BRANCH, gitops.sprint_branch(sprint.name))

    outcome = _discard(resolution, project, run_id, decision_id, config=config)

    assert [item.fields.id for item in outcome.discarded.done_items] == [finished.fields.id]


def test_discard_sprint_without_work_items_config_is_refused_before_anything_is_written(project, ccpr_root):
    resolution, run_id, decision_id = _sprint_run_with_a_started_sprint(project, ccpr_root)
    head, branch = gitops.rev_parse_head(project), gitops.current_branch(project)
    refs = git(project, "for-each-ref")

    with pytest.raises(gate.WorkItemsUnavailableError, match="discard-sprint lists the sprint's finished items"):
        _discard(resolution, project, run_id, decision_id, config=None)

    _nothing_was_written(project, run_id, head, branch, refs)
