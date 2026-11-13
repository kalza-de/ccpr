"""Tests for the run-file lifecycle: `ccpr.engine.runs`.

Every run of a recipe has exactly one file,
`.ccpr-state/runs/<run>.md`; the engine is the only writer, and every
write (start, update, close) is committed to git as exactly that one
path (see `ccpr.engine.gitops.commit_only`).
"""

import os
import re
import shutil
import subprocess
import sys

import pytest

import yaml
from ccpr import versioning
from ccpr.engine import gitops, readonly, runs, workitems, worktrees
from ccpr.engine.workitems.youtrack import YouTrackWorkItemProvider
from ccpr.errors import EngineError
from ccpr.schema.config import WorkItemsConfig
from ccpr.schema.criteria import WorkItemsCriterion
from ccpr.schema.frontmatter import extract_frontmatter
from ccpr.schema.run import Decision, EntryDeclaration, RunState

from _engine_test_helpers import (
    FILES_WORK_ITEMS_CONFIG,
    commit_all,
    git,
    init_repo,
    make_resolution,
    make_work_item,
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


def test_start_writes_a_valid_run_file(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation", "p6-qa"])

    state = runs.start(resolution, "bugfix", project)

    run_file = project / ".ccpr-state" / "runs" / f"{state.run}.md"
    assert run_file.is_file()
    assert re.match(r"\Abugfix-[0-9a-f]{4}\Z", state.run)
    assert state.status == "open"
    assert state.recipe == "bugfix"
    assert state.recipe_version == 1
    assert state.ccpr_version == versioning.installed_version()
    assert state.ccpr_ref is None
    assert state.phase == "p5-implementation"
    assert state.iteration == 0
    assert state.gate_attempts == 0
    assert state.decisions == []
    assert state.deferred_items == []
    assert state.work_item is None


def test_start_in_a_read_only_phase_commits_the_run_file_with_its_baseline_in_one_write(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    resolution.recipe("bugfix").phases[0].manifest.read_only = True

    state = runs.start(resolution, "bugfix", project)

    assert state.read_only_baseline is not None
    committed = git(project, "show", f"HEAD:.ccpr-state/runs/{state.run}.md")
    assert "read_only_baseline" in committed
    assert git(project, "status", "--porcelain", "--", ".ccpr-state") == ""


def test_start_does_not_record_a_read_only_baseline_for_a_non_read_only_phase(project, ccpr_root):
    """`_read_only_baseline_for()`'s `entry is not None and
    entry.manifest.read_only` guard must compute a baseline only for a
    phase actually marked `read_only` -- an AND->OR mutant here would
    compute one for essentially every resolvable phase instead, since
    `entry is not None` is true for almost any phase id.
    """
    resolution = make_resolution("bugfix", ["p5-implementation"])

    state = runs.start(resolution, "bugfix", project)

    assert state.read_only_baseline is None


def test_start_records_the_project_head_as_the_iteration_base(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    head_before_start = gitops.rev_parse_head(project)

    state = runs.start(resolution, "bugfix", project)

    # start()'s own boundary commit (the run file itself) moves HEAD --
    # the recorded base is the project's state *before* that bookkeeping
    # commit, not after it.
    assert state.iteration_base == head_before_start


def test_start_on_a_project_with_no_commits_yet_leaves_iteration_base_unset(tmp_path, ccpr_root):
    project = init_repo(tmp_path / "fresh-project")  # git init, but nothing committed yet
    resolution = make_resolution("bugfix", ["p5-implementation"])

    state = runs.start(resolution, "bugfix", project)

    assert state.iteration_base is None


def test_start_records_the_project_head_as_the_run_base(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    head_before_start = gitops.rev_parse_head(project)

    state = runs.start(resolution, "bugfix", project)

    assert state.run_base == head_before_start


def test_start_on_a_project_with_no_commits_yet_leaves_run_base_unset(tmp_path, ccpr_root):
    project = init_repo(tmp_path / "fresh-project")  # git init, but nothing committed yet
    resolution = make_resolution("bugfix", ["p5-implementation"])

    state = runs.start(resolution, "bugfix", project)

    assert state.run_base is None


def test_start_records_the_working_tree_as_the_iteration_and_run_content_base(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    (project / "dirty.txt").write_text("uncommitted at start\n")
    tree_before_start = readonly.compute_baseline(project).tree

    state = runs.start(resolution, "bugfix", project)

    assert state.iteration_content_base == tree_before_start
    assert state.run_content_base == tree_before_start


def _pinned_refs(project):
    return git(project, "for-each-ref", "--format=%(refname)", "refs/ccpr/").splitlines()


def test_start_keeps_the_content_base_reachable_until_the_run_closes(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    (project / "dirty.txt").write_text("uncommitted at start\n")

    state = runs.start(resolution, "bugfix", project)
    git(project, "gc", "--prune=now", "-q")

    assert git(project, "cat-file", "-t", state.iteration_content_base).strip() == "tree"
    assert _pinned_refs(project) != []

    runs.close(project, state.run, "done")

    assert _pinned_refs(project) == []


def test_a_failed_start_commit_leaves_no_pinned_refs(project, ccpr_root, monkeypatch):
    resolution = make_resolution("bugfix", ["p5-implementation"])

    def failing_commit(*args, **kwargs):
        raise gitops.GitError("commit failed")

    monkeypatch.setattr(gitops, "commit_only", failing_commit)

    with pytest.raises(gitops.GitError):
        runs.start(resolution, "bugfix", project)

    assert _pinned_refs(project) == []


def test_start_writes_a_run_file_with_an_empty_body(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])

    state = runs.start(resolution, "bugfix", project)

    run_file = project / ".ccpr-state" / "runs" / f"{state.run}.md"
    _, frontmatter_end, body = run_file.read_text().partition("\n---\n")
    assert frontmatter_end == "\n---\n"
    assert body == ""


def test_start_writes_a_file_that_round_trips_through_the_schema(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])

    state = runs.start(resolution, "bugfix", project)

    loaded = runs.load_run(project, state.run)
    assert loaded == state


def test_start_commits_the_run_file_exactly_once(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])

    state = runs.start(resolution, "bugfix", project)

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

    runs.start(resolution, "bugfix", project)

    status = git(project, "status", "--porcelain")
    assert "A  unrelated.txt" in status


def test_start_raises_when_recipe_is_unknown(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])

    with pytest.raises(runs.RecipeNotFoundError):
        runs.start(resolution, "no-such-recipe", project)


def test_start_requires_a_work_item_when_recipe_mode_is_required(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="required")

    with pytest.raises(runs.WorkItemModeError):
        runs.start(resolution, "bugfix", project)


def test_start_accepts_a_work_item_when_mode_is_required(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="required")
    item_id = make_work_item(project, type="bug")

    state = runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    assert state.work_item == item_id


def test_start_rejects_a_work_item_when_recipe_mode_is_none(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="none")

    with pytest.raises(runs.WorkItemModeError):
        runs.start(resolution, "bugfix", project, work_item="BUG-1")


def test_start_allows_omitting_a_work_item_when_mode_is_optional(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")

    state = runs.start(resolution, "bugfix", project)

    assert state.work_item is None


def test_start_refuses_an_optional_work_item_omitted_when_the_dod_needs_an_epic(project, ccpr_root):
    """Regression (IC-17 fix pass, M4): `work_item.mode: optional`
    alone doesn't guarantee a DoD `workitems` criterion needing the
    run's own epic (`epic-done`/`epic-planned`) can ever be satisfied
    -- a run started without one would sit on a DoD that can never
    pass. `runs.start()` refuses it up front instead of letting the
    run get stuck at its very last gate.
    """
    resolution = make_resolution(
        "bugfix",
        ["p5-implementation"],
        work_item_mode="optional",
        dod=[WorkItemsCriterion(type="workitems", check="epic-done")],
    )

    with pytest.raises(runs.WorkItemModeError):
        runs.start(resolution, "bugfix", project)

    assert runs.list_open(project).runs == []


def test_start_at_a_later_phase_ignores_an_epic_done_criterion_on_a_skipped_earlier_phase(project, ccpr_root):
    """Regression (IC-17 fix pass #2, item 4): the optional-mode guard
    used to scan *every* phase's `exit` criteria regardless of where a
    mid-flow `start(start_phase=...)` actually begins -- a criterion
    sitting in a phase this run will never visit must not block
    starting later in the flow without a work item.
    """
    resolution = make_resolution(
        "bugfix",
        ["triage", "fix"],
        work_item_mode="optional",
        exit_criteria={"triage": [WorkItemsCriterion(type="workitems", check="epic-done")]},
    )

    state = runs.start(resolution, "bugfix", project, start_phase="fix", reason="picking up mid-flow")

    assert state.work_item is None
    assert state.phase == "fix"


def test_start_at_a_later_phase_still_enforces_an_epic_done_criterion_on_that_phase(project, ccpr_root):
    resolution = make_resolution(
        "bugfix",
        ["triage", "fix"],
        work_item_mode="optional",
        exit_criteria={"fix": [WorkItemsCriterion(type="workitems", check="epic-done")]},
    )

    with pytest.raises(runs.WorkItemModeError):
        runs.start(resolution, "bugfix", project, start_phase="fix", reason="picking up mid-flow")

    assert runs.list_open(project).runs == []


def test_start_refuses_a_non_epic_work_item_when_a_reachable_criterion_needs_an_epic(project, ccpr_root):
    """Regression (IC-17 fix pass #2, item 4): `work_item.types` may
    allow a broader set of types than a `workitems` criterion actually
    needs (`epic-done`/`epic-planned` always need the run's own item to
    itself be an epic) -- a run started with a validly-typed-by-policy
    but non-epic item would still sit on a gate that can never pass.
    """
    resolution = make_resolution(
        "bugfix",
        ["p5-implementation"],
        work_item_mode="required",
        work_item_types=["epic", "story"],
        dod=[WorkItemsCriterion(type="workitems", check="epic-done")],
    )
    item_id = make_work_item(project, type="story")

    with pytest.raises(runs.WorkItemNotAllowedError):
        runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    assert runs.list_open(project).runs == []


def test_start_accepts_an_epic_work_item_when_a_reachable_criterion_needs_an_epic(project, ccpr_root):
    resolution = make_resolution(
        "bugfix",
        ["p5-implementation"],
        work_item_mode="required",
        work_item_types=["epic", "story"],
        dod=[WorkItemsCriterion(type="workitems", check="epic-done")],
    )
    item_id = make_work_item(project, type="epic")

    state = runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    assert state.work_item == item_id


# -- work-item validation against the configured provider (IC-17) ----------


def test_start_raises_when_a_work_item_is_given_without_any_work_items_config(project, ccpr_root):
    """No silent fallback: a run referencing a work item with no
    provider configured at all must fail loudly, not just proceed as
    if the item was never checked.
    """
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")

    with pytest.raises(runs.WorkItemConfigMissingError):
        runs.start(resolution, "bugfix", project, work_item="wi-000000")

    assert runs.list_open(project).runs == []


def test_start_raises_when_a_milestone_is_given_without_any_work_items_config(project, ccpr_root):
    """Same "no silent fallback" rule as the work-item config-missing
    check above, for `milestone` -- both go through `start()`'s shared
    `_work_items_provider()` helper, exercised here with a milestone
    declared alone (no work_item at all).
    """
    resolution = make_resolution("bugfix", ["p5-implementation"], milestone_mode="optional")

    with pytest.raises(runs.WorkItemConfigMissingError):
        runs.start(resolution, "bugfix", project, milestone="sprint-1")

    assert runs.list_open(project).runs == []


def test_start_raises_when_the_work_item_does_not_exist(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")

    with pytest.raises(workitems.WorkItemNotFoundError):
        runs.start(
            resolution,
            "bugfix",
            project,
            work_item="wi-000000",
            work_items_config=FILES_WORK_ITEMS_CONFIG,
        )

    assert runs.list_open(project).runs == []


def test_start_rejects_a_work_item_whose_type_the_recipe_does_not_allow(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional", work_item_types=["bug"])
    item_id = make_work_item(project, type="task")

    with pytest.raises(runs.WorkItemNotAllowedError):
        runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    assert runs.list_open(project).runs == []


def test_start_accepts_any_work_item_type_when_the_recipe_declares_no_restriction(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional", work_item_types=None)
    item_id = make_work_item(project, type="epic")

    state = runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    assert state.work_item == item_id


@pytest.mark.parametrize("closed_state", ["done", "wont-do"])
def test_start_rejects_a_work_item_that_is_already_closed(project, ccpr_root, closed_state):
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")
    item_id = make_work_item(project, state=closed_state)

    with pytest.raises(runs.WorkItemClosedError):
        runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    assert runs.list_open(project).runs == []


def test_start_mirrors_an_open_work_item_to_in_progress(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")
    item_id = make_work_item(project, state="open")

    runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    provider = workitems.FilesWorkItemProvider(project)
    assert provider.get_item(item_id).fields.state == "in-progress"


def test_start_raises_a_loud_mirror_error_when_marking_the_work_item_in_progress_fails(project, ccpr_root, monkeypatch):
    """The run's own file/commit is the primary side effect and is
    already done by the time the mirror runs (see runs.start()'s
    docstring) -- a mirror failure must still surface loudly, not get
    silently swallowed, even though the run itself now exists.
    """
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")
    item_id = make_work_item(project, state="open")

    real_provider = workitems.FilesWorkItemProvider(project)

    def _boom(item_id, state):
        raise workitems.WorkItemError("simulated tracker failure")

    monkeypatch.setattr(real_provider, "set_state", _boom)
    monkeypatch.setattr(runs.workitems, "get_provider", lambda project_root, config, **_: real_provider)

    with pytest.raises(runs.WorkItemMirrorError) as excinfo:
        runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    # The run itself was created despite the mirror failure -- see the
    # docstring's rationale for why this is the accepted trade-off.
    assert len(runs.list_open(project).runs) == 1
    # Regression (IC-17 fix pass, L3): the fix suggestion must name the
    # actual command (run from the main session), not a bare
    # "or abort this run" -- there is no way to directly abort a run
    # right after start() (that needs an open gate decision, which a
    # fresh run doesn't have).
    assert f"ccpr item set {item_id}" in str(excinfo.value)
    assert "abort" not in str(excinfo.value)


def test_start_raises_when_the_work_items_tracker_is_unreachable(project, ccpr_root, monkeypatch):
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")

    class _UnreachableProvider:
        def health_check(self):
            return workitems.HealthStatus(ok=False, detail="simulated connection refused")

    monkeypatch.setattr(runs.workitems, "get_provider", lambda project_root, config, **_: _UnreachableProvider())

    with pytest.raises(runs.WorkItemUnavailableError):
        runs.start(resolution, "bugfix", project, work_item="wi-000000", work_items_config=FILES_WORK_ITEMS_CONFIG)

    assert runs.list_open(project).runs == []


# -- milestone validation (IC-17) -------------------------------------------


def test_start_requires_a_milestone_when_recipe_milestone_mode_is_required(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"], milestone_mode="required")

    with pytest.raises(runs.MilestoneModeError):
        runs.start(resolution, "bugfix", project)


def test_start_rejects_a_milestone_when_recipe_milestone_mode_is_none(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"], milestone_mode="none")

    with pytest.raises(runs.MilestoneModeError):
        runs.start(
            resolution,
            "bugfix",
            project,
            milestone="sprint-1",
            work_items_config=FILES_WORK_ITEMS_CONFIG,
        )


def test_start_allows_omitting_a_milestone_when_mode_is_optional(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"], milestone_mode="optional")

    state = runs.start(resolution, "bugfix", project)

    assert state.milestone is None


def test_start_refuses_an_optional_milestone_omitted_when_the_dod_needs_one(project, ccpr_root):
    """Regression (IC-17 fix pass, M4): the same guard as the work-item
    one above, for `milestone-done`.
    """
    resolution = make_resolution(
        "bugfix",
        ["p5-implementation"],
        milestone_mode="optional",
        dod=[WorkItemsCriterion(type="workitems", check="milestone-done")],
    )

    with pytest.raises(runs.MilestoneModeError):
        runs.start(resolution, "bugfix", project)

    assert runs.list_open(project).runs == []


def test_start_refuses_an_optional_milestone_omitted_when_the_dod_needs_it_released(project, ccpr_root):
    resolution = make_resolution(
        "bugfix",
        ["p5-implementation"],
        milestone_mode="optional",
        dod=[WorkItemsCriterion(type="workitems", check="milestone-released")],
    )

    with pytest.raises(runs.MilestoneModeError):
        runs.start(resolution, "bugfix", project)

    assert runs.list_open(project).runs == []


def test_start_raises_when_the_milestone_does_not_exist(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"], milestone_mode="optional")

    with pytest.raises(runs.MilestoneNotFoundError):
        runs.start(
            resolution,
            "bugfix",
            project,
            milestone="no-such-milestone",
            work_items_config=FILES_WORK_ITEMS_CONFIG,
        )

    assert runs.list_open(project).runs == []


def test_start_accepts_an_existing_milestone(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"], milestone_mode="required")
    workitems.FilesWorkItemProvider(project).create_milestone("sprint-1")

    state = runs.start(
        resolution,
        "bugfix",
        project,
        milestone="sprint-1",
        work_items_config=FILES_WORK_ITEMS_CONFIG,
    )

    assert state.milestone == "sprint-1"


def test_start_records_no_milestone_when_the_recipe_does_not_declare_one(project, ccpr_root):
    """A recipe that never mentions `milestone:` resolves to
    `MilestonePolicy(mode="none")` (the schema default) -- an ordinary
    `start()` call for it must keep working exactly as before.
    """
    resolution = make_resolution("bugfix", ["p5-implementation"])

    state = runs.start(resolution, "bugfix", project)

    assert state.milestone is None


def test_start_raises_when_project_root_is_not_a_git_repo(tmp_path, ccpr_root):
    plain = tmp_path / "plain"
    plain.mkdir()
    resolution = make_resolution("bugfix", ["p5-implementation"])

    with pytest.raises(gitops.GitError):
        runs.start(resolution, "bugfix", plain)


def test_start_retries_the_run_id_on_collision(project, ccpr_root, monkeypatch):
    resolution = make_resolution("bugfix", ["p5-implementation"])

    tokens = iter(["aaaa", "aaaa", "bbbb"])
    monkeypatch.setattr(runs.secrets, "token_hex", lambda n: next(tokens))

    first = runs.start(resolution, "bugfix", project)
    assert first.run == "bugfix-aaaa"

    second = runs.start(resolution, "bugfix", project)
    assert second.run == "bugfix-bbbb"


def test_load_run_refuses_a_run_id_that_walks_out_of_the_runs_directory(project):
    (project / "outside.md").write_text("---\nnot: a run\n---\n", encoding="utf-8")

    with pytest.raises(runs.RunNotFoundError):
        runs.load_run(project, "../../outside")


def test_load_run_raises_run_not_found_for_a_missing_run(project):
    with pytest.raises(runs.RunNotFoundError):
        runs.load_run(project, "bugfix-0000")


def test_update_rewrites_a_field_and_commits_the_run_file_with_the_event_as_subject(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)
    log_before = git(project, "log", "--oneline").strip().splitlines()

    updated = runs.update(project, state.run, "gate-pass", milestone="write-tests")

    assert updated.milestone == "write-tests"
    assert runs.load_run(project, state.run).milestone == "write-tests"
    log_after = git(project, "log", "--oneline").strip().splitlines()
    assert len(log_after) == len(log_before) + 1
    assert git(project, "log", "-1", "--format=%s").strip() == f"chore(ccpr): {state.run} gate-pass"
    assert git(project, "show", "--name-only", "--format=", "HEAD").split() == [f".ccpr-state/runs/{state.run}.md"]
    assert git(project, "status", "--porcelain", "--", ".ccpr-state/runs") == ""


def test_update_can_add_a_decision(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)
    decision = Decision(id="d1", question="Lean or Full?", options=["lean", "full"], state="open", kind="repeat")

    updated = runs.update(project, state.run, "test", decisions=[decision])

    assert updated.decisions == [decision]
    assert runs.load_run(project, state.run).decisions == [decision]


def test_update_can_add_deferred_items(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)

    updated = runs.update(project, state.run, "test", deferred_items=["wi-a1b2c3"])

    assert updated.deferred_items == ["wi-a1b2c3"]
    assert runs.load_run(project, state.run).deferred_items == ["wi-a1b2c3"]


def test_update_rejects_an_invalid_result_before_writing(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)

    with pytest.raises(runs.RunFileError):
        runs.update(project, state.run, "test", iteration=-1)

    # the file on disk must be untouched by the rejected update
    assert runs.load_run(project, state.run).iteration == 0


def test_update_raises_run_not_found_for_a_missing_run(project):
    with pytest.raises(runs.RunNotFoundError):
        runs.update(project, "bugfix-0000", "test", milestone="x")


def test_load_run_raises_run_file_error_for_non_utf8_content(project, ccpr_root):
    """`_read()` reads the run file itself (rather than routing through
    `ccpr.schema.document.load_markdown_document()`, since the tamper
    check needs the raw text before schema validation) -- it must still
    turn a read failure into the documented `RunFileError`, not let a
    raw `UnicodeDecodeError` escape and break `load_run()`'s contract
    (code-reviewer finding on IC-22).
    """
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)
    run_file = project / ".ccpr-state" / "runs" / f"{state.run}.md"
    run_file.write_bytes(b"\xff\xfe not valid utf-8 at all")

    with pytest.raises(runs.RunFileError):
        runs.load_run(project, state.run)


def test_load_run_raises_run_file_error_for_a_pre_ic_75_read_only_baseline_shape(project, ccpr_root):
    """A run file predating IC-75 can still carry the old `head`/
    `status_hash` read-only baseline shape on disk -- there is no
    migration shim (pre-1.0). `load_run()` must reject it loudly with a
    clear detail, not silently treat it as "no baseline recorded" (a
    gate would misread that as nothing to compare against, i.e. a
    silent pass) and not crash with an unhandled exception either.
    """
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)
    run_file = project / ".ccpr-state" / "runs" / f"{state.run}.md"

    raw = run_file.read_text(encoding="utf-8")
    frontmatter = yaml.safe_load(extract_frontmatter(raw).text)
    frontmatter["read_only_baseline"] = {"phase": state.phase, "head": "deadbeef", "status_hash": "abc123"}
    frontmatter_text = yaml.safe_dump(frontmatter, sort_keys=False, default_flow_style=False)
    # Commit this exact content under the engine's subject so the tamper-check
    # layer (`ccpr.engine.integrity`) trusts it as read -- this test targets
    # schema validation specifically, not tamper detection.
    run_file.write_text(f"---\n{frontmatter_text}---\n", encoding="utf-8")
    gitops.commit_only(project, f".ccpr-state/runs/{state.run}.md", f"chore(ccpr): {state.run} test")

    with pytest.raises(runs.RunFileError, match="read_only_baseline"):
        runs.load_run(project, state.run)


def test_update_preserves_the_body_verbatim(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)
    run_file = project / ".ccpr-state" / "runs" / f"{state.run}.md"
    run_file.write_text(run_file.read_text() + "Body text.\n")

    runs.update(project, state.run, "test", milestone="next")

    assert run_file.read_text().endswith("Body text.\n")


def test_update_includes_the_optional_detail_in_the_commit_body(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)

    runs.update(project, state.run, "gate-fail", "gate_attempts: 1", gate_attempts=1)

    assert git(project, "log", "-1", "--format=%B").strip() == f"chore(ccpr): {state.run} gate-fail\n\ngate_attempts: 1"


def test_update_leaves_an_unrelated_staged_change_staged(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)
    (project / "unrelated.txt").write_text("staged-change\n")
    git(project, "add", "unrelated.txt")

    runs.update(project, state.run, "gate-pass", milestone="write-tests")

    assert "A  unrelated.txt" in git(project, "status", "--porcelain")


def test_close_commit_message_includes_run_id_recipe_and_result(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)

    runs.close(project, state.run, "done")

    message = git(project, "log", "-1", "--format=%B")
    assert state.run in message
    assert "bugfix" in message
    assert "done" in message


def test_close_commit_message_includes_the_handoff_target_when_given(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)

    runs.close(project, state.run, "handoff", handoff="follow-up-recipe")

    message = git(project, "log", "-1", "--format=%B")
    assert "handoff" in message
    assert "follow-up-recipe" in message


def test_close_commit_message_omits_a_handoff_line_when_none_given(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)

    runs.close(project, state.run, "done")

    message = git(project, "log", "-1", "--format=%B")
    assert "handoff" not in message


def test_close_leaves_unrelated_staged_change_staged(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)
    (project / "unrelated.txt").write_text("staged-change\n")
    git(project, "add", "unrelated.txt")

    runs.close(project, state.run, "done")

    status = git(project, "status", "--porcelain")
    assert "A  unrelated.txt" in status


def test_close_raises_run_not_found_for_a_missing_run(project):
    with pytest.raises(runs.RunNotFoundError):
        runs.close(project, "bugfix-0000", "done")


# -- work-item mirroring on close (IC-17) -----------------------------------
#
# `mirror` is an explicit request the caller makes -- close() never
# infers it from `result`'s free-form text (see close()'s docstring for
# why: an `end:done` outcome must not be mistaken for a passed DoD's
# own literal `result="done"`). These tests exercise close() directly
# with an arbitrary `result` string alongside the `mirror` that matters.


def test_close_with_mirror_done_sets_the_work_item_to_done(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")
    item_id = make_work_item(project, state="open")
    state = runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    runs.close(project, state.run, "done", work_items_config=FILES_WORK_ITEMS_CONFIG, mirror="done")

    provider = workitems.FilesWorkItemProvider(project)
    assert provider.get_item(item_id).fields.state == "done"


def test_close_with_mirror_open_resets_the_work_item_to_open(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")
    item_id = make_work_item(project, state="open")
    state = runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    runs.close(project, state.run, "aborted", work_items_config=FILES_WORK_ITEMS_CONFIG, mirror="open")

    provider = workitems.FilesWorkItemProvider(project)
    assert provider.get_item(item_id).fields.state == "open"


def test_ending_one_of_two_runs_on_the_same_item_opens_the_item(project, ccpr_root):
    """Accepted: the reset is unconditional, so ending one run without a result
    opens the item although the other run is still running.
    """
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")
    item_id = make_work_item(project, state="open")
    first = runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)
    runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    runs.close(project, first.run, "aborted", work_items_config=FILES_WORK_ITEMS_CONFIG, mirror="open")

    assert workitems.FilesWorkItemProvider(project).get_item(item_id).fields.state == "open"


def test_close_with_mirror_open_never_reopens_an_item_already_marked_done(project, ccpr_root):
    """Regression (IC-17 fix pass, M2): `mirror="open"` must only reset
    an item that is currently `in-progress` -- never overwrite a `done`
    (or `wont-do`) state. Scenario: two runs start against the same
    item while it's still open; run A later passes its DoD and mirrors
    the item to `done`; run B (started earlier, so `runs.start()`'s
    own already-closed check never saw a reason to refuse it) is then
    aborted and requests `mirror="open"`; a reset of the `done` item
    would silently undo run A's completed work.
    """
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")
    item_id = make_work_item(project, state="open")
    first = runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)
    second = runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)
    runs.close(project, first.run, "done", work_items_config=FILES_WORK_ITEMS_CONFIG, mirror="done")
    provider = workitems.FilesWorkItemProvider(project)
    assert provider.get_item(item_id).fields.state == "done"

    runs.close(project, second.run, "aborted", work_items_config=FILES_WORK_ITEMS_CONFIG, mirror="open")

    assert provider.get_item(item_id).fields.state == "done"


def test_close_does_not_mirror_a_run_with_no_work_item(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)

    # No work_items_config given at all -- if close() tried to mirror
    # here, this would raise WorkItemConfigMissingError.
    runs.close(project, state.run, "done", mirror="done")


def test_close_without_a_mirror_request_never_touches_the_work_item(project, ccpr_root):
    """No `mirror` given at all (the default) -- e.g. a `handoff:...`
    outcome (`ccpr.engine.flow._mirror_for_ending_outcome()`) -- must
    never touch the item, and needs no `work_items_config` regardless
    of what `result` says (here it's even the literal string "done",
    to guard against a future regression reintroducing a text-based
    inference).
    """
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")
    item_id = make_work_item(project, state="open")
    state = runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    runs.close(project, state.run, "done")

    provider = workitems.FilesWorkItemProvider(project)
    assert provider.get_item(item_id).fields.state == "in-progress"


def test_close_raises_when_a_referenced_work_item_has_no_work_items_config(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")
    item_id = make_work_item(project, state="open")
    state = runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    with pytest.raises(runs.WorkItemConfigMissingError):
        runs.close(project, state.run, "done", mirror="done")

    # The run itself is untouched by the refused close -- see close()'s
    # docstring for why validation runs before the run file is touched.
    assert runs.load_run(project, state.run).status == "open"


def test_close_reports_an_incomplete_provider_config_the_same_way_as_an_unreachable_one(project, ccpr_root):
    """`provider: youtrack` without a `youtrack` block cannot build a provider;
    `close()` reports that as `WorkItemUnavailableError`, like the gate does.
    """
    from ccpr.schema.config import WorkItemsConfig

    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")
    item_id = make_work_item(project, state="open")
    state = runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    with pytest.raises(runs.WorkItemUnavailableError):
        runs.close(project, state.run, "done", work_items_config=WorkItemsConfig(provider="youtrack"), mirror="done")


def test_close_raises_a_loud_mirror_error_when_updating_the_work_item_fails(project, ccpr_root, monkeypatch):
    """Unlike the config-missing/unreachable-tracker cases above, this
    failure happens *after* the run is already closed (see close()'s
    docstring for why) -- the run must actually be gone even though the
    mirror itself raised.
    """
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")
    item_id = make_work_item(project, state="open")
    state = runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    real_provider = workitems.FilesWorkItemProvider(project)

    def _boom(item_id, new_state):
        raise workitems.WorkItemError("simulated tracker failure")

    monkeypatch.setattr(real_provider, "set_state", _boom)
    monkeypatch.setattr(runs.workitems, "get_provider", lambda project_root, config, **_: real_provider)

    with pytest.raises(runs.WorkItemMirrorError) as excinfo:
        runs.close(project, state.run, "done", work_items_config=FILES_WORK_ITEMS_CONFIG, mirror="done")

    assert runs.load_run(project, state.run).status == "closed"
    # Regression (IC-17 fix pass, L3): same concrete fix suggestion as
    # start()'s own mirror-failure message.
    assert f"ccpr item set {item_id}" in str(excinfo.value)
    assert "abort" not in str(excinfo.value)


def test_start_mirror_error_names_no_planning_agent_as_able_to_run_the_repair(project, ccpr_root, monkeypatch):
    """Planning agents have no Bash, so the repair message must not
    offer them as a way to run `ccpr item set`."""
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")
    item_id = make_work_item(project, state="open")
    real_provider = workitems.FilesWorkItemProvider(project)

    def _boom(item_id, state):
        raise workitems.WorkItemError("simulated tracker failure")

    monkeypatch.setattr(real_provider, "set_state", _boom)
    monkeypatch.setattr(runs.workitems, "get_provider", lambda project_root, config, **_: real_provider)

    with pytest.raises(runs.WorkItemMirrorError) as excinfo:
        runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    assert "in-progress and assigning it to you failed" in str(excinfo.value)
    assert "planning agent" not in str(excinfo.value)


def test_close_mirror_error_names_no_planning_agent_as_able_to_run_the_repair(project, ccpr_root, monkeypatch):
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")
    item_id = make_work_item(project, state="open")
    state = runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)
    real_provider = workitems.FilesWorkItemProvider(project)

    def _boom(item_id, new_state):
        raise workitems.WorkItemError("simulated tracker failure")

    monkeypatch.setattr(real_provider, "set_state", _boom)
    monkeypatch.setattr(runs.workitems, "get_provider", lambda project_root, config, **_: real_provider)

    with pytest.raises(runs.WorkItemMirrorError) as excinfo:
        runs.close(project, state.run, "done", work_items_config=FILES_WORK_ITEMS_CONFIG, mirror="done")

    assert "closed, but updating" in str(excinfo.value)
    assert "planning agent" not in str(excinfo.value)


@pytest.mark.parametrize("mirror, start_state", [("open", "open"), ("done", "open")])
def test_close_says_the_run_is_closed_and_names_the_item_set_way_out_when_the_item_commit_fails(
    project, ccpr_root, mirror, start_state
):
    resolution = make_resolution("bugfix", ["p5-implementation"], work_item_mode="optional")
    item_id = make_work_item(project, state=start_state)
    state = runs.start(resolution, "bugfix", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)
    hook = project / ".git" / "hooks" / "pre-commit"
    hook.write_text(f"#!/bin/sh\n! git diff --cached --name-only | grep -q {item_id}\n")
    hook.chmod(0o755)

    with pytest.raises(runs.WorkItemMirrorError) as excinfo:
        runs.close(project, state.run, "done", work_items_config=FILES_WORK_ITEMS_CONFIG, mirror=mirror)

    assert runs.load_run(project, state.run).status == "closed"
    assert "closed, but the commit of work item" in str(excinfo.value)
    assert f"`ccpr item set {item_id} --state {mirror}`" in str(excinfo.value)


def test_list_open_returns_only_open_runs(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    open_state = runs.start(resolution, "bugfix", project)
    closed_state = runs.start(resolution, "bugfix", project)
    runs.close(project, closed_state.run, "done")

    result = runs.list_open(project)

    assert [r.run for r in result.runs] == [open_state.run]
    assert result.issues == []


def test_list_open_reports_a_corrupt_run_file_without_raising(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    good = runs.start(resolution, "bugfix", project)
    other = runs.start(resolution, "bugfix", project)
    other_path = project / ".ccpr-state" / "runs" / f"{other.run}.md"
    other_path.write_text("---\nnot: valid-run-state\n---\n")

    result = runs.list_open(project)

    assert [r.run for r in result.runs] == [good.run]
    assert result.issues
    assert all(issue.file == str(other_path) for issue in result.issues)


def test_list_open_returns_empty_when_runs_dir_is_absent(project):
    result = runs.list_open(project)

    assert result.runs == []
    assert result.issues == []


# -- symlinked .ccpr-state ancestor (IC-61) ---------------------------------


def test_start_raises_on_a_preexisting_symlinked_dot_ccpr_state(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    real_dir = project / "elsewhere"
    real_dir.mkdir()
    (project / ".ccpr-state").symlink_to(real_dir)

    with pytest.raises(runs.RunFileError, match="symlink"):
        runs.start(resolution, "bugfix", project)

    # Nothing was created inside the symlink target -- the write was
    # refused before ever descending into it.
    assert list(real_dir.iterdir()) == []


def test_load_run_raises_on_a_preexisting_symlinked_dot_ccpr_state(project):
    real_dir = project / "elsewhere"
    (real_dir / "runs").mkdir(parents=True)
    (real_dir / "runs" / "bugfix-aaaa.md").write_text(
        "---\nrun: bugfix-aaaa\nstatus: open\nrecipe: bugfix\nrecipe_version: 1\n"
        "ccpr_ref: deadbeef\nphase: p5-implementation\niteration: 0\ngate_attempts: 0\n"
        "decisions: []\n---\n",
        encoding="utf-8",
    )
    (project / ".ccpr-state").symlink_to(real_dir)

    with pytest.raises(runs.RunFileError, match="symlink"):
        runs.load_run(project, "bugfix-aaaa")


def test_update_raises_on_a_preexisting_symlinked_dot_ccpr_state(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)

    # Simulate a hostile merge landing after the run already started:
    # .ccpr-state itself gets replaced by a symlink.
    shutil.rmtree(project / ".ccpr-state")
    real_dir = project / "elsewhere"
    real_dir.mkdir()
    (project / ".ccpr-state").symlink_to(real_dir)

    with pytest.raises(runs.RunFileError, match="symlink"):
        runs.update(project, state.run, "test", milestone="x")

    assert list(real_dir.iterdir()) == []


def test_list_open_reports_a_symlinked_dot_ccpr_state_as_an_issue_without_raising(project):
    real_dir = project / "elsewhere"
    (real_dir / "runs").mkdir(parents=True)
    (real_dir / "runs" / "bugfix-aaaa.md").write_text(
        "---\nrun: bugfix-aaaa\nstatus: open\nrecipe: bugfix\nrecipe_version: 1\n"
        "ccpr_ref: deadbeef\nphase: p5-implementation\niteration: 0\ngate_attempts: 0\n"
        "decisions: []\n---\n",
        encoding="utf-8",
    )
    (project / ".ccpr-state").symlink_to(real_dir)

    result = runs.list_open(project)

    assert result.runs == []
    assert any("symlink" in issue.reason.lower() for issue in result.issues)


# -- leaf-symlinked run file (IC-61) ----------------------------------------


def test_load_run_refuses_a_leaf_symlinked_run_file(project):
    """`.ccpr-state/runs/` itself is a real, non-symlinked directory (so
    `verify_state_dir()` has nothing to object to) -- only the run file
    *inside* it is a symlink, exactly the kind of thing a hostile merge
    can deliver: a real file replaced by a symlink to some other path
    on the same machine, e.g. another project's own run file.
    """
    other_project = project.parent / "other-project"
    (other_project / ".ccpr-state" / "runs").mkdir(parents=True)
    victim_run = other_project / ".ccpr-state" / "runs" / "secret-recipe-zzzz.md"
    victim_run.write_text(
        "---\nrun: secret-recipe-zzzz\nstatus: open\nrecipe: secret-recipe\n"
        "recipe_version: 1\nccpr_ref: deadbeef\nphase: p5-implementation\niteration: 0\n"
        "gate_attempts: 0\ndecisions: []\n---\n"
        "Body text.\n",
        encoding="utf-8",
    )

    runs_dir = project / ".ccpr-state" / "runs"
    runs_dir.mkdir(parents=True)
    (runs_dir / "bugfix-aaaa.md").symlink_to(victim_run)

    with pytest.raises(runs.RunFileError, match="symlink"):
        runs.load_run(project, "bugfix-aaaa")


def test_list_open_reports_a_leaf_symlinked_run_file_as_an_issue_without_raising(project):
    other_project = project.parent / "other-project"
    (other_project / ".ccpr-state" / "runs").mkdir(parents=True)
    victim_run = other_project / ".ccpr-state" / "runs" / "secret-recipe-zzzz.md"
    victim_run.write_text(
        "---\nrun: secret-recipe-zzzz\nstatus: open\nrecipe: secret-recipe\n"
        "recipe_version: 1\nccpr_ref: deadbeef\nphase: p5-implementation\niteration: 0\n"
        "gate_attempts: 0\ndecisions: []\n---\n"
        "Body text.\n",
        encoding="utf-8",
    )

    runs_dir = project / ".ccpr-state" / "runs"
    runs_dir.mkdir(parents=True)
    (runs_dir / "bugfix-aaaa.md").symlink_to(victim_run)

    result = runs.list_open(project)

    assert not any(r.run == "secret-recipe-zzzz" for r in result.runs)
    assert any("symlink" in issue.reason.lower() for issue in result.issues)


def test_body_with_dashdashdash_lines_round_trips(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)
    run_file = project / ".ccpr-state" / "runs" / f"{state.run}.md"
    body = "Session notes.\n\n---\n\nMore notes after a rule.\n"
    # start() writes an empty body, so there are exactly two "---\n"
    # fences in the freshly-written file -- safe to split on here to
    # seed a body that itself contains a "---" line.
    header, _empty_body = run_file.read_text().split("---\n", 2)[1:]
    run_file.write_text("---\n" + header + "---\n" + body)

    runs.update(project, state.run, "test", milestone="continue-here")

    loaded = runs.load_run(project, state.run)
    assert loaded.milestone == "continue-here"
    assert run_file.read_text().endswith(body)


def _reject_commits_with_a_hook(repo):
    hooks = repo / ".git" / "hooks"
    git(repo, "config", "core.hooksPath", str(hooks))
    hook = hooks / "pre-commit"
    hook.write_text("#!/bin/sh\necho hookrejected >&2\nexit 1\n")
    hook.chmod(0o755)


def test_start_removes_its_run_file_again_when_its_commit_fails(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    _reject_commits_with_a_hook(project)

    with pytest.raises(gitops.GitError, match="hookrejected"):
        runs.start(resolution, "bugfix", project)

    assert list((project / ".ccpr-state" / "runs").iterdir()) == []
    assert git(project, "status", "--porcelain", "--untracked-files=all").strip() == ""


def test_an_update_whose_commit_is_rejected_by_a_hook_restores_the_previous_file(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)
    run_file = project / ".ccpr-state" / "runs" / f"{state.run}.md"
    before = run_file.read_text()
    _reject_commits_with_a_hook(project)

    with pytest.raises(gitops.GitError, match="hookrejected"):
        runs.update(project, state.run, "test", milestone="write-tests")

    assert run_file.read_text() == before
    assert git(project, "status", "--porcelain").strip() == ""
    assert runs.load_run(project, state.run).milestone is None


def test_an_update_whose_commit_meets_an_index_lock_that_appeared_after_the_idle_check_restores_the_file(
    project, ccpr_root, monkeypatch
):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)
    run_file = project / ".ccpr-state" / "runs" / f"{state.run}.md"
    before = run_file.read_text()
    lock = project / ".git" / "index.lock"
    real_commit_only = gitops.commit_only

    def _lock_then_commit(*args, **kwargs):
        lock.write_text("")
        return real_commit_only(*args, **kwargs)

    monkeypatch.setattr(runs.gitops, "commit_only", _lock_then_commit)

    with pytest.raises(gitops.GitIndexLockedError):
        runs.update(project, state.run, "test", milestone="write-tests")

    lock.unlink()
    assert run_file.read_text() == before
    assert git(project, "status", "--porcelain").strip() == ""


def test_an_update_while_git_is_busy_is_refused_before_the_file_is_written(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)
    run_file = project / ".ccpr-state" / "runs" / f"{state.run}.md"
    before = run_file.read_text()
    (project / ".git" / "index.lock").write_text("")

    with pytest.raises(gitops.GitIndexLockedError):
        runs.update(project, state.run, "test", milestone="write-tests")

    assert run_file.read_text() == before


def test_a_failing_restore_does_not_hide_the_commit_error(project, ccpr_root, monkeypatch):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)

    def _commit_fails(*args, **kwargs):
        raise gitops.GitError("the commit error")

    def _restore_fails(*args, **kwargs):
        raise OSError("the restore error")

    monkeypatch.setattr(runs.gitops, "commit_only", _commit_fails)
    monkeypatch.setattr(
        runs.atomic, "write_atomic", lambda path, text, *a, **k: _restore_fails() if "milestone: null" in text else None
    )

    with pytest.raises(gitops.GitError, match="the commit error"):
        runs.update(project, state.run, "test", milestone="write-tests")


def test_a_start_interrupted_after_its_commit_went_through_keeps_the_committed_run_file(
    project, ccpr_root, monkeypatch
):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    real_commit_only = gitops.commit_only

    def _commit_then_interrupt(*args, **kwargs):
        real_commit_only(*args, **kwargs)
        raise KeyboardInterrupt

    monkeypatch.setattr(runs.gitops, "commit_only", _commit_then_interrupt)

    with pytest.raises(KeyboardInterrupt):
        runs.start(resolution, "bugfix", project)

    [run_file] = (project / ".ccpr-state" / "runs").glob("*.md")
    assert git(project, "status", "--porcelain").strip() == ""
    assert runs.load_run(project, run_file.stem).status == "open"


def test_a_crlf_working_copy_of_a_run_file_under_autocrlf_still_verifies(project, ccpr_root):
    git(project, "config", "core.autocrlf", "true")
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)
    run_file = project / ".ccpr-state" / "runs" / f"{state.run}.md"
    run_file.write_bytes(run_file.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))

    assert runs.load_run(project, state.run).run == state.run
    assert runs.update(project, state.run, "test", milestone="write-tests").milestone == "write-tests"


def test_start_without_mid_flow_params_records_no_entry_declaration(project, ccpr_root):
    resolution = make_resolution("bugfix", ["triage", "fix", "review"])

    state = runs.start(resolution, "bugfix", project)

    assert state.entry is None
    assert state.phase == "triage"
    assert state.iteration == 0


def test_start_supports_mid_flow_entry_at_a_phase_boundary(project, ccpr_root):
    resolution = make_resolution("bugfix", ["triage", "fix", "review"])

    state = runs.start(
        resolution,
        "bugfix",
        project,
        start_phase="review",
        reason="ticket was already through triage/fix upstream",
    )

    assert state.phase == "review"
    assert state.iteration == 0
    assert state.entry == EntryDeclaration(
        phase="review",
        reason="ticket was already through triage/fix upstream",
        declared_done=["triage", "fix"],
        iteration=0,
    )


def test_start_mid_flow_entry_records_the_run_base_at_the_actual_start(project, ccpr_root):
    resolution = make_resolution("bugfix", ["triage", "fix", "review"])
    head_before_start = gitops.rev_parse_head(project)

    state = runs.start(
        resolution,
        "bugfix",
        project,
        start_phase="review",
        reason="ticket was already through triage/fix upstream",
    )

    # run_base is the project's HEAD when this run actually started, not
    # some notion of "where phase 1 would have begun" -- a mid-flow
    # entry never had a phase 1 to begin with.
    assert state.run_base == head_before_start


def test_start_rejects_mid_flow_entry_without_a_reason(project, ccpr_root):
    resolution = make_resolution("bugfix", ["triage", "fix", "review"])

    with pytest.raises(runs.MidFlowEntryError):
        runs.start(resolution, "bugfix", project, start_phase="review")


def test_start_rejects_mid_flow_entry_at_an_unknown_phase(project, ccpr_root):
    resolution = make_resolution("bugfix", ["triage", "fix", "review"])

    with pytest.raises(runs.MidFlowEntryError):
        runs.start(resolution, "bugfix", project, start_phase="no-such-phase", reason="testing")


def test_start_mid_flow_entry_into_a_repeating_phase_requires_start_iteration(project, ccpr_root):
    resolution = make_resolution("software-project", ["p0", "sprint"], repeats={"sprint": "per-sprint"})

    with pytest.raises(runs.MidFlowEntryError):
        runs.start(resolution, "software-project", project, start_phase="sprint", reason="resuming")


def test_start_mid_flow_entry_into_a_repeating_phase_carries_the_iteration_forward(project, ccpr_root):
    resolution = make_resolution("software-project", ["p0", "sprint"], repeats={"sprint": "per-sprint"})

    state = runs.start(
        resolution,
        "software-project",
        project,
        start_phase="sprint",
        start_iteration=7,
        reason="resuming a sprint counter that started before ccpr tracked it",
    )

    assert state.phase == "sprint"
    assert state.iteration == 7
    assert state.entry.iteration == 7
    assert state.entry.declared_done == ["p0"]


def test_start_mid_flow_entry_into_a_repeating_phase_accepts_start_iteration_zero(project, ccpr_root):
    """`_resolve_start_point()`'s `if start_iteration < 0: raise
    MidFlowEntryError(...)` must reject only *negative* values -- a
    valid `start_iteration=0` (resuming right at the first iteration of
    a per-sprint phase) must succeed, not be rejected by an off-by-one
    `<=` boundary.
    """
    resolution = make_resolution("software-project", ["p0", "sprint"], repeats={"sprint": "per-sprint"})

    state = runs.start(
        resolution,
        "software-project",
        project,
        start_phase="sprint",
        start_iteration=0,
        reason="resuming a sprint counter that starts fresh at iteration 0",
    )

    assert state.phase == "sprint"
    assert state.iteration == 0


def test_start_rejects_start_iteration_for_a_non_repeating_phase(project, ccpr_root):
    """Mid-flow entry is only ever a phase *boundary* (first step, no
    steps done yet); a non-repeating phase has no iteration concept at
    all, so a caller asking for one is really asking to start somewhere
    inside the phase -- not a boundary, and therefore rejected.
    """
    resolution = make_resolution("bugfix", ["triage", "fix", "review"])

    with pytest.raises(runs.MidFlowEntryError):
        runs.start(resolution, "bugfix", project, start_phase="fix", start_iteration=2, reason="testing")


def _state_for(recipe_id):
    return lambda run_id: RunState(
        run=run_id,
        status="open",
        recipe=recipe_id,
        recipe_version=1,
        ccpr_ref="abc",
        phase="triage",
        iteration=0,
        gate_attempts=0,
        decisions=[],
    )


def test_create_run_file_writes_the_complete_run_file_in_one_step(tmp_path):
    state, path = runs._create_run_file(tmp_path, "bugfix", _state_for("bugfix"))

    assert state.run.startswith("bugfix-")
    assert path == tmp_path / f"{state.run}.md"
    assert f"run: {state.run}" in path.read_text()
    assert [p.name for p in tmp_path.iterdir()] == [path.name]


def test_create_run_file_removes_its_temp_file_and_propagates_when_the_link_fails(tmp_path, monkeypatch):
    import errno

    def _no_hard_links(*args, **kwargs):
        raise OSError(errno.EPERM, "Operation not permitted")

    monkeypatch.setattr(os, "link", _no_hard_links)

    with pytest.raises(OSError):
        runs._create_run_file(tmp_path, "bugfix", _state_for("bugfix"))

    assert list(tmp_path.iterdir()) == []


def test_create_run_file_picks_a_new_id_when_the_first_one_is_taken(tmp_path, monkeypatch):
    tokens = iter(["aaaa", "aaaa", "bbbb"])
    monkeypatch.setattr(runs.secrets, "token_hex", lambda n: next(tokens))

    first, _ = runs._create_run_file(tmp_path, "bugfix", _state_for("bugfix"))
    second, _ = runs._create_run_file(tmp_path, "bugfix", _state_for("bugfix"))

    assert first.run == "bugfix-aaaa"
    assert second.run == "bugfix-bbbb"


def _frontmatter_keys(run_state):
    text = runs._render(run_state, "")
    return yaml.safe_load(text.split("---\n")[1])


def test_a_run_file_leaves_worktree_out_while_it_is_false_and_writes_it_when_true():
    plain = _state_for("bugfix")("bugfix-aaaa")
    in_worktree = _state_for("bugfix")("bugfix-bbbb")
    in_worktree.worktree = True

    assert "worktree" not in _frontmatter_keys(plain)
    assert _frontmatter_keys(in_worktree)["worktree"] is True


def test_a_run_file_without_worktree_loads_updates_and_stays_without_it(project):
    resolution = make_resolution("bugfix", ["p5-implementation", "p6-qa"])
    state = runs.start(resolution, "bugfix", project)

    runs.update(project, state.run, "note", "a change", gate_attempts=1)

    text = (project / ".ccpr-state" / "runs" / f"{state.run}.md").read_text()
    assert "worktree" not in text
    assert runs.load_run(project, state.run).worktree is False


def test_an_update_keeps_a_run_in_a_worktree_marked_as_such(project):
    resolution = make_resolution("bugfix", ["p5-implementation", "p6-qa"])
    state = runs.start(resolution, "bugfix", project)
    runs.update(project, state.run, "note", "mark", worktree=True)

    runs.update(project, state.run, "note", "a change", gate_attempts=1)

    assert runs.load_run(project, state.run).worktree is True
    assert "worktree: true" in (project / ".ccpr-state" / "runs" / f"{state.run}.md").read_text()


# -- work_item.mode: later ---------------------------------------------------


def test_start_allows_omitting_the_work_item_when_mode_is_later(project, ccpr_root):
    resolution = make_resolution("planning", ["p0"], work_item_mode="later")

    state = runs.start(resolution, "planning", project)

    assert state.work_item is None


def test_start_accepts_a_work_item_when_mode_is_later(project, ccpr_root):
    resolution = make_resolution("planning", ["p0"], work_item_mode="later")
    item_id = make_work_item(project, type="epic")

    state = runs.start(resolution, "planning", project, work_item=item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    assert state.work_item == item_id


def test_start_without_a_work_item_ignores_epic_criteria_when_mode_is_later(project, ccpr_root):
    """The epic emerges during the run and is bound later, so a
    criterion needing it must not block the start.
    """
    resolution = make_resolution(
        "planning",
        ["p0"],
        work_item_mode="later",
        dod=[WorkItemsCriterion(type="workitems", check="epic-done")],
    )

    state = runs.start(resolution, "planning", project)

    assert state.work_item is None


# -- bind_work_item: attach the work item to a running `later` run ----------


def _start_later_run(project, ccpr_root, **resolution_kwargs):
    resolution = make_resolution("planning", ["p0", "p1"], work_item_mode="later", **resolution_kwargs)
    state = runs.start(resolution, "planning", project)
    return resolution, state


def _bind(resolution, project, run_id, item_id):
    return runs.bind_work_item(resolution, project, run_id, item_id, work_items_config=FILES_WORK_ITEMS_CONFIG)


def test_bind_records_the_work_item_in_the_run_file_and_commits_the_boundary(project, ccpr_root):
    resolution, state = _start_later_run(project, ccpr_root)
    item_id = make_work_item(project, type="epic")

    bound = _bind(resolution, project, state.run, item_id)

    assert bound.work_item == item_id
    assert runs.load_run(project, state.run).work_item == item_id
    assert (
        git(project, "log", "--format=%s", "--grep", f"{state.run} bind", "-1").strip()
        == f"chore(ccpr): {state.run} bind"
    )
    assert git(project, "status", "--porcelain", "--", f".ccpr-state/runs/{state.run}.md").strip() == ""


def test_bind_mirrors_the_work_item_to_in_progress(project, ccpr_root):
    resolution, state = _start_later_run(project, ccpr_root)
    item_id = make_work_item(project, type="epic", state="open")

    _bind(resolution, project, state.run, item_id)

    assert workitems.FilesWorkItemProvider(project).get_item(item_id).fields.state == "in-progress"


def test_bind_mirrors_a_ready_work_item_to_in_progress_like_an_open_one(project, ccpr_root):
    resolution, state = _start_later_run(project, ccpr_root)
    item_id = make_work_item(project, type="epic", state="ready")

    _bind(resolution, project, state.run, item_id)

    assert workitems.FilesWorkItemProvider(project).get_item(item_id).fields.state == "in-progress"


def test_a_bound_run_mirrors_its_work_item_on_close_as_usual(project, ccpr_root):
    resolution, state = _start_later_run(project, ccpr_root)
    item_id = make_work_item(project, type="epic")
    _bind(resolution, project, state.run, item_id)

    runs.close(project, state.run, "done", work_items_config=FILES_WORK_ITEMS_CONFIG, mirror="done")

    assert workitems.FilesWorkItemProvider(project).get_item(item_id).fields.state == "done"


@pytest.mark.parametrize("mode", ["required", "optional", "none"])
def test_bind_is_refused_when_the_recipe_mode_is_not_later(project, ccpr_root, mode):
    resolution = make_resolution("planning", ["p0"], work_item_mode=mode)
    item_id = make_work_item(project, type="epic")
    state = runs.start(
        resolution,
        "planning",
        project,
        work_item=item_id if mode == "required" else None,
        work_items_config=FILES_WORK_ITEMS_CONFIG,
    )
    other_id = make_work_item(project, type="epic")

    with pytest.raises(runs.WorkItemModeError, match="later"):
        _bind(resolution, project, state.run, other_id)

    assert runs.load_run(project, state.run).work_item == state.work_item


def test_bind_is_refused_when_the_run_already_has_a_work_item(project, ccpr_root):
    resolution = make_resolution("planning", ["p0"], work_item_mode="later")
    first_id = make_work_item(project, type="epic")
    state = runs.start(resolution, "planning", project, work_item=first_id, work_items_config=FILES_WORK_ITEMS_CONFIG)
    second_id = make_work_item(project, type="epic")

    with pytest.raises(runs.WorkItemModeError, match="already"):
        _bind(resolution, project, state.run, second_id)

    assert runs.load_run(project, state.run).work_item == first_id


def test_bind_is_one_time(project, ccpr_root):
    resolution, state = _start_later_run(project, ccpr_root)
    first_id = make_work_item(project, type="epic")
    _bind(resolution, project, state.run, first_id)

    with pytest.raises(runs.WorkItemModeError, match="already"):
        _bind(resolution, project, state.run, make_work_item(project, type="epic"))

    assert runs.load_run(project, state.run).work_item == first_id


def test_bind_is_refused_for_a_type_the_recipe_does_not_allow(project, ccpr_root):
    resolution, state = _start_later_run(project, ccpr_root, work_item_types=["epic"])
    story_id = make_work_item(project, type="story")

    with pytest.raises(runs.WorkItemNotAllowedError):
        _bind(resolution, project, state.run, story_id)

    assert runs.load_run(project, state.run).work_item is None


def test_bind_is_refused_for_a_non_epic_when_a_remaining_criterion_needs_an_epic(project, ccpr_root):
    resolution, state = _start_later_run(
        project, ccpr_root, dod=[WorkItemsCriterion(type="workitems", check="epic-done")]
    )
    story_id = make_work_item(project, type="story")

    with pytest.raises(runs.WorkItemNotAllowedError, match="epic"):
        _bind(resolution, project, state.run, story_id)

    assert runs.load_run(project, state.run).work_item is None


@pytest.mark.parametrize("closed_state", ["done", "wont-do"])
def test_bind_is_refused_for_a_closed_work_item(project, ccpr_root, closed_state):
    resolution, state = _start_later_run(project, ccpr_root)
    item_id = make_work_item(project, type="epic", state=closed_state)

    with pytest.raises(runs.WorkItemClosedError):
        _bind(resolution, project, state.run, item_id)

    assert runs.load_run(project, state.run).work_item is None


def test_bind_is_refused_for_an_unknown_work_item(project, ccpr_root):
    resolution, state = _start_later_run(project, ccpr_root)

    with pytest.raises(workitems.WorkItemNotFoundError):
        _bind(resolution, project, state.run, "NOPE-1")

    assert runs.load_run(project, state.run).work_item is None


def test_bind_without_a_work_items_config_fails_loudly(project, ccpr_root):
    resolution, state = _start_later_run(project, ccpr_root)

    with pytest.raises(runs.WorkItemConfigMissingError):
        runs.bind_work_item(resolution, project, state.run, "EPIC-1")


def test_bind_for_an_unknown_run_raises_run_not_found(project, ccpr_root):
    resolution, _state = _start_later_run(project, ccpr_root)

    with pytest.raises(runs.RunNotFoundError):
        _bind(resolution, project, "planning-ffff", "EPIC-1")


def test_bind_raises_a_loud_mirror_error_but_keeps_the_binding_when_the_tracker_fails(project, ccpr_root, monkeypatch):
    resolution, state = _start_later_run(project, ccpr_root)
    item_id = make_work_item(project, type="epic")
    real_provider = workitems.FilesWorkItemProvider(project)

    def _boom(item_id, state):
        raise workitems.WorkItemError("simulated tracker failure")

    monkeypatch.setattr(real_provider, "set_state", _boom)
    monkeypatch.setattr(runs.workitems, "get_provider", lambda project_root, config, **_: real_provider)

    with pytest.raises(runs.WorkItemMirrorError) as excinfo:
        _bind(resolution, project, state.run, item_id)

    assert runs.load_run(project, state.run).work_item == item_id
    assert f"ccpr item set {item_id}" in str(excinfo.value)


# -- bind_work_item: concurrency, retry, wording, criteria scope ----------------


def test_bind_of_the_same_item_after_a_failed_mirror_finishes_the_mirror(project, ccpr_root, monkeypatch):
    resolution, state = _start_later_run(project, ccpr_root)
    item_id = make_work_item(project, type="epic")
    provider = workitems.FilesWorkItemProvider(project)
    real_set_state = provider.set_state

    def _boom(item_id, state):
        raise workitems.WorkItemError("simulated tracker failure")

    monkeypatch.setattr(provider, "set_state", _boom)
    monkeypatch.setattr(runs.workitems, "get_provider", lambda project_root, config, **_: provider)
    with pytest.raises(runs.WorkItemMirrorError):
        _bind(resolution, project, state.run, item_id)
    monkeypatch.setattr(provider, "set_state", real_set_state)

    _bind(resolution, project, state.run, item_id)

    assert provider.get_item(item_id).fields.state == "in-progress"


def test_bind_of_a_closed_item_does_not_talk_about_starting(project, ccpr_root):
    resolution, state = _start_later_run(project, ccpr_root)
    item_id = make_work_item(project, type="epic", state="done")

    with pytest.raises(runs.WorkItemClosedError) as excinfo:
        _bind(resolution, project, state.run, item_id)

    assert "start" not in str(excinfo.value)


def test_close_with_mirror_open_resets_a_bound_work_item_to_open(project, ccpr_root):
    resolution, state = _start_later_run(project, ccpr_root)
    item_id = make_work_item(project, type="epic")
    _bind(resolution, project, state.run, item_id)

    runs.close(project, state.run, "end:abort", work_items_config=FILES_WORK_ITEMS_CONFIG, mirror="open")

    assert workitems.FilesWorkItemProvider(project).get_item(item_id).fields.state == "open"


def test_bind_ignores_an_epic_criterion_of_an_already_passed_phase(project, ccpr_root):
    resolution = make_resolution(
        "planning",
        ["p0", "p1"],
        work_item_mode="later",
        exit_criteria={"p0": [WorkItemsCriterion(type="workitems", check="epic-done")]},
    )
    state = runs.start(resolution, "planning", project, start_phase="p1", reason="entering mid-flow")
    story_id = make_work_item(project, type="story")

    bound = _bind(resolution, project, state.run, story_id)

    assert bound.work_item == story_id


def test_bind_enforces_an_epic_criterion_of_a_later_phase(project, ccpr_root):
    resolution = make_resolution(
        "planning",
        ["p0", "p1"],
        work_item_mode="later",
        exit_criteria={"p1": [WorkItemsCriterion(type="workitems", check="epic-done")]},
    )
    state = runs.start(resolution, "planning", project)
    story_id = make_work_item(project, type="story")

    with pytest.raises(runs.WorkItemNotAllowedError):
        _bind(resolution, project, state.run, story_id)


# -- bind_work_item: second fix pass -------------------------------------------


def test_rebinding_the_same_item_after_it_was_marked_done_is_refused_and_keeps_it_done(project, ccpr_root):
    resolution, state = _start_later_run(project, ccpr_root)
    item_id = make_work_item(project, type="epic")
    _bind(resolution, project, state.run, item_id)
    provider = workitems.FilesWorkItemProvider(project)
    provider.set_state(item_id, "done")

    with pytest.raises(runs.WorkItemClosedError) as excinfo:
        _bind(resolution, project, state.run, item_id)

    assert "start" not in str(excinfo.value)
    assert provider.get_item(item_id).fields.state == "done"


def test_rebinding_the_same_item_leaves_an_in_progress_item_alone(project, ccpr_root, monkeypatch):
    resolution, state = _start_later_run(project, ccpr_root)
    item_id = make_work_item(project, type="epic")
    _bind(resolution, project, state.run, item_id)
    provider = workitems.FilesWorkItemProvider(project)

    def _unexpected(item_id, state):
        raise AssertionError("an item that is already in-progress must not be written again")

    monkeypatch.setattr(provider, "set_state", _unexpected)
    monkeypatch.setattr(runs.workitems, "get_provider", lambda project_root, config, **_: provider)

    _bind(resolution, project, state.run, item_id)


def test_an_os_error_inside_bind_keeps_its_own_type(project, ccpr_root, monkeypatch):
    resolution, state = _start_later_run(project, ccpr_root)
    item_id = make_work_item(project, type="epic")

    def _boom(*args, **kwargs):
        raise FileNotFoundError("git is missing")

    monkeypatch.setattr(runs.gitops, "commit_only", _boom)

    with pytest.raises(FileNotFoundError, match="git is missing"):
        _bind(resolution, project, state.run, item_id)


def test_bind_on_a_missing_run_does_not_create_the_runs_dir(project, ccpr_root):
    resolution = make_resolution("planning", ["p0"], work_item_mode="later")

    with pytest.raises(runs.RunNotFoundError):
        _bind(resolution, project, "planning-ffff", "EPIC-1")

    assert not (project / ".ccpr-state" / "runs").exists()


# -- start_sprint: one sprint per iteration of a per-sprint phase ---------------


def _start_sprint_run(project, ccpr_root, **resolution_kwargs):
    resolution = make_resolution("software-project", ["sprint"], repeats={"sprint": "per-sprint"}, **resolution_kwargs)
    state = runs.start(resolution, "software-project", project)
    return resolution, state


def _start_sprint(resolution, project, run_id, **kwargs):
    return runs.start_sprint(resolution, project, run_id, work_items_config=FILES_WORK_ITEMS_CONFIG, **kwargs)


def test_start_sprint_creates_the_next_sprint_and_records_it_in_the_run_file(project, ccpr_root):
    resolution, state = _start_sprint_run(project, ccpr_root)

    started = _start_sprint(resolution, project, state.run, project_key="APP")

    assert started.sprint == "APP Sprint 1"
    assert runs.load_run(project, state.run).sprint == "APP Sprint 1"
    assert [s.name for s in workitems.FilesWorkItemProvider(project).list_sprints()] == ["APP Sprint 1"]


def test_start_sprint_commits_the_run_file_as_a_sprint_boundary(project, ccpr_root):
    resolution, state = _start_sprint_run(project, ccpr_root)

    _start_sprint(resolution, project, state.run, project_key="APP")

    assert git(project, "log", "-1", "--format=%s").strip() == f"chore(ccpr): {state.run} sprint"
    assert git(project, "status", "--porcelain", "--", f".ccpr-state/runs/{state.run}.md").strip() == ""


def test_start_sprint_without_a_project_key_uses_the_project_folder_name(project, ccpr_root):
    resolution, state = _start_sprint_run(project, ccpr_root)

    started = _start_sprint(resolution, project, state.run)

    assert started.sprint == f"{project.name} Sprint 1"


def test_start_sprint_continues_the_project_wide_counter(project, ccpr_root):
    resolution, state = _start_sprint_run(project, ccpr_root)
    provider = workitems.FilesWorkItemProvider(project)
    provider.create_sprint("APP Sprint 4")
    provider.create_sprint("OTHER Sprint 9")
    commit_all(project, "existing sprints")

    started = _start_sprint(resolution, project, state.run, project_key="APP")

    assert started.sprint == "APP Sprint 5"


def test_a_second_start_sprint_in_the_same_iteration_returns_the_recorded_sprint(project, ccpr_root):
    resolution, state = _start_sprint_run(project, ccpr_root)
    first = _start_sprint(resolution, project, state.run, project_key="APP")
    commits_before = git(project, "rev-list", "--count", "HEAD").strip()

    second = _start_sprint(resolution, project, state.run, project_key="APP")

    assert second.sprint == first.sprint == "APP Sprint 1"
    assert [s.name for s in workitems.FilesWorkItemProvider(project).list_sprints()] == ["APP Sprint 1"]
    assert git(project, "rev-list", "--count", "HEAD").strip() == commits_before


def test_start_sprint_is_refused_in_a_phase_that_does_not_repeat(project, ccpr_root):
    resolution = make_resolution("software-project", ["plain"])
    state = runs.start(resolution, "software-project", project)

    with pytest.raises(runs.SprintNotAllowedError, match="per-sprint"):
        _start_sprint(resolution, project, state.run)

    assert workitems.FilesWorkItemProvider(project).list_sprints() == []
    assert runs.load_run(project, state.run).sprint is None


def test_start_sprint_is_refused_for_a_closed_run(project, ccpr_root):
    resolution, state = _start_sprint_run(project, ccpr_root)
    runs.close(project, state.run, "done")

    with pytest.raises(runs.RunNotOpenError):
        _start_sprint(resolution, project, state.run)


def test_start_sprint_for_an_unknown_run_is_refused(project, ccpr_root):
    resolution, _state = _start_sprint_run(project, ccpr_root)

    with pytest.raises(runs.RunNotFoundError):
        _start_sprint(resolution, project, "software-project-ffff")


def test_start_sprint_needs_a_work_items_configuration(project, ccpr_root):
    resolution, state = _start_sprint_run(project, ccpr_root)

    with pytest.raises(runs.WorkItemConfigMissingError):
        runs.start_sprint(resolution, project, state.run, work_items_config=None)


@pytest.mark.parametrize("check", ["sprint-planned", "sprint-done"])
def test_start_without_a_work_item_is_refused_when_a_sprint_check_needs_the_epic(project, ccpr_root, check):
    resolution = make_resolution(
        "software-project",
        ["sprint"],
        work_item_mode="optional",
        repeats={"sprint": "per-sprint"},
        exit_criteria={"sprint": [WorkItemsCriterion(type="workitems", check=check)]},
    )

    with pytest.raises(runs.WorkItemModeError, match=check):
        runs.start(resolution, "software-project", project, work_items_config=FILES_WORK_ITEMS_CONFIG)


def test_start_sprint_works_in_a_run_started_mid_flow_at_a_per_sprint_phase(project, ccpr_root):
    resolution = make_resolution("software-project", ["p0", "sprint"], repeats={"sprint": "per-sprint"})
    state = runs.start(
        resolution,
        "software-project",
        project,
        start_phase="sprint",
        start_iteration=2,
        reason="joining at the third sprint",
    )

    started = _start_sprint(resolution, project, state.run, project_key="APP")

    assert started.iteration == 2
    assert started.sprint == "APP Sprint 1"


def test_start_sprint_is_refused_once_the_gate_has_passed_when_no_sprint_is_recorded(project, ccpr_root):
    resolution, state = _start_sprint_run(project, ccpr_root)
    runs.update(project, state.run, "test", gate_passed=True)

    with pytest.raises(runs.SprintNotAllowedError, match="gate"):
        _start_sprint(resolution, project, state.run, project_key="APP")

    assert workitems.FilesWorkItemProvider(project).list_sprints() == []


def test_start_sprint_returns_the_recorded_sprint_even_after_the_gate_has_passed(project, ccpr_root):
    resolution, state = _start_sprint_run(project, ccpr_root)
    _start_sprint(resolution, project, state.run, project_key="APP")
    runs.update(
        project,
        state.run,
        "test",
        gate_passed=True,
        decisions=[Decision(id="d1", question="q?", options=["a", "b"], state="open", kind="repeat")],
    )

    again = _start_sprint(resolution, project, state.run, project_key="APP")

    assert again.sprint == "APP Sprint 1"
    assert [s.name for s in workitems.FilesWorkItemProvider(project).list_sprints()] == ["APP Sprint 1"]


def test_start_sprint_is_refused_while_a_decision_is_open(project, ccpr_root):
    resolution, state = _start_sprint_run(project, ccpr_root)
    runs.update(
        project,
        state.run,
        "test",
        decisions=[Decision(id="d1", question="q?", options=["a", "b"], state="open", kind="repeat")],
    )

    with pytest.raises(runs.SprintNotAllowedError, match="decision"):
        _start_sprint(resolution, project, state.run, project_key="APP")

    assert workitems.FilesWorkItemProvider(project).list_sprints() == []


# -- start_sprint: the sprint worktree ----------------------------------------------


def _run_file_on(project, branch, run_id):
    return git(project, "show", f"{branch}:.ccpr-state/runs/{run_id}.md")


def _sprint_worktree(project, run_id):
    return worktrees.run_worktree_path(project, run_id)


def test_start_sprint_creates_the_sprint_worktree_and_leaves_the_main_checkout_on_its_branch(project, ccpr_root):
    resolution, state = _start_sprint_run(project, ccpr_root)
    base = gitops.current_branch(project)

    started = _start_sprint(resolution, project, state.run, project_key="APP")

    path = _sprint_worktree(project, state.run)
    assert gitops.current_branch(project) == base
    assert gitops.current_branch(path) == "sprint/APP-Sprint-1"
    assert started.sprint_worktree is True and started.sprint_base == base
    recorded = runs.load_run(project, state.run)
    assert recorded.sprint_worktree is True and recorded.sprint_base == base


def test_start_sprint_commits_the_run_file_on_the_base_branch_and_not_on_the_sprint_branch(project, ccpr_root):
    resolution, state = _start_sprint_run(project, ccpr_root)
    base = gitops.current_branch(project)
    head = gitops.rev_parse_head(project)

    _start_sprint(resolution, project, state.run, project_key="APP")

    assert git(project, "log", "-1", "--format=%s", base, "--").strip() == f"chore(ccpr): {state.run} sprint"
    assert "sprint: APP Sprint 1" in _run_file_on(project, base, state.run)
    assert "sprint_worktree: true" in _run_file_on(project, base, state.run)
    assert git(project, "rev-parse", "sprint/APP-Sprint-1").strip() == git(project, "rev-parse", f"{base}~1").strip()
    assert gitops.is_ancestor(project, head, "sprint/APP-Sprint-1")
    assert "sprint: APP Sprint 1" not in _run_file_on(project, "sprint/APP-Sprint-1", state.run)


def test_start_sprint_starts_the_branch_at_the_head_it_was_called_on_plus_the_sprint_list(project, ccpr_root):
    resolution, state = _start_sprint_run(project, ccpr_root)
    head = gitops.rev_parse_head(project)

    _start_sprint(resolution, project, state.run, project_key="APP")

    assert gitops.is_ancestor(project, head, "sprint/APP-Sprint-1")
    assert git(_sprint_worktree(project, state.run), "rev-parse", "HEAD") == git(
        project, "rev-parse", "sprint/APP-Sprint-1"
    )
    assert git(project, "rev-list", "--count", f"{head}..sprint/APP-Sprint-1").strip() == "1"  # the sprint list


def test_start_sprint_runs_the_setup_in_the_worktree_and_records_its_content_base(project, ccpr_root):
    resolution, state = _start_sprint_run(project, ccpr_root)
    marker = f'{sys.executable} -c \'open("setup-ran", "w").write("ok")\''

    started = _start_sprint(resolution, project, state.run, project_key="APP", setup_command=marker)

    path = _sprint_worktree(project, state.run)
    assert (path / "setup-ran").read_text() == "ok"
    assert not (project / "setup-ran").exists()
    assert started.worktree_iteration_content_base == readonly.compute_content_base(path)
    assert runs.load_run(project, state.run).worktree_iteration_content_base == started.worktree_iteration_content_base
    assert started.worktree_run_content_base is None


def test_start_sprint_pins_the_content_base_of_the_worktree_so_garbage_collection_keeps_it(project, ccpr_root):
    resolution, state = _start_sprint_run(project, ccpr_root)
    marker = f'{sys.executable} -c \'open("setup-made.txt", "w").write("ok")\''  # the worktree differs from the main checkout

    started = _start_sprint(resolution, project, state.run, project_key="APP", setup_command=marker)

    pinned = git(project, "for-each-ref", "--format=%(refname)", "refs/ccpr/baselines/").splitlines()
    assert f"refs/ccpr/baselines/{state.run}/{started.worktree_iteration_content_base}" in pinned


def test_start_sprint_with_a_failing_setup_removes_the_worktree_and_branch_and_names_the_way_out(project, ccpr_root):
    resolution, state = _start_sprint_run(project, ccpr_root)
    failing = f"{sys.executable} -c 'import sys; sys.exit(3)'"
    base = gitops.current_branch(project)

    with pytest.raises(runs.SprintNotRecordedError, match="exit status 3") as caught:
        _start_sprint(resolution, project, state.run, project_key="APP", setup_command=failing)

    assert "'APP Sprint 1' was created" in str(caught.value)
    assert "remove 'APP Sprint 1' from the sprint list" in str(caught.value)
    assert gitops.current_branch(project) == base
    assert not gitops.branch_exists(project, "sprint/APP-Sprint-1")
    assert not _sprint_worktree(project, state.run).exists()
    assert runs.load_run(project, state.run).sprint is None


def test_start_sprint_that_cannot_record_the_sprint_removes_the_worktree_and_the_branch(
    project, ccpr_root, monkeypatch
):
    resolution, state = _start_sprint_run(project, ccpr_root)

    def _fail(*_args, **_kwargs):
        raise EngineError("disk full")

    monkeypatch.setattr(runs, "update", _fail)
    with pytest.raises(runs.SprintNotRecordedError, match="disk full") as caught:
        _start_sprint(resolution, project, state.run, project_key="APP")

    message = str(caught.value)
    assert "remove 'APP Sprint 1' from the sprint list" in message
    assert "its worktree and branch were removed again" in message
    assert not gitops.branch_exists(project, "sprint/APP-Sprint-1")
    assert not _sprint_worktree(project, state.run).exists()
    assert git(project, "worktree", "list", "--porcelain").count("worktree ") == 1


@pytest.mark.parametrize(
    "owner, name",
    [(readonly, "compute_content_base"), (readonly, "pin"), (runs, "update")],
    ids=["content-base", "pin", "run-file-update"],
)
def test_start_sprint_interrupted_after_the_worktree_was_made_removes_it_and_lets_the_interrupt_through(
    project, ccpr_root, monkeypatch, owner, name
):
    resolution, state = _start_sprint_run(project, ccpr_root)

    def _interrupt(*_args, **_kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(owner, name, _interrupt)
    with pytest.raises(KeyboardInterrupt):
        _start_sprint(resolution, project, state.run, project_key="APP")

    assert not gitops.branch_exists(project, "sprint/APP-Sprint-1")
    assert not _sprint_worktree(project, state.run).exists()
    assert git(project, "worktree", "list", "--porcelain").count("worktree ") == 1
    assert runs.load_run(project, state.run).sprint is None


def test_start_sprint_that_cannot_record_or_remove_names_what_is_left_and_how_to_remove_it(
    project, ccpr_root, monkeypatch
):
    resolution, state = _start_sprint_run(project, ccpr_root)

    def _fail(*_args, **_kwargs):
        raise EngineError("disk full")

    def _fail_removing(_project_root, _created):
        raise worktrees.WorktreeError("the sprint worktree could not be removed completely: stuck")

    monkeypatch.setattr(runs, "update", _fail)
    monkeypatch.setattr(worktrees, "remove_run_worktree", _fail_removing)
    with pytest.raises(runs.SprintNotRecordedError, match="disk full") as caught:
        _start_sprint(resolution, project, state.run, project_key="APP")

    message = str(caught.value)
    assert "the sprint worktree could not be removed completely: stuck" in message
    assert "was removed again" not in message
    assert "remove 'APP Sprint 1' from the sprint list" in message
    assert gitops.branch_exists(project, "sprint/APP-Sprint-1")


def test_start_sprint_with_the_youtrack_provider_creates_the_worktree_and_records_its_base(
    project, ccpr_root, monkeypatch
):
    from test_engine_workitems_youtrack import _FakeYouTrack, make_config

    tracker = _FakeYouTrack()
    monkeypatch.setattr(
        workitems,
        "YouTrackWorkItemProvider",
        lambda root, config: YouTrackWorkItemProvider(root, config, token=tracker.token, request_json=tracker),
    )
    youtrack_config = WorkItemsConfig(provider="youtrack", youtrack=make_config())
    resolution, state = _start_sprint_run(project, ccpr_root)
    base = gitops.current_branch(project)

    started = runs.start_sprint(resolution, project, state.run, work_items_config=youtrack_config)

    assert started.sprint == "TESTPROJ Sprint 1"
    assert [v["name"] for v in tracker.bundle_values["Sprints"]] == ["TESTPROJ Sprint 1"]
    assert gitops.current_branch(_sprint_worktree(project, state.run)) == "sprint/TESTPROJ-Sprint-1"
    assert runs.load_run(project, state.run).sprint_base == base


def _detach(project):
    git(project, "checkout", "-q", "--detach")


def _dirty(project):
    (project / "README.md").write_text("changed\n")


def _in_merge(project):
    (project / "MERGE.md").write_text("x\n")
    commit_all(project, "side")
    side = gitops.current_branch(project)
    git(project, "checkout", "-q", "-b", "other", "HEAD~1")
    (project / "MERGE.md").write_text("y\n")
    commit_all(project, "other side")
    git(project, "checkout", "-q", side)
    subprocess.run(["git", "-C", str(project), "merge", "other"], capture_output=True, text=True)


def _on_sprint_branch(project):
    git(project, "checkout", "-q", "-b", "sprint/APP-Sprint-0")


def _on_item_branch(project):
    git(project, "checkout", "-q", "-b", "item/IC-1")


@pytest.mark.parametrize(
    "prepare, message",
    [
        (_detach, "detached HEAD"),
        (_dirty, "uncommitted changes"),
        (_in_merge, "merge is in progress"),
        (_on_sprint_branch, "sprint/APP-Sprint-0"),
        (_on_item_branch, "item/IC-1"),
    ],
    ids=["detached", "dirty", "git-operation", "sprint-branch", "item-branch"],
)
def test_start_sprint_refuses_an_unsuitable_checkout_before_anything_is_created(project, ccpr_root, prepare, message):
    resolution, state = _start_sprint_run(project, ccpr_root)
    prepare(project)
    head, branch = gitops.rev_parse_head(project), gitops.current_branch(project)

    with pytest.raises(EngineError, match=message):
        _start_sprint(resolution, project, state.run, project_key="APP")

    assert workitems.FilesWorkItemProvider(project).list_sprints() == []
    assert gitops.rev_parse_head(project) == head and gitops.current_branch(project) == branch
    assert not gitops.branch_exists(project, "sprint/APP-Sprint-1")
    assert not _sprint_worktree(project, state.run).exists()
    assert runs.load_run(project, state.run).sprint is None


def test_start_sprint_with_an_invalid_branch_name_records_nothing_and_names_the_way_out(project, ccpr_root):
    resolution, state = _start_sprint_run(project, ccpr_root)
    branch = gitops.current_branch(project)

    with pytest.raises(runs.SprintNotRecordedError) as caught:
        _start_sprint(resolution, project, state.run, project_key="A..B")

    message = str(caught.value)
    assert "'A..B Sprint 1' was created" in message and "sprint/A..B-Sprint-1" in message
    assert "remove 'A..B Sprint 1' from the sprint list" in message
    assert gitops.current_branch(project) == branch
    assert not _sprint_worktree(project, state.run).exists()
    assert runs.load_run(project, state.run).sprint is None


def test_start_sprint_with_an_existing_branch_records_nothing_and_names_the_way_out(project, ccpr_root):
    resolution, state = _start_sprint_run(project, ccpr_root)
    branch = gitops.current_branch(project)
    git(project, "branch", "sprint/APP-Sprint-1")

    with pytest.raises(runs.SprintNotRecordedError, match="already exists") as caught:
        _start_sprint(resolution, project, state.run, project_key="APP")

    assert "remove 'APP Sprint 1' from the sprint list" in str(caught.value)
    assert gitops.current_branch(project) == branch
    assert not _sprint_worktree(project, state.run).exists()
    assert runs.load_run(project, state.run).sprint is None


def test_start_sprint_with_something_at_the_worktree_path_records_nothing_and_leaves_it_alone(project, ccpr_root):
    resolution, state = _start_sprint_run(project, ccpr_root)
    path = _sprint_worktree(project, state.run)
    path.mkdir(parents=True)
    (path / "mine.txt").write_text("keep\n")

    with pytest.raises(runs.SprintNotRecordedError, match="already exists") as caught:
        _start_sprint(resolution, project, state.run, project_key="APP")

    assert str(path) in str(caught.value)
    assert (path / "mine.txt").read_text() == "keep\n"
    assert not gitops.branch_exists(project, "sprint/APP-Sprint-1")
    assert runs.load_run(project, state.run).sprint is None


def test_start_sprint_is_refused_for_a_run_that_builds_in_a_worktree_of_its_own(project, ccpr_root):
    resolution, state = _start_sprint_run(project, ccpr_root, worktree=True)

    with pytest.raises(runs.SprintNotAllowedError, match="worktree of its own"):
        _start_sprint(resolution, project, state.run, project_key="APP")

    assert workitems.FilesWorkItemProvider(project).list_sprints() == []
    assert not gitops.branch_exists(project, "sprint/APP-Sprint-1")
    assert runs.load_run(project, state.run).sprint is None


def test_a_recorded_sprint_is_handed_back_without_touching_branches_or_the_worktree(project, ccpr_root):
    resolution, state = _start_sprint_run(project, ccpr_root)
    _start_sprint(resolution, project, state.run, project_key="APP")
    _dirty(project)

    again = _start_sprint(resolution, project, state.run, project_key="APP")

    assert again.sprint == "APP Sprint 1"
    assert gitops.current_branch(_sprint_worktree(project, state.run)) == "sprint/APP-Sprint-1"
    assert git(project, "branch", "--list", "sprint/*", "--format=%(refname:short)").split() == ["sprint/APP-Sprint-1"]


# -- a run file with git conflict markers (IC-122) ------------------------------------


def _conflict_marked(text, *, around_whole_file):
    """What a failed merge leaves in a run file: both sides, wrapped in markers."""
    if around_whole_file:
        return f"<<<<<<< HEAD\n{text}=======\n{text.replace('open', 'closed', 1)}>>>>>>> other\n"
    lines = text.splitlines(keepends=True)
    return "".join(
        [lines[0], "<<<<<<< HEAD\n", lines[1], "=======\n", "run: other-1111\n", ">>>>>>> other\n", *lines[2:]]
    )


@pytest.fixture(params=[True, False], ids=["whole-file", "inside-frontmatter"])
def conflicted_run(request, project, ccpr_root):
    state = runs.start(make_resolution("bugfix", ["p5-implementation"]), "bugfix", project)
    path = project / ".ccpr-state" / "runs" / f"{state.run}.md"
    path.write_text(_conflict_marked(path.read_text(), around_whole_file=request.param))
    return project, state.run, path


def test_loading_a_run_file_with_conflict_markers_says_to_resolve_the_merge_conflict(conflicted_run):
    project, run_id, path = conflicted_run

    with pytest.raises(runs.RunFileError) as caught:
        runs.load_run(project, run_id)

    assert f"resolve the merge conflict in {path}" in str(caught.value)


def test_listing_a_run_file_with_conflict_markers_reports_the_merge_conflict_as_the_issue(conflicted_run):
    project, _run_id, path = conflicted_run

    result = runs.list_open(project)

    assert result.runs == []
    [issue] = result.issues
    assert f"resolve the merge conflict in {path}" in issue.format()


def test_a_run_file_with_a_stray_separator_line_is_not_taken_for_a_conflict(project, ccpr_root):
    state = runs.start(make_resolution("bugfix", ["p5-implementation"]), "bugfix", project)
    path = project / ".ccpr-state" / "runs" / f"{state.run}.md"
    path.write_text(path.read_text().replace("---\n", "---\nbroken: [\n=======\n", 1))

    with pytest.raises(EngineError) as caught:
        runs.load_run(project, state.run)

    assert "merge conflict" not in str(caught.value)


def test_start_sprint_names_the_created_sprint_when_recording_it_in_the_run_fails(project, ccpr_root, monkeypatch):
    resolution, state = _start_sprint_run(project, ccpr_root)
    real_commit_only = gitops.commit_only

    def _reject_the_run_commit(repo_root, path, message):
        if f"{state.run} sprint" in message:
            raise gitops.GitError("simulated git-hook rejection")
        return real_commit_only(repo_root, path, message)

    monkeypatch.setattr(runs.gitops, "commit_only", _reject_the_run_commit)

    with pytest.raises(runs.SprintNotRecordedError, match="APP Sprint 1"):
        _start_sprint(resolution, project, state.run, project_key="APP")

    assert runs.load_run(project, state.run).sprint is None


def test_a_run_state_with_only_ccpr_version_is_written_without_a_ccpr_ref_line(project, ccpr_root):
    resolution = make_resolution("bugfix", ["p5-implementation"])
    state = runs.start(resolution, "bugfix", project)

    runs.update(project, state.run, "test", ccpr_version="0.4.0", ccpr_ref=None)

    text = (project / ".ccpr-state" / "runs" / f"{state.run}.md").read_text(encoding="utf-8")
    assert "ccpr_version: 0.4.0\n" in text
    assert "ccpr_ref" not in text
    assert runs.load_run(project, state.run).ccpr_ref is None


def test_a_closed_run_file_with_only_ccpr_ref_loads(project):
    runs_dir = project / ".ccpr-state" / "runs"
    runs_dir.mkdir(parents=True)
    (runs_dir / "bugfix-aaaa.md").write_text(
        "---\nrun: bugfix-aaaa\nstatus: closed\nrecipe: bugfix\nrecipe_version: 1\n"
        "ccpr_ref: deadbeef\nphase: p5-implementation\niteration: 0\ngate_attempts: 0\n"
        "decisions: []\n---\n",
        encoding="utf-8",
    )

    state = runs.load_run(project, "bugfix-aaaa")

    assert (state.status, state.ccpr_ref, state.ccpr_version) == ("closed", "deadbeef", None)
