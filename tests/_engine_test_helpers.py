"""Shared test helpers for the engine test modules (not collected by
pytest itself -- imported explicitly, hence the leading underscore).
"""

import subprocess

from ccpr.resolver import ResolvedPhaseEntry, ResolvedPlaybook, Resolution, Source
from ccpr.schema.phase import PhaseManifest
from ccpr.schema.playbook import PhaseEntry, Playbook, WorkItemPolicy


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


def make_phase_manifest(phase_id):
    return PhaseManifest(
        id=phase_id,
        title=phase_id.title(),
        tags=[],
        team=[],
        inputs=[],
        outputs=[],
        steps=[],
        exit=[],
    )


def make_resolved_playbook(
    playbook_id,
    phase_ids,
    *,
    version=1,
    work_item_mode="none",
    source=None,
    step_groups=None,
    outcomes=None,
    repeats=None,
    dod=None,
):
    """A `ResolvedPlaybook` built directly from dataclasses (not the
    file-based resolver) so engine tests don't need real playbook/phase
    files on disk.

    `step_groups`, `outcomes` and `repeats` are optional `phase_id ->
    ...` overrides for phases that need them (a parallel group, a
    declared outcome map, a `repeat: per-sprint` entry); phases not
    mentioned keep the empty/`None` defaults.
    """
    source = source or Source("ccpr", "ccpr", "/dev/null")
    step_groups = step_groups or {}
    outcomes = outcomes or {}
    repeats = repeats or {}
    playbook = Playbook(
        id=playbook_id,
        version=version,
        title=playbook_id.title(),
        summary="test playbook",
        work_item=WorkItemPolicy(mode=work_item_mode),
        phases=[
            PhaseEntry(use=phase_id, outcomes=outcomes.get(phase_id), repeat=repeats.get(phase_id))
            for phase_id in phase_ids
        ],
        dod=dod,
    )
    phases = [
        ResolvedPhaseEntry(
            use=phase_id,
            manifest=make_phase_manifest(phase_id),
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
