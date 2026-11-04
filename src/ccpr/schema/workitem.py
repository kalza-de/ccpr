"""Work-item and milestone schema.

Provider-agnostic shape shared by every work-item provider (see
`ccpr.engine.workitems`): a `WorkItem` is one epic/story/bug/task, a
`Milestone` groups items under an optional target date. Neither carries
provider-specific concepts. The Markdown body (description, acceptance
criteria) is not part of the schema; `ccpr.schema.document` carries it
alongside the parsed frontmatter.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

_TARGET_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

WorkItemState = Literal["open", "ready", "in-progress", "resolved", "done", "wont-do"]

# Single source of truth for "open" vs "terminal", imported by
# ccpr.engine.gate, ccpr.commands.workitem_view, ccpr.engine.runs and
# ccpr.commands.workitem_cmd. That they partition `WorkItemState` is
# checked in tests/test_schema_workitem.py, not by an `assert` here
# (which `python -O` strips).
# `ready` = can be built without a human (Definition of Ready); `resolved` = built,
# reviewed, tests green, waiting for acceptance. Both are still open work.
OPEN_STATES = ("open", "ready", "in-progress", "resolved")
# A run starting on an item moves it on from either of these to `in-progress`.
UNSTARTED_STATES = ("open", "ready")
TERMINAL_STATES = ("done", "wont-do")


@dataclass
class WorkItem:
    """One item tracked by a work-item provider: an epic, story, bug or task."""

    id: str  # provider-assigned id, e.g. `wi-a1b2c3` for the files provider
    title: str  # short human-readable summary
    type: Literal["epic", "story", "bug", "task"]
    state: WorkItemState
    priority: Literal["critical", "high", "medium", "low"]
    parent: str | None = None  # id of the epic this item belongs to, if any
    milestone: str | None = None  # milestone name (Milestone.name) this item is assigned to, if any
    sprint: str | None = None  # sprint name (Sprint.name) this item is assigned to, if any -- at most one
    source: str | None = None  # free text provenance, e.g. a gate decision id or inbox entry id
    # ids of the items that must be `done` before this one is built; may cross epics.
    depends_on: list[str] = field(default_factory=list)

    def validate(self):
        issues = []
        if self.type == "epic" and self.parent is not None:
            issues.append("parent: an epic must not have a parent")
        if self.id in self.depends_on:
            issues.append(f"depends_on: {self.id!r} must not depend on itself")
        repeated = sorted({dep for dep in self.depends_on if self.depends_on.count(dep) > 1})
        if repeated:
            issues.append(f"depends_on: {', '.join(repr(dep) for dep in repeated)} listed more than once")
        return issues


# One item's dependency on an id nothing resolves: a typo, a deleted item, or an
# item of another project (not supported -- a tracker link to one reads back as
# an id this project does not know).
UNKNOWN_DEPENDENCY_REASON = (
    "depends on unknown work item {dep!r} (it must be an item of this project; "
    "dependencies on other projects are not supported)"
)


@dataclass(frozen=True)
class DependencyProblem:
    """One thing wrong with the dependency graph. `item_id` is the item to
    blame (for a cycle: its smallest member); `involved` every item the
    problem touches, so a write can ignore problems it did not cause.
    """

    item_id: str
    reason: str
    involved: frozenset


def dependency_problems(depends_by_id):
    """Every unknown id, self-dependency and cycle in `{item_id: [dep ids]}`.

    Pure and provider-independent: the files store checks it on every load
    (`ccpr check`), the writers of every provider check it before a write.
    """
    problems = []
    for item_id in sorted(depends_by_id):
        for dep in depends_by_id[item_id]:
            if dep == item_id:
                problems.append(DependencyProblem(item_id, f"{item_id!r} depends on itself", frozenset({item_id})))
            elif dep not in depends_by_id:
                problems.append(
                    DependencyProblem(item_id, UNKNOWN_DEPENDENCY_REASON.format(dep=dep), frozenset({item_id}))
                )

    finished = set()
    for start in sorted(depends_by_id):
        if start in finished:
            continue
        path = [start]
        iterators = [iter(sorted(depends_by_id[start]))]
        while iterators:
            dep = next(iterators[-1], None)
            if dep is None:
                finished.add(path.pop())
                iterators.pop()
            elif dep == path[-1] or dep not in depends_by_id or dep in finished:
                continue  # reported above, or already explored
            elif dep in path:
                cycle = path[path.index(dep) :]
                problems.append(
                    DependencyProblem(
                        min(cycle),
                        f"dependency cycle: {' -> '.join([*cycle, dep])}",
                        frozenset(cycle),
                    )
                )
            else:
                path.append(dep)
                iterators.append(iter(sorted(depends_by_id[dep])))
    return problems


@dataclass
class Milestone:
    """A milestone work items can be grouped under."""

    name: str  # unique -- the key milestones and work items reference each other by
    target: str | None = None  # ISO date (YYYY-MM-DD), informational only
    description: str | None = None
    released: bool = False  # set by `ccpr milestone release`; a file without the key is not released

    def validate(self):
        if self.target is None:
            return []
        if not _TARGET_DATE_RE.match(self.target):
            return [f"target: must be an ISO date (YYYY-MM-DD), got {self.target!r}"]
        try:
            date.fromisoformat(self.target)
        except ValueError:
            return [f"target: {self.target!r} is not a valid calendar date"]
        return []


@dataclass
class MilestonesFile:
    """The full contents of `.ccpr-state/milestones.yml` -- a plain YAML
    document (no frontmatter fence), like `ccpr.config.yml`.
    """

    milestones: list[Milestone] = field(default_factory=list)


@dataclass
class Sprint:
    """A sprint work items can be assigned to. Named `<KEY> Sprint <N>`."""

    name: str  # unique -- the key sprints and work items reference each other by


@dataclass
class SprintsFile:
    """The full contents of `.ccpr-state/sprints.yml` -- a plain YAML
    document like `milestones.yml`.
    """

    sprints: list[Sprint] = field(default_factory=list)
