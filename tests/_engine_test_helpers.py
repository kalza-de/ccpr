"""Shared test helpers for the engine test modules (not collected by
pytest itself -- imported explicitly, hence the leading underscore).
"""

import subprocess

from ccpr.engine import gitops, runs
from ccpr.engine.workitems.files import FilesWorkItemProvider
from ccpr.resolver import ResolvedPhaseEntry, ResolvedRecipe, Resolution, Source
from ccpr.schema.config import WorkItemsConfig
from ccpr.schema.phase import PhaseManifest
from ccpr.schema.recipe import MilestonePolicy, PhaseEntry, Recipe, WorkItemPolicy

# A `work_items` config for the `files` provider -- the engine tests
# that exercise `runs.start()`/`runs.close()`'s work-item validation and
# mirroring need a real, resolvable provider, not just an arbitrary
# string id.
FILES_WORK_ITEMS_CONFIG = WorkItemsConfig(provider="files")


def git(root, *args):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout


def init_repo(root, *, ignore_worktrees=True):
    """A fresh git repository at `root`; `ignore_worktrees` has git ignore `.ccpr-worktrees/` through
    `.git/info/exclude` (what the managed `.gitignore` block of `ccpr init` does), which ccpr requires before
    it builds a worktree there."""
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q")
    git(root, "config", "user.email", "test@example.com")
    git(root, "config", "user.name", "Test")
    if ignore_worktrees:
        exclude = root / ".git" / "info" / "exclude"
        exclude.parent.mkdir(exist_ok=True)
        with exclude.open("a", encoding="utf-8") as handle:
            handle.write(".ccpr-worktrees/\n")
    return root


def mark_run_closed(project, run_id):
    """Rewrite an open run's file with `status: closed` through the engine's own
    writer (closing normally deletes the file, so no engine path leaves one).
    """
    runs.update(project, run_id, "close-fixture", status="closed")


def commit_run_file_as_engine(project, run_id, event="test"):
    """Commit the run file as it is on disk under the engine's subject, so a test
    that edits the file by hand does not raise `UnverifiedRunCommitWarning` on
    the next read of the run file.
    """
    gitops.commit_only(project, f".ccpr-state/runs/{run_id}.md", f"chore(ccpr): {run_id} {event}")


def commit_all(root, message):
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)


def make_phase_manifest(phase_id, *, exit=None):
    return PhaseManifest(
        id=phase_id,
        title=phase_id.title(),
        tags=[],
        team=[],
        inputs=[],
        outputs=[],
        steps=[],
        exit=exit or [],
    )


def make_resolved_recipe(
    recipe_id,
    phase_ids,
    *,
    version=1,
    work_item_mode="none",
    work_item_types=None,
    milestone_mode="none",
    source=None,
    step_groups=None,
    outcomes=None,
    repeats=None,
    dod=None,
    exit_criteria=None,
    summary="test recipe",
    worktree=False,
):
    """A `ResolvedRecipe` built directly from dataclasses (not the
    file-based resolver) so engine tests don't need real recipe/phase
    files on disk.

    `step_groups`, `outcomes`, `repeats` and `exit_criteria` are
    optional `phase_id -> ...` overrides for phases that need them (a
    parallel group, a declared outcome map, a `repeat: per-sprint`
    entry, a phase manifest's own `exit` criteria list); phases not
    mentioned keep the empty/`None` defaults.
    """
    source = source or Source("ccpr", "ccpr", "/dev/null")
    step_groups = step_groups or {}
    outcomes = outcomes or {}
    repeats = repeats or {}
    exit_criteria = exit_criteria or {}
    recipe = Recipe(
        id=recipe_id,
        version=version,
        title=recipe_id.title(),
        summary=summary,
        work_item=WorkItemPolicy(mode=work_item_mode, types=work_item_types),
        phases=[
            PhaseEntry(use=phase_id, outcomes=outcomes.get(phase_id), repeat=repeats.get(phase_id))
            for phase_id in phase_ids
        ],
        milestone=MilestonePolicy(mode=milestone_mode),
        dod=dod,
        worktree=worktree,
    )
    phases = [
        ResolvedPhaseEntry(
            use=phase_id,
            manifest=make_phase_manifest(phase_id, exit=exit_criteria.get(phase_id)),
            steps=[],
            step_groups=step_groups.get(phase_id, []),
            team=[],
            gate_by=None,
            outcomes=outcomes.get(phase_id),
            repeat=repeats.get(phase_id),
        )
        for phase_id in phase_ids
    ]
    return ResolvedRecipe(recipe=recipe, source=source, path="/dev/null", phases=phases)


def make_resolution(recipe_id, phase_ids, *, version=1, work_item_mode="none", **kwargs):
    resolved = make_resolved_recipe(recipe_id, phase_ids, version=version, work_item_mode=work_item_mode, **kwargs)
    return Resolution(sources=[], recipes={recipe_id: resolved}, errors=[], warnings=[])


def make_work_item(project_root, *, type="task", state="open", priority="medium", title="test item"):
    """Create a real item in the `files` work-item store under
    `project_root` and return its id -- `runs.start()`/`runs.close()`
    validate/mirror against a real provider now, so a test exercising
    that needs an id the provider actually resolves, not an arbitrary
    string.
    """
    provider = FilesWorkItemProvider(project_root)
    item = provider.create_item(title=title, type=type, priority=priority, state=state)
    return item.fields.id


def record_verdict(resolution, project_root, run_id, config, judgements=None):
    """Evaluate the due gate and record the verdict in one call (the two-step
    `gate.evaluate()` + `gate.record()` the `ccpr gate` command performs).
    """
    from ccpr.engine import gate

    return gate.record(gate.evaluate(resolution, project_root, run_id, config), config, judgements)


def evaluate_report(resolution, project_root, run_id, config):
    """The unrecorded `GateReport` of `gate.evaluate()`."""
    from ccpr.engine import gate

    return gate.evaluate(resolution, project_root, run_id, config).report


def decide_repeat(resolution, project_root, run_id, decision_id, option):
    """Resolve a repeat decision and return the updated `RunState`."""
    from ccpr.engine import gate

    return gate.decide(resolution, project_root, run_id, decision_id, option).run_state
