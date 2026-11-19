"""Rules every work-item provider applies the same way: which fields an update
may name, the shape of an item, how an update merges into the current item and
the refusals that depend on other items. A provider keeps its storage and
supplies only the lookups (`parent`, `milestone`, `sprint`, children), so a
rule is written once and reads the same for every tracker.
"""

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
