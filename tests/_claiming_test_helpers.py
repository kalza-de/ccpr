"""A tracker double for the claiming tests: a real `files` store plus an
in-memory assignee per item and a known acting login. Not collected by
pytest itself -- imported explicitly, hence the leading underscore.
"""

import dataclasses

from ccpr.engine import workitems
from ccpr.engine.workitems.files import FilesWorkItemProvider


class AssigneeProvider(FilesWorkItemProvider):
    """A files provider with an in-memory assignee per item and a known acting login."""

    def __init__(self, project_root, login="me"):
        super().__init__(project_root)
        self.login = login
        self.assignees = {}
        self.assignee_writes = []
        self.rejected_logins = set()

    def acting_login(self):
        return self.login

    def missing_login_hint(self):
        return None if self.login else "no login is set -- add one"

    def set_assignee(self, item_id, login):
        self.assignee_writes.append((item_id, login))
        if login in self.rejected_logins:
            raise workitems.WorkItemError(f"tracker rejected login {login!r}")
        if login is None:
            self.assignees.pop(item_id, None)
        else:
            self.assignees[item_id] = login

    def get_item(self, item_id):
        item = super().get_item(item_id)
        return dataclasses.replace(item, assignee=self.assignees.get(item_id))
