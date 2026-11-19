"""Rules every work-item provider applies the same way: which fields an update
may name, the shape of an item, how an update merges into the current item and
the refusals that depend on other items. A provider keeps its storage and
supplies only the lookups (`parent`, `milestone`, `sprint`, children), so a
rule is written once and reads the same for every tracker.
"""

from ...schema.loader import load_dataclass
from ...schema.workitem import WorkItem
from .provider import WorkItemValidationError

UPDATABLE_FIELDS = frozenset(
    {"title", "type", "state", "priority", "parent", "milestone", "sprint", "source", "depends_on", "body"}
)


def check_updatable_fields(fields):
    """Raise `WorkItemValidationError` naming every key of `fields` that an
    `update_item()` may not set.
    """
    unknown = set(fields) - UPDATABLE_FIELDS
    if unknown:
        raise WorkItemValidationError(f"unknown field(s): {', '.join(sorted(unknown))}")


def validate_shape(item_id, *, title, type, state, priority, parent, milestone, sprint, source, depends_on=()):
    """The `WorkItem` for these fields, round-tripped through the generic schema
    loader so an unknown `type`/`state`/`priority` or an epic with a parent is
    caught like a hand-edited file would be (a plain dataclass never validates
    itself). Raises `WorkItemValidationError` naming each field path.
    """
    data = {"id": item_id, "title": title, "type": type, "state": state, "priority": priority}
    if parent is not None:
        data["parent"] = parent
    if milestone is not None:
        data["milestone"] = milestone
    if sprint is not None:
        data["sprint"] = sprint
    if source is not None:
        data["source"] = source
    if depends_on:
        data["depends_on"] = list(depends_on)
    instance, issues = load_dataclass(data, WorkItem)
    if issues:
        raise WorkItemValidationError("; ".join(f"{i.field_path}: {i.reason}" for i in issues))
    return instance
