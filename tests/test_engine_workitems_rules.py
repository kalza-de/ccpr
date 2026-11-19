"""The rules every work-item provider shares (`ccpr.engine.workitems.rules`):
what an update may name, what an item must look like, how an update is merged
into the current item, and the refusals that depend on other items. A provider
supplies only its own lookups.
"""

import pytest

from ccpr.engine.workitems import rules
from ccpr.engine.workitems.provider import WorkItemValidationError


def test_update_accepts_every_item_field():
    rules.check_updatable_fields(
        {name: None for name in "title type state priority parent milestone sprint source depends_on body".split()}
    )


def test_update_refuses_unknown_fields_and_names_them_sorted():
    with pytest.raises(WorkItemValidationError, match=r"unknown field\(s\): assignee, id"):
        rules.check_updatable_fields({"id": "x", "title": "T", "assignee": "me"})
