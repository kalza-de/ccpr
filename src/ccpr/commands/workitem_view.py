"""Shared read-only work-item view rules for `ccpr status` and `ccpr
roadmap`: what counts as an "open" item and an "overdue" milestone.

Pure: both functions take loaded data and a caller-supplied `today`, so
tests can pin a date.
"""

from datetime import date

from ..schema.workitem import OPEN_STATES


def is_open(item):
    """Whether `item` is still open (`ccpr.schema.workitem.OPEN_STATES`, the
    single source of truth shared with gate and runs).
    """
    return item.state in OPEN_STATES


def is_overdue(milestone, *, open_item_count, today):
    """Whether `milestone` is overdue: it has a target date strictly before
    `today` and at least one open item. Never stored; recomputed at display time.
    """
    if milestone.target is None or open_item_count == 0:
        return False
    return date.fromisoformat(milestone.target) < today
