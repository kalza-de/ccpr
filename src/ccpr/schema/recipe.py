"""Recipe schema: the ordered list of phases a run works through."""

import re
from dataclasses import dataclass, field
from typing import Literal

from .criteria import (
    Criterion,
    WorkItemsCriterion,
    workitems_check_requires_epic_work_item,
    workitems_check_requires_milestone,
)

# Anchored with \Z (not $): $ also matches right before a trailing
# newline, which would let "bugfix\n" slip through as a valid id.
ID_PATTERN = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*\Z")
BASED_ON_PATTERN = re.compile(r"([a-z0-9]+(?:-[a-z0-9]+)*)@([0-9]+)\Z")
OUTCOME_TARGET_PATTERN = re.compile(r"\Acontinue\Z|\Aend:.+\Z|\Ahandoff:[a-z0-9]+(?:-[a-z0-9]+)*\Z")


WorkItemMode = Literal["required", "optional", "later", "none"]
RunRequirements = list[Literal["inbox-empty"]] | None


@dataclass
class WorkItemPolicy:
    """Whether and how this recipe ties to an external work item.

    `types`, when given, is enforced by `ccpr.engine.runs.start()`
    against the referenced item's actual type -- a run is refused if
    it doesn't match. `None` means no restriction.
    """

    mode: WorkItemMode  # whether a work item is required (`later`: may be bound after the start)
    types: list[Literal["epic", "story", "bug", "task"]] | None = None  # allowed types; None = no restriction


@dataclass
class MilestonePolicy:
    """Whether and how this recipe ties to an external milestone.

    Declared the same shape as `WorkItemPolicy` for consistency, but
    with no `types` equivalent -- a milestone has no sub-kind to
    restrict. `mode` defaults to `"none"` so an existing recipe that
    doesn't mention milestones at all keeps working unchanged.
    """

    mode: Literal["required", "optional", "none"] = "none"


@dataclass
class PhaseEntry:
    """One slot in a recipe's ordered phase list."""

    use: str  # phase id, referencing a phase manifest
    team: list[str] | None = None  # overrides the phase's default team; [] = orchestrator only
    # Outcome name -> "continue" | "end:<reason>" | "handoff:<recipe-id>". The
    # one field with arbitrary keys besides project-config commands.
    outcomes: dict[str, str] | None = None  # outcome name -> target (continue/end:.../handoff:...)
    repeat: Literal["per-sprint"] | None = None  # repeat this entry, e.g. once per sprint

    _removed_fields = {
        "mcp_tools": "removed -- the MCP tool guard no longer exists; delete the line",
    }

    def validate(self):
        errors = []
        if self.outcomes:
            for name, target in self.outcomes.items():
                if not OUTCOME_TARGET_PATTERN.match(target):
                    errors.append(
                        f"outcomes.{name}: {target!r} must be 'continue', 'end:<reason>' or 'handoff:<recipe-id>'"
                    )
        return errors


@dataclass
class Recipe:
    """An ordered phase sequence plus its definition of done."""

    id: str  # kebab-case recipe id
    version: int  # monotonically increasing revision of this recipe
    title: str  # short human-readable name
    summary: str  # one- to two-sentence description of what this recipe is for
    work_item: WorkItemPolicy
    phases: list[PhaseEntry]  # ordered list of phases this recipe runs through
    milestone: MilestonePolicy = field(default_factory=lambda: MilestonePolicy(mode="none"))
    dod: list[Criterion] | None = None  # definition of done for the whole recipe
    based_on: str | None = None  # "<recipe-id>@<version>" this recipe derives from
    requires: RunRequirements = None  # conditions `ccpr runs start` checks before it writes anything
    worktree: bool = False  # true: `ccpr runs start` creates the run's own git worktree and branch

    def validate(self):
        errors = []
        if not ID_PATTERN.match(self.id):
            errors.append(f"id: {self.id!r} is not a valid kebab-case id")
        if self.version < 1:
            errors.append(f"version: must be >= 1, got {self.version}")
        if not self.phases:
            errors.append("phases: must not be empty")
        if self.based_on is not None and not BASED_ON_PATTERN.match(self.based_on):
            errors.append(f"based_on: {self.based_on!r} must look like '<recipe-id>@<version>'")
        errors.extend(self._dod_workitems_policy_errors())
        return errors

    def _dod_workitems_policy_errors(self):
        """Errors for a `dod` `workitems` criterion this recipe's own
        `work_item`/`milestone` policy can never satisfy:
        `epic-done`/`epic-planned`/`epic-bound` need a work item allowed (and `epic`
        among `types` if restricted); `milestone-done` and `milestone-released`
        need a milestone.

        A phase manifest's `exit` criteria get the equivalent check in
        `ccpr.resolver._cross_check()`, per recipe/phase pairing,
        since one manifest can be reused by recipes with different
        policies.
        """
        errors = []
        for i, criterion in enumerate(self.dod or []):
            if not isinstance(criterion, WorkItemsCriterion):
                continue
            if workitems_check_requires_epic_work_item(criterion.check):
                if self.work_item.mode == "none":
                    errors.append(f"dod[{i}]: {criterion.check!r} requires a work item, but work_item.mode is 'none'")
                elif self.work_item.types is not None and "epic" not in self.work_item.types:
                    errors.append(
                        f"dod[{i}]: {criterion.check!r} requires the work item to be an epic, but "
                        f"work_item.types ({self.work_item.types}) excludes 'epic'"
                    )
            elif workitems_check_requires_milestone(criterion.check) and self.milestone.mode == "none":
                errors.append(f"dod[{i}]: {criterion.check!r} requires a milestone, but milestone.mode is 'none'")
        return errors
