"""Shared test helpers for the engine test modules (not collected by
pytest itself -- imported explicitly, hence the leading underscore).
"""

import subprocess

from ccpr.engine.workitems.files import FilesWorkItemProvider
from ccpr.resolver import ResolvedPhaseEntry, ResolvedPlaybook, Resolution, Source
from ccpr.schema.config import WorkItemsConfig
from ccpr.schema.phase import PhaseManifest
from ccpr.schema.playbook import MilestonePolicy, PhaseEntry, Playbook, WorkItemPolicy

# A `work_items` config for the `files` provider -- the engine tests
# that exercise `runs.start()`/`runs.close()`'s work-item validation and
# mirroring need a real, resolvable provider, not just an arbitrary
# string id.
FILES_WORK_ITEMS_CONFIG = WorkItemsConfig(provider="files")


def git(root, *args):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout


def init_repo(root):
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q")
    git(root, "config", "user.email", "test@example.com")
    git(root, "config", "user.name", "Test")
    return root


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


def make_resolved_playbook(
    playbook_id,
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
    summary="test playbook",
):
    """A `ResolvedPlaybook` built directly from dataclasses (not the
    file-based resolver) so engine tests don't need real playbook/phase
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
    playbook = Playbook(
        id=playbook_id,
        version=version,
        title=playbook_id.title(),
        summary=summary,
        work_item=WorkItemPolicy(mode=work_item_mode, types=work_item_types),
        phases=[
            PhaseEntry(use=phase_id, outcomes=outcomes.get(phase_id), repeat=repeats.get(phase_id))
            for phase_id in phase_ids
        ],
        milestone=MilestonePolicy(mode=milestone_mode),
        dod=dod,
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
    return ResolvedPlaybook(playbook=playbook, source=source, path="/dev/null", phases=phases)


def make_resolution(playbook_id, phase_ids, *, version=1, work_item_mode="none", **kwargs):
    resolved = make_resolved_playbook(
        playbook_id, phase_ids, version=version, work_item_mode=work_item_mode, **kwargs
    )
    return Resolution(sources=[], playbooks={playbook_id: resolved}, errors=[], warnings=[])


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
