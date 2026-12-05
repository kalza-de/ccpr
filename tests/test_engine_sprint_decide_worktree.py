"""The human's decision on a sprint built in its own worktree (`gate.decide` for a `repeat` decision):
`next-iteration` and `phase-complete` merge `sprint/<name>` into the base branch from the main checkout, record the
decision there, then remove the worktree and delete the branch; `discard-sprint` merges nothing and keeps the branch;
an abort closes the run and removes the worktree.
"""

import re
import shutil
from types import SimpleNamespace

import pytest

from _sprint_test_helpers import add_sprint
from ccpr.engine import flow, gate, gitops, landing, runs, worktrees
from ccpr.engine.workitems.files import FilesWorkItemProvider
from ccpr.schema.run import Decision

from _engine_test_helpers import FILES_WORK_ITEMS_CONFIG, commit_all, git, init_repo, make_resolution
from test_engine_flow import _ignore_state_locks

BRANCH = "sprint/APP-Sprint-1"
CONFIG = SimpleNamespace(work_items=FILES_WORK_ITEMS_CONFIG)


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    _ignore_state_locks(root)
    return root


def _sprint_run(project, phase_ids=("sprint",)):
    """`(resolution, run id, repeat decision id)` of a run whose sprint `APP Sprint 1` lives in its worktree and
    whose gate passed, so the repeat decision is open.
    """
    resolution = make_resolution(
        "software-project",
        list(phase_ids),
        step_groups={"sprint": [["iterate"]]},
        repeats={"sprint": "per-sprint"},
    )
    state = runs.start(resolution, "software-project", project)
    runs.start_sprint(resolution, project, state.run, work_items_config=FILES_WORK_ITEMS_CONFIG, project_key="APP")
    flow.step_done(resolution, project, state.run, "iterate")
    flow.gate_passed(resolution, project, state.run)
    return resolution, state.run, runs.load_run(project, state.run).decisions[0].id


def _wt(project, run_id):
    return worktrees.run_worktree_path(project, run_id)


def _commit(tree, name, text="x\n"):
    (tree / name).write_text(text)
    git(tree, "add", "--", name)
    git(tree, "commit", "-q", "-m", f"add {name}")
    return git(tree, "rev-parse", "HEAD").strip()


def _decide(resolution, project, run_id, decision_id, option):
    return gate.decide(resolution, project, run_id, decision_id, option, config=CONFIG)


def _subjects(project, limit=6):
    return git(project, "log", f"-{limit}", "--format=%s").splitlines()


def test_next_iteration_merges_the_sprint_branch_into_the_base_branch_from_the_main_checkout(project):
    resolution, run_id, decision_id = _sprint_run(project)
    built = _commit(_wt(project, run_id), "built.txt")

    outcome = _decide(resolution, project, run_id, decision_id, "next-iteration")

    assert gitops.current_branch(project) == "main"
    assert (project / "built.txt").exists()
    assert gitops.is_ancestor(project, built, "main")
    merge = next(line for line in git(project, "log", "--merges", "--format=%H").split())
    assert len(git(project, "log", "-1", "--format=%P", merge).split()) == 2
    message = git(project, "log", "-1", "--format=%B", merge).splitlines()
    assert message[0] == f"Merge branch '{BRANCH}' into main"
    assert f"run: {run_id}" in message and "sprint: APP Sprint 1" in message
    assert outcome.run_state.iteration == 1 and outcome.run_state.sprint is None


def test_the_merge_comes_first_then_the_decision_is_recorded_on_the_base_branch(project):
    resolution, run_id, decision_id = _sprint_run(project)
    _commit(_wt(project, run_id), "built.txt")

    _decide(resolution, project, run_id, decision_id, "next-iteration")

    subjects = _subjects(project, 2)
    assert subjects[0] == f"chore(ccpr): {run_id} decision"
    assert subjects[1] == f"Merge branch '{BRANCH}' into main"


def test_after_the_merge_the_worktree_is_removed_without_force_and_the_merged_branch_deleted(project):
    resolution, run_id, decision_id = _sprint_run(project)
    _commit(_wt(project, run_id), "built.txt")

    outcome = _decide(resolution, project, run_id, decision_id, "next-iteration")

    closure = outcome.worktree_close
    assert (closure["branch"], closure["worktree"]) == (BRANCH, str(_wt(project, run_id)))
    assert (closure["integration_branch"], closure["worktree_removed"], closure["branch_deleted"]) == (
        "main",
        True,
        True,
    )
    assert closure["merge_commit"] == git(project, "log", "--merges", "-1", "--format=%H").strip()
    assert closure["left"] == []
    assert not _wt(project, run_id).exists() and not gitops.branch_exists(project, BRANCH)


def test_the_run_file_on_the_base_branch_has_no_sprint_record_any_more(project):
    resolution, run_id, decision_id = _sprint_run(project)

    _decide(resolution, project, run_id, decision_id, "next-iteration")

    recorded = runs.load_run(project, run_id)
    assert (recorded.sprint, recorded.sprint_base, recorded.sprint_worktree) == (None, None, False)
    assert recorded.worktree_iteration_content_base is None
    assert "sprint_worktree" not in (project / ".ccpr-state" / "runs" / f"{run_id}.md").read_text()


def test_the_next_sprint_gets_a_new_worktree_at_the_same_path(project):
    resolution, run_id, decision_id = _sprint_run(project)
    _decide(resolution, project, run_id, decision_id, "next-iteration")

    second = runs.start_sprint(
        resolution, project, run_id, work_items_config=FILES_WORK_ITEMS_CONFIG, project_key="APP"
    )

    assert second.sprint == "APP Sprint 2" and second.sprint_worktree is True
    assert gitops.current_branch(_wt(project, run_id)) == "sprint/APP-Sprint-2"


def test_phase_complete_of_the_last_phase_merges_and_clears_the_sprint_record(project):
    resolution, run_id, decision_id = _sprint_run(project)
    _commit(_wt(project, run_id), "built.txt")

    outcome = _decide(resolution, project, run_id, decision_id, "phase-complete")

    recorded = runs.load_run(project, run_id)
    assert (recorded.sprint, recorded.sprint_base, recorded.sprint_worktree) == (None, None, False)
    assert recorded.worktree_iteration_content_base is None
    assert recorded.decisions[0].choice == "phase-complete"
    assert outcome.worktree_close["branch_deleted"] is True and (project / "built.txt").exists()


def test_phase_complete_into_a_next_phase_clears_the_sprint_record_and_enters_the_phase(project):
    resolution, run_id, decision_id = _sprint_run(project, ("sprint", "retro"))

    outcome = _decide(resolution, project, run_id, decision_id, "phase-complete")

    assert outcome.run_state.phase == "retro"
    assert outcome.run_state.sprint_worktree is False and not _wt(project, run_id).exists()


def test_a_sprint_without_commits_of_its_own_has_nothing_to_merge_and_still_cleans_up(project):
    resolution, run_id, decision_id = _sprint_run(project)

    outcome = _decide(resolution, project, run_id, decision_id, "next-iteration")

    assert outcome.worktree_close["merge_commit"] is None
    assert git(project, "log", "--merges", "--format=%H").strip() == ""
    assert not _wt(project, run_id).exists() and not gitops.branch_exists(project, BRANCH)


# -- refusals before anything is written -----------------------------------------------------------------------------


def _detach(project, _run_id):
    git(project, "checkout", "-q", "--detach")


def _other_branch(project, _run_id):
    git(project, "checkout", "-q", "-b", "elsewhere")


def _dirty_main(project, _run_id):
    (project / "README.md").write_text("changed\n")


def _dirty_worktree(project, run_id):
    (_wt(project, run_id) / "dirty.txt").write_text("x\n")


def _wrong_checkout_in_worktree(project, run_id):
    git(_wt(project, run_id), "switch", "-q", "-c", "elsewhere")


def _merge_in_progress_in_worktree(project, run_id):
    _commit(_wt(project, run_id), "shared.txt", "sprint side\n")
    _commit(project, "shared.txt", "main side\n")
    import subprocess

    subprocess.run(["git", "-C", str(_wt(project, run_id)), "merge", "main"], capture_output=True, text=True)


def _missing_worktree(project, run_id):
    git(_wt(project, run_id), "switch", "-q", "--detach")
    shutil.rmtree(_wt(project, run_id))


@pytest.mark.parametrize(
    "prepare, message",
    [
        (_detach, "detached HEAD, not on 'main', the branch the sprint started from"),
        (_other_branch, "the main checkout is on 'elsewhere', not on 'main', the branch the sprint started from"),
        (_dirty_main, "the main checkout has uncommitted changes -- commit or stash them first"),
        (_dirty_worktree, "uncommitted changes: dirty.txt"),
        (_wrong_checkout_in_worktree, f"not {BRANCH}"),
        (_merge_in_progress_in_worktree, "a merge is in progress in"),
        (_missing_worktree, "is missing"),
    ],
    ids=[
        "detached",
        "other-branch",
        "dirty-main",
        "dirty-worktree",
        "wrong-checkout",
        "merge-in-progress",
        "missing-worktree",
    ],
)
@pytest.mark.parametrize("option", ["next-iteration", "phase-complete"])
def test_a_decision_is_refused_with_nothing_written_when_the_merge_would_not_be_clean(
    project, prepare, message, option
):
    resolution, run_id, decision_id = _sprint_run(project)
    prepare(project, run_id)
    head, branch = git(project, "rev-parse", "HEAD").strip(), gitops.current_branch(project)
    sprint_tip = git(project, "rev-parse", BRANCH).strip()

    with pytest.raises(flow.SprintMergeRefusedError, match=message) as refusal:
        _decide(resolution, project, run_id, decision_id, option)

    assert f"deciding merges {BRANCH} into 'main'" in str(refusal.value)
    assert git(project, "rev-parse", "HEAD").strip() == head and gitops.current_branch(project) == branch
    assert git(project, "rev-parse", BRANCH).strip() == sprint_tip
    assert [d.state for d in runs.load_run(project, run_id).decisions] == ["open"]


def test_a_decision_in_the_middle_of_a_git_operation_is_refused_by_git_busy_state(project):
    resolution, run_id, decision_id = _sprint_run(project)
    _commit(project, "side.txt", "main\n")
    side = gitops.current_branch(project)
    git(project, "checkout", "-q", "-b", "other", "HEAD~1")
    _commit(project, "side.txt", "other\n")
    git(project, "checkout", "-q", side)
    import subprocess

    subprocess.run(["git", "-C", str(project), "merge", "other"], capture_output=True, text=True)

    with pytest.raises(gitops.GitError, match="merge"):
        _decide(resolution, project, run_id, decision_id, "next-iteration")

    assert [d.state for d in runs.load_run(project, run_id).decisions] == ["open"]


def test_a_merge_that_conflicts_is_aborted_and_nothing_is_recorded_or_removed(project):
    resolution, run_id, decision_id = _sprint_run(project)
    _commit(_wt(project, run_id), "shared.txt", "sprint side\n")
    _commit(project, "shared.txt", "main side\n")

    with pytest.raises(landing.RunMergeError, match="conflicts in shared.txt") as refusal:
        _decide(resolution, project, run_id, decision_id, "next-iteration")

    assert "run `ccpr runs land`" in str(refusal.value) and "then decide again" in str(refusal.value)
    assert not (project / ".git" / "MERGE_HEAD").exists()
    assert _wt(project, run_id).is_dir() and gitops.branch_exists(project, BRANCH)
    assert [d.state for d in runs.load_run(project, run_id).decisions] == ["open"]


# -- a failure after the merge never undoes it ------------------------------------------------------------------------


def test_a_decision_that_cannot_be_recorded_after_the_merge_keeps_the_merge_and_can_be_decided_again(
    project, monkeypatch
):
    resolution, run_id, decision_id = _sprint_run(project)
    built = _commit(_wt(project, run_id), "built.txt")

    def fail(*_args, **_kwargs):
        raise runs.RunFileError("disk full")

    with monkeypatch.context() as patched:
        patched.setattr(flow, "record_repeat_decision", fail)
        with pytest.raises(flow.SprintMergeIncompleteError) as caught:
            _decide(resolution, project, run_id, decision_id, "next-iteration")

    message = str(caught.value)
    merge = git(project, "log", "--merges", "-1", "--format=%H").strip()
    assert f"decision {decision_id} could not be recorded: disk full" in message
    assert f"{BRANCH} is merged into main ({merge})" in message and "decide again" in message
    assert gitops.is_ancestor(project, built, "main")
    assert _wt(project, run_id).is_dir() and gitops.branch_exists(project, BRANCH)

    _decide(resolution, project, run_id, decision_id, "next-iteration")

    assert git(project, "log", "--merges", "--format=%H").split() == [merge]
    assert runs.load_run(project, run_id).sprint is None and not _wt(project, run_id).exists()


def test_a_worktree_that_cannot_be_removed_after_the_merge_is_named_and_the_decision_stays(project, monkeypatch):
    resolution, run_id, decision_id = _sprint_run(project)
    _commit(_wt(project, run_id), "built.txt")
    real_run = gitops.run

    def run(repo_root, args, **kwargs):
        if args[:2] == ["worktree", "remove"]:
            raise gitops.GitError("simulated: worktree is locked")
        return real_run(repo_root, args, **kwargs)

    monkeypatch.setattr(gitops, "run", run)

    outcome = _decide(resolution, project, run_id, decision_id, "next-iteration")

    closure = outcome.worktree_close
    assert closure["worktree_removed"] is False and closure["branch_deleted"] is False
    assert [item["what"] for item in closure["left"]] == [f"the worktree {_wt(project, run_id)}", f"branch {BRANCH}"]
    assert runs.load_run(project, run_id).iteration == 1
    assert (project / "built.txt").exists() and _wt(project, run_id).is_dir()


# -- discard-sprint ----------------------------------------------------------------------------------------------------


def test_discard_sprint_merges_nothing_removes_the_worktree_and_keeps_the_sprint_branch(project):
    resolution, run_id, decision_id = _sprint_run(project)
    built = _commit(_wt(project, run_id), "built.txt")
    head = git(project, "rev-parse", "HEAD").strip()

    outcome = _decide(resolution, project, run_id, decision_id, "discard-sprint")

    assert not (project / "built.txt").exists()
    assert git(project, "log", "--merges", "--format=%H").strip() == ""
    assert git(project, "rev-list", "--count", f"{head}..HEAD").strip() == "1"  # the decision commit only
    assert not _wt(project, run_id).exists()
    assert git(project, "rev-parse", BRANCH).strip() == built
    discarded = outcome.discarded
    assert (discarded.sprint, discarded.branch, discarded.base) == ("APP Sprint 1", BRANCH, "main")
    closure = outcome.worktree_close
    assert (closure["branch"], closure["worktree_removed"], closure["branch_kept"]) == (BRANCH, True, True)
    assert closure["delete_branch"].endswith(f"branch -D {BRANCH}")


def test_after_discard_sprint_the_run_starts_the_iteration_again_without_a_sprint(project):
    resolution, run_id, decision_id = _sprint_run(project)

    _decide(resolution, project, run_id, decision_id, "discard-sprint")

    recorded = runs.load_run(project, run_id)
    assert (recorded.sprint, recorded.sprint_base, recorded.sprint_worktree) == (None, None, False)
    assert (recorded.iteration, recorded.steps_done, recorded.gate_passed) == (0, [], False)
    assert [(d.state, d.choice) for d in recorded.decisions] == [("decided", "discard-sprint")]
    assert recorded.worktree_iteration_content_base is None


def test_a_discarded_sprint_can_be_started_again_with_the_next_sprint_name(project):
    resolution, run_id, decision_id = _sprint_run(project)
    _decide(resolution, project, run_id, decision_id, "discard-sprint")

    again = runs.start_sprint(resolution, project, run_id, work_items_config=FILES_WORK_ITEMS_CONFIG, project_key="APP")

    assert again.sprint == "APP Sprint 2" and _wt(project, run_id).is_dir()


def test_discard_sprint_refuses_while_the_tracker_cannot_list_the_done_items(project, monkeypatch):
    resolution, run_id, decision_id = _sprint_run(project)
    head = git(project, "rev-parse", "HEAD").strip()

    def unreachable(_sprint):
        raise gate.GateError("tracker unreachable")

    monkeypatch.setattr(gate, "_done_items_of_sprint", lambda *_a, **_k: unreachable)

    with pytest.raises(gate.GateError, match="tracker unreachable"):
        _decide(resolution, project, run_id, decision_id, "discard-sprint")

    assert git(project, "rev-parse", "HEAD").strip() == head and _wt(project, run_id).is_dir()


def test_discard_sprint_keeps_a_worktree_with_uncommitted_work_and_names_it(project):
    resolution, run_id, decision_id = _sprint_run(project)
    (_wt(project, run_id) / "wip.txt").write_text("unfinished\n")

    outcome = _decide(resolution, project, run_id, decision_id, "discard-sprint")

    assert [item["what"] for item in outcome.worktree_close["left"]] == [f"the worktree {_wt(project, run_id)}"]
    assert outcome.worktree_close["worktree_removed"] is False
    assert (_wt(project, run_id) / "wip.txt").exists()


def test_a_started_sprint_offers_discard_sprint_as_a_third_option(project):
    _resolution, run_id, _decision_id = _sprint_run(project)

    options = runs.load_run(project, run_id).decisions[0].options

    assert options == ["next-iteration", "phase-complete", "discard-sprint"]


def test_discard_sprint_is_not_offered_and_refused_when_the_run_has_no_sprint(project):
    resolution = make_resolution(
        "software-project", ["sprint"], step_groups={"sprint": [["iterate"]]}, repeats={"sprint": "per-sprint"}
    )
    state = runs.start(resolution, "software-project", project)
    flow.step_done(resolution, project, state.run, "iterate")
    flow.gate_passed(resolution, project, state.run)
    decision = runs.load_run(project, state.run).decisions[0]
    head = git(project, "rev-parse", "HEAD").strip()

    with pytest.raises(gate.GateError, match="'discard-sprint' is not one of decision"):
        _decide(resolution, project, state.run, decision.id, "discard-sprint")

    assert git(project, "rev-parse", "HEAD").strip() == head


def test_discard_sprint_is_refused_on_a_gate_decision(project):
    resolution, run_id, _decision_id = _sprint_run(project)
    gate_decision = Decision(
        id="decision-gate", question="retry?", options=["retry", "abort"], state="open", kind="phase-gate"
    )
    run_state = runs.load_run(project, run_id)
    runs.update(project, run_id, "test", decisions=[*run_state.decisions, gate_decision])
    head = git(project, "rev-parse", "HEAD").strip()

    with pytest.raises(gate.GateError, match="'discard-sprint' is not one of decision 'decision-gate'"):
        _decide(resolution, project, run_id, "decision-gate", "discard-sprint")

    assert git(project, "rev-parse", "HEAD").strip() == head


def _item_of_the_sprint(project, sprint, state, title):
    provider = FilesWorkItemProvider(project)
    item = provider.create_item(title=title, type="task", priority="medium", sprint=sprint, state=state)
    commit_all(project, f"add {title}")
    return item.fields.id


def test_discard_sprint_lists_the_sprint_items_the_tracker_reads_as_done(project):
    resolution, run_id, decision_id = _sprint_run(project)
    finished = _item_of_the_sprint(project, "APP Sprint 1", "done", "finished")
    _item_of_the_sprint(project, "APP Sprint 1", "open", "unfinished")
    _item_of_the_sprint(project, None, "done", "finished outside the sprint")

    outcome = _decide(resolution, project, run_id, decision_id, "discard-sprint")

    assert [item.fields.id for item in outcome.discarded.done_items] == [finished]


def test_discard_sprint_lists_nothing_for_a_sprint_without_finished_items(project):
    resolution, run_id, decision_id = _sprint_run(project)

    outcome = _decide(resolution, project, run_id, decision_id, "discard-sprint")

    assert outcome.discarded.done_items == []


def test_discard_sprint_lists_the_done_items_of_the_youtrack_provider(project, monkeypatch):
    from ccpr.engine.workitems.youtrack import YouTrackWorkItemProvider
    from ccpr.schema.config import WorkItemsConfig
    from _youtrack_fake import _FakeYouTrack, make_config

    tracker = _FakeYouTrack()
    monkeypatch.setattr(
        YouTrackWorkItemProvider,
        "from_config",
        classmethod(
            lambda cls, root, config, *, project_key=None: cls(
                root, config.youtrack, token=tracker.token, request_json=tracker
            )
        ),
    )
    resolution, run_id, decision_id = _sprint_run(project)
    provider = YouTrackWorkItemProvider(project, make_config(), token=tracker.token, request_json=tracker)
    sprint = add_sprint(provider, "TESTPROJ Sprint 1")
    finished = provider.create_item(title="finished", type="task", priority="medium", sprint=sprint.name, state="done")
    provider.create_item(title="unfinished", type="task", priority="medium", sprint=sprint.name, state="open")
    config = SimpleNamespace(work_items=WorkItemsConfig(provider="youtrack", youtrack=make_config()))
    runs.update(project, run_id, "test", sprint=sprint.name)

    outcome = gate.decide(resolution, project, run_id, decision_id, "discard-sprint", config=config)

    assert [item.fields.id for item in outcome.discarded.done_items] == [finished.fields.id]


def test_discard_sprint_without_work_items_config_is_refused_before_anything_is_written(project):
    resolution, run_id, decision_id = _sprint_run(project)
    head = git(project, "rev-parse", "HEAD").strip()

    with pytest.raises(gate.WorkItemsUnavailableError, match="discard-sprint lists the sprint's finished items"):
        gate.decide(resolution, project, run_id, decision_id, "discard-sprint", config=None)

    assert git(project, "rev-parse", "HEAD").strip() == head and _wt(project, run_id).is_dir()
    assert [d.state for d in runs.load_run(project, run_id).decisions] == ["open"]


# -- abort -------------------------------------------------------------------------------------------------------------


def _open_abort_decision(project, run_id):
    decision = Decision(
        id="decision-gate", question="retry?", options=["retry", "abort"], state="open", kind="phase-gate"
    )
    runs.update(project, run_id, "test", decisions=[*runs.load_run(project, run_id).decisions, decision])


def test_an_abort_closes_the_run_removes_the_sprint_worktree_and_keeps_the_branch(project):
    resolution, run_id, _decision_id = _sprint_run(project)
    _open_abort_decision(project, run_id)

    outcome = gate.decide(resolution, project, run_id, "decision-gate", "abort", config=CONFIG)

    assert not _wt(project, run_id).exists() and gitops.branch_exists(project, BRANCH)
    closure = outcome.worktree_close
    assert (closure["branch"], closure["worktree_removed"], closure["branch_kept"]) == (BRANCH, True, True)
    assert runs.list_open(project).runs == []


@pytest.mark.parametrize(
    "prepare, fragment",
    [
        (_detach, "`git -C {root} checkout main`, then decide again"),
        (_other_branch, "`git -C {root} checkout main`, then decide again"),
        (_dirty_main, "commit or stash them first, then decide again"),
        (_dirty_worktree, "or discard them, then decide again"),
    ],
    ids=["detached", "other-branch", "dirty-main", "dirty-worktree"],
)
def test_the_refusal_names_the_way_out_and_it_works(project, prepare, fragment):
    resolution, run_id, decision_id = _sprint_run(project)
    prepare(project, run_id)

    with pytest.raises(flow.SprintMergeRefusedError, match=re.escape(fragment.replace("{root}", str(project)))):
        _decide(resolution, project, run_id, decision_id, "next-iteration")
    (project / "README.md").write_text("project\n")  # the way out: the checkout is clean again ...
    if gitops.current_branch(project) != "main":
        git(project, "checkout", "-q", "main")  # ... and back on the base branch
    git(project, "checkout", "-q", "--", "README.md")
    (_wt(project, run_id) / "dirty.txt").unlink(missing_ok=True)

    outcome = _decide(resolution, project, run_id, decision_id, "next-iteration")

    assert outcome.run_state.iteration == 1


def test_a_decision_that_cannot_be_recorded_for_a_sprint_already_in_the_base_branch_says_so(project, monkeypatch):
    resolution, run_id, decision_id = _sprint_run(project)

    def fail(*_args, **_kwargs):
        raise runs.RunFileError("disk full")

    monkeypatch.setattr(flow, "record_repeat_decision", fail)
    with pytest.raises(flow.SprintMergeIncompleteError) as caught:
        _decide(resolution, project, run_id, decision_id, "next-iteration")

    assert f"{BRANCH} is already in main and the merge stays" in str(caught.value)


def test_discard_sprint_in_the_middle_of_a_git_operation_is_refused_by_git_busy_state(project, monkeypatch):
    resolution, run_id, decision_id = _sprint_run(project)

    def recorded_anyway(*_args, **_kwargs):
        raise AssertionError("the decision must be refused before anything is recorded")

    monkeypatch.setattr(flow, "record_repeat_decision", recorded_anyway)
    _commit(project, "side.txt", "main\n")
    side = gitops.current_branch(project)
    git(project, "checkout", "-q", "-b", "other", "HEAD~1")
    _commit(project, "side.txt", "other\n")
    git(project, "checkout", "-q", side)
    import subprocess

    subprocess.run(["git", "-C", str(project), "merge", "other"], capture_output=True, text=True)

    with pytest.raises(gitops.GitError, match="merge"):
        _decide(resolution, project, run_id, decision_id, "discard-sprint")

    assert [d.state for d in runs.load_run(project, run_id).decisions] == ["open"]
    assert _wt(project, run_id).is_dir()


@pytest.mark.parametrize(
    "prepare, where",
    [(_detach, "detached HEAD"), (_other_branch, "the main checkout is on 'elsewhere'")],
    ids=["detached", "other-branch"],
)
def test_discard_sprint_off_the_base_branch_is_refused_with_nothing_written(project, prepare, where):
    resolution, run_id, decision_id = _sprint_run(project)
    prepare(project, run_id)
    head, branch = git(project, "rev-parse", "HEAD").strip(), gitops.current_branch(project)
    run_file = project / ".ccpr-state" / "runs" / f"{run_id}.md"
    run_file_before = run_file.read_text()

    with pytest.raises(flow.SprintMergeRefusedError) as refusal:
        _decide(resolution, project, run_id, decision_id, "discard-sprint")

    assert str(refusal.value) == (
        f"{where}, not on 'main', the branch the sprint started from -- check it out with "
        f"`git -C {project} checkout main`, then decide again; deciding records the decision on 'main'"
    )
    assert git(project, "rev-parse", "HEAD").strip() == head and gitops.current_branch(project) == branch
    assert run_file.read_text() == run_file_before
    assert [d.state for d in runs.load_run(project, run_id).decisions] == ["open"]
    assert _wt(project, run_id).is_dir() and gitops.branch_exists(project, BRANCH)


def test_discard_sprint_off_the_base_branch_adds_no_commit_to_either_branch(project):
    resolution, run_id, decision_id = _sprint_run(project)
    _other_branch(project, run_id)
    counts = {name: git(project, "rev-list", "--count", name).strip() for name in ("main", "elsewhere", BRANCH)}

    with pytest.raises(flow.SprintMergeRefusedError):
        _decide(resolution, project, run_id, decision_id, "discard-sprint")

    assert counts == {name: git(project, "rev-list", "--count", name).strip() for name in counts}


@pytest.mark.parametrize("dirty", [_dirty_worktree, _dirty_main], ids=["dirty-worktree", "dirty-main"])
def test_discard_sprint_still_works_with_uncommitted_work_in_either_checkout(project, dirty):
    resolution, run_id, decision_id = _sprint_run(project)
    dirty(project, run_id)

    outcome = _decide(resolution, project, run_id, decision_id, "discard-sprint")

    assert outcome.discarded is not None and outcome.run_state.sprint is None
    assert gitops.branch_exists(project, BRANCH)


# -- ccpr runs abandon during a sprint -----------------------------------------------------------------------------------


def test_abandoning_a_run_during_its_sprint_removes_the_worktree_keeps_the_branch(project):
    _resolution, run_id, _decision_id = _sprint_run(project)

    outcome = runs.abandon(project, run_id, "no longer needed", work_items_config=FILES_WORK_ITEMS_CONFIG)

    assert outcome.closed is True
    closure = outcome.worktree_close
    assert (closure["branch"], closure["worktree_removed"], closure["branch_kept"]) == (BRANCH, True, True)
    assert not _wt(project, run_id).exists() and gitops.branch_exists(project, BRANCH)


def test_abandoning_a_run_whose_sprint_worktree_has_uncommitted_work_keeps_it_and_names_it(project):
    _resolution, run_id, _decision_id = _sprint_run(project)
    (_wt(project, run_id) / "wip.txt").write_text("unfinished\n")

    outcome = runs.abandon(project, run_id, "no longer needed", work_items_config=FILES_WORK_ITEMS_CONFIG)

    assert [item["what"] for item in outcome.worktree_close["left"]] == [f"the worktree {_wt(project, run_id)}"]
    assert (_wt(project, run_id) / "wip.txt").exists()


def test_next_iteration_names_the_remote_delete_of_the_sprint_branch_when_it_has_an_upstream(project, tmp_path):
    resolution, run_id, decision_id = _sprint_run(project)
    _commit(_wt(project, run_id), "built.txt")
    bare = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", str(bare))
    git(project, "remote", "add", "origin", str(bare))
    git(_wt(project, run_id), "push", "-q", "-u", "origin", BRANCH)

    outcome = _decide(resolution, project, run_id, decision_id, "next-iteration")

    assert outcome.worktree_close["branch_deleted"] is True
    assert outcome.worktree_close["delete_remote_branch"] == f"git push origin --delete {BRANCH}"


def test_next_iteration_without_an_upstream_has_no_remote_delete(project):
    resolution, run_id, decision_id = _sprint_run(project)
    _commit(_wt(project, run_id), "built.txt")

    outcome = _decide(resolution, project, run_id, decision_id, "next-iteration")

    assert "delete_remote_branch" not in outcome.worktree_close
