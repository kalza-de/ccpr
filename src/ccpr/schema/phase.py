"""Phase manifest schema: one reusable phase (steps, team, exit criteria)."""

import re
from dataclasses import dataclass, field

from .criteria import Criterion, pathspec_problems

# One id part of a step reference, same shape as a recipe/phase id.
_REFERENCE_PART = r"[a-z0-9]+(?:-[a-z0-9]+)*"
# `<phase-id>/<step-id>`: exactly one slash between two valid ids, so no
# traversal (`..`), leading slash, second slash or empty part gets through.
STEP_REFERENCE_PATTERN = re.compile(rf"({_REFERENCE_PART})/({_REFERENCE_PART})\Z")


def split_step_reference(step_id):
    """`(phase_id, step_id)` for a `<phase-id>/<step-id>` step entry, `None`
    for a plain step id. A string with a slash that is not a valid
    reference also gives `None`; `PhaseManifest.validate` rejects it."""
    match = STEP_REFERENCE_PATTERN.match(step_id)
    return match.groups() if match else None


@dataclass
class ParallelStep:
    """A group of step ids that run in parallel within the phase."""

    parallel: list[str]  # step ids that run in parallel


# A step entry in the ordered `steps` list: either a plain step id, or
# a `{parallel: [...]}` group of step ids that run together.
StepEntry = str | ParallelStep
StepEntries = list[StepEntry]


@dataclass
class PhaseManifest:
    """A reusable phase: its team, ordered steps and exit criteria."""

    id: str  # phase id, referenced by a recipe's phase entries
    title: str  # short human-readable name
    tags: list[str]  # free-form labels, e.g. ["build", "review"]
    team: list[str]  # default agent team for this phase
    inputs: list[str]  # documents/artifacts this phase expects to exist
    outputs: list[str]  # documents/artifacts this phase produces
    steps: StepEntries  # ordered step ids, with optional parallel groups; '<phase-id>/<step-id>' reuses a step file of another phase
    exit: list[Criterion]  # criteria that must hold before the phase gate passes
    gate_by: str | None = None  # agent that judges the gate; must not be a team member
    read_only: bool = False  # the phase's working tree must not change; gate adds a "read-only" criterion
    # Pathspecs the phase legitimately writes although the gate's default `unchanged` check
    # protects them (see `ccpr.engine.gate`); excluded from that check.
    may_change: list[str] = field(default_factory=list)

    _removed_fields = {
        "mcp_tools": "removed -- the MCP tool guard no longer exists; delete the line",
    }

    def validate(self):
        errors = pathspec_problems("may_change", self.may_change)
        if self.read_only and self.may_change:
            errors.append("may_change: has no effect on a read_only phase, which must leave the whole project alone")
        if self.gate_by is not None and self.gate_by in self.team:
            errors.append(f"gate_by: {self.gate_by!r} must not also be a member of 'team'")

        seen = set()
        for i, entry in enumerate(self.steps):
            step_ids = entry.parallel if isinstance(entry, ParallelStep) else [entry]
            for step_id in step_ids:
                if "/" in step_id and split_step_reference(step_id) is None:
                    errors.append(
                        f"steps[{i}]: invalid step reference {step_id!r}, "
                        "expected '<phase-id>/<step-id>' with exactly one '/' between two lowercase ids"
                    )
                if step_id in seen:
                    errors.append(f"steps[{i}]: duplicate step id {step_id!r}")
                seen.add(step_id)

        return errors
