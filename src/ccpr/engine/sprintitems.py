"""Which item of the sprint is built next.

An item is **pickable** when it is in the sprint, its state is `ready` and
every item in its `depends_on` is `done`. Items come by priority (critical
first), then by id. Read-only: nothing here changes an item.

For every unfinished item that is not picked the result says why, so a human
or a runner that finds nothing pickable can see what is holding the sprint back.
"""

from dataclasses import dataclass, field

from ..schema.workitem import TERMINAL_STATES
from .itemflow import QUESTIONS_HEADING, section_entries

_PRIORITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


@dataclass
class Waiting:
    """An unfinished item of the sprint that is not (yet) pickable."""

    id: str
    title: str
    state: str
    reason: str


@dataclass
class NextItem:
    item: object | None  # provider `Item`, or `None` when nothing is pickable
    remaining: list = field(default_factory=list)  # Waiting, in pick order


def _why_not(item, project_items):
    """The reason `item` is not pickable, or `None` if it is."""
    state = item.fields.state
    if state == "open":
        questions = len(section_entries(item.body, QUESTIONS_HEADING))
        if questions:
            return f"open, {questions} open question(s) in the ticket"
        return "open, not ready (nobody confirmed it can be built without a human)"
    if state == "in-progress":
        return "in-progress (a session is or was working on it)"
    if state == "resolved":
        return "resolved, waiting for acceptance"
    for dep_id in item.fields.depends_on:
        dep = project_items.get(dep_id)
        if dep is None:
            # Not in this project's listing (a typo, a deleted item, another project's issue): never
            # fetched, it blocks.
            return f"depends on {dep_id} (unknown: not an item of this project)"
        if dep.fields.state != "done":
            return f"depends on {dep_id} ({dep.fields.state})"
    return None


def next_item(provider, sprint):
    """The next pickable item of `sprint` and the reasons for the others."""
    project_items = {item.fields.id: item for item in provider.list_items()}
    items = sorted(
        (item for item in project_items.values() if item.fields.sprint == sprint),
        key=lambda item: (_PRIORITY_ORDER[item.fields.priority], item.fields.id),
    )
    picked = None
    remaining = []
    for item in items:
        if item.fields.state in TERMINAL_STATES:
            continue
        reason = _why_not(item, project_items)
        if reason is None and picked is None:
            picked = item
        elif reason is not None:
            remaining.append(Waiting(item.fields.id, item.fields.title, item.fields.state, reason))
    return NextItem(item=picked, remaining=remaining)
