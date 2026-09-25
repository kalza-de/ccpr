"""Tests for the `youtrack` work-item provider
(`ccpr.engine.workitems.youtrack.YouTrackWorkItemProvider`).

Every test drives the provider against a stubbed HTTP layer -- never a
real tracker (see the ticket's own requirement). Most tests inject a
fake `request_json` callable (`_FakeYouTrack`, an in-memory tracker)
for speed and precise control over exactly what the tracker returns;
`test_health_check_uses_real_http_end_to_end` additionally proves the
provider's *default* wiring (through `ccpr.engine.workitems.http`) can
talk to a real socket, using a local `http.server` exactly like
`ccpr.install.self_test`'s own youtrack tests do.
"""

import http.server
import json
import threading

import pytest

from ccpr.credentials import CredentialEntry, upsert_credential
from ccpr.engine.workitems.http import AuthError, NotFoundError, TransportError
from ccpr.engine.workitems.provider import WorkItemNotFoundError, WorkItemValidationError
from ccpr.engine.workitems.youtrack import YouTrackWorkItemProvider
from ccpr.schema.config import YouTrackConfig

TYPE_MAP = {"epic": "Epic", "story": "Story", "bug": "Bug", "task": "Task"}
STATE_MAP = {"open": "Open", "in-progress": "In Progress", "done": "Fixed", "wont-do": "Won't fix"}
PRIORITY_MAP = {"critical": "Critical", "high": "High", "medium": "Normal", "low": "Low"}


def make_config(**overrides):
    fields = {
        "base_url": "https://youtrack.invalid",
        "project": "0-0",
        "type_map": dict(TYPE_MAP),
        "state_map": dict(STATE_MAP),
        "priority_map": dict(PRIORITY_MAP),
        "milestone_mode": "engine",
    }
    fields.update(overrides)
    return YouTrackConfig(**fields)


class _FakeYouTrack:
    """An in-memory stand-in for a YouTrack instance's REST API, driven
    by the exact same `request_json(url, *, token, method, body,
    timeout)` signature `ccpr.engine.workitems.http.request_json` has
    -- a `YouTrackWorkItemProvider` under test can't tell the
    difference, which is the point of the injection seam.

    Deliberately reimplements only as much of the real API as the
    provider actually calls (see this module's own docstring on the
    exact endpoint shapes assumed, and the provider's report note on
    which of them are unverified against a real instance).
    """

    def __init__(self, *, project="0-0", token="test-token"):
        self.project = project
        self.token = token
        self.issues = {}
        self._next_id = 1
        self.bundle_values = {"Fix versions": []}
        self.custom_field_ids = {"Type": "pcf-type", "State": "pcf-state", "Priority": "pcf-priority",
                                  "Fix versions": "pcf-fixversions"}
        self.commands = []

    def seed_issue(self, idReadable, **fields):
        issue = {
            "idReadable": idReadable,
            "summary": "untitled",
            "description": "",
            "customFields": [
                {"name": "Type", "$type": "SingleEnumIssueCustomField", "value": None},
                {"name": "State", "$type": "StateIssueCustomField", "value": None},
                {"name": "Priority", "$type": "SingleEnumIssueCustomField", "value": None},
                {"name": "Fix versions", "$type": "MultiVersionIssueCustomField", "value": []},
            ],
            "links": [],
        }
        issue.update(fields)
        self.issues[idReadable] = issue
        return issue

    def __call__(self, url, *, token, method="GET", body=None, timeout=10):
        assert token == self.token, "wrong bearer token sent to the tracker"
        path = url.split("/api", 1)[1]
        path, _, query = path.partition("?")

        if method == "GET" and path == "/users/me":
            return {"login": "test-user"}

        if method == "GET" and path.startswith("/issues/"):
            item_id = path.removeprefix("/issues/")
            if item_id not in self.issues:
                raise NotFoundError(f"no such issue {item_id}")
            return self.issues[item_id]

        if method == "GET" and path == "/issues":
            return list(self.issues.values())

        if method == "POST" and path == "/issues":
            item_id = f"TEST-{self._next_id}"
            self._next_id += 1
            issue = {
                "idReadable": item_id,
                "summary": body["summary"],
                "description": body.get("description", ""),
                "customFields": body.get("customFields", []),
                "links": [],
            }
            self.issues[item_id] = issue
            return issue

        if method == "POST" and path.startswith("/issues/"):
            item_id = path.removeprefix("/issues/")
            if item_id not in self.issues:
                raise NotFoundError(f"no such issue {item_id}")
            issue = self.issues[item_id]
            if "summary" in body:
                issue["summary"] = body["summary"]
            if "description" in body:
                issue["description"] = body["description"]
            if "customFields" in body:
                by_name = {cf["name"]: cf for cf in issue["customFields"]}
                for cf in body["customFields"]:
                    by_name[cf["name"]] = cf
                issue["customFields"] = list(by_name.values())
            return issue

        if method == "POST" and path == "/commands":
            self.commands.append(body)
            query_text = body["query"]
            target_id = body["issues"][0]["idReadable"]
            issue = self.issues[target_id]
            if query_text.startswith("subtask of "):
                parent = query_text.removeprefix("subtask of ")
                issue["links"] = [
                    link for link in issue["links"] if link["linkType"]["name"] != "Subtask"
                ]
                issue["links"].append(
                    {"direction": "OUTWARD", "linkType": {"name": "Subtask"}, "issues": [{"idReadable": parent}]}
                )
            elif query_text.startswith("remove subtask of "):
                issue["links"] = [
                    link for link in issue["links"] if link["linkType"]["name"] != "Subtask"
                ]
            return {}

        if method == "GET" and path == f"/admin/projects/{self.project}/customFields":
            return [{"id": pcf_id, "field": {"name": name}} for name, pcf_id in self.custom_field_ids.items()]

        if method == "GET" and path.startswith(f"/admin/projects/{self.project}/customFields/") and path.endswith(
            "/bundle/values"
        ):
            pcf_id = path.removeprefix(f"/admin/projects/{self.project}/customFields/").removesuffix(
                "/bundle/values"
            )
            field_name = next(name for name, id_ in self.custom_field_ids.items() if id_ == pcf_id)
            return self.bundle_values.get(field_name, [])

        if method == "POST" and path.startswith(f"/admin/projects/{self.project}/customFields/") and path.endswith(
            "/bundle/values"
        ):
            pcf_id = path.removeprefix(f"/admin/projects/{self.project}/customFields/").removesuffix(
                "/bundle/values"
            )
            field_name = next(name for name, id_ in self.custom_field_ids.items() if id_ == pcf_id)
            self.bundle_values.setdefault(field_name, []).append(body)
            return body

        raise AssertionError(f"unhandled fake request: {method} {path}")


@pytest.fixture
def fake():
    return _FakeYouTrack()


@pytest.fixture
def provider(fake, tmp_path):
    return YouTrackWorkItemProvider(tmp_path, make_config(), token=fake.token, request_json=fake)


# -- construction / mapping validation -----------------------------------


def test_provider_requires_type_map():
    with pytest.raises(WorkItemValidationError, match="type_map"):
        YouTrackWorkItemProvider("/proj", make_config(type_map=None), token="t", request_json=lambda *a, **k: None)


def test_provider_requires_state_map():
    with pytest.raises(WorkItemValidationError, match="state_map"):
        YouTrackWorkItemProvider("/proj", make_config(state_map=None), token="t", request_json=lambda *a, **k: None)


def test_provider_requires_priority_map():
    with pytest.raises(WorkItemValidationError, match="priority_map"):
        YouTrackWorkItemProvider(
            "/proj", make_config(priority_map=None), token="t", request_json=lambda *a, **k: None
        )


def test_provider_rejects_a_type_map_with_duplicate_tracker_values():
    bad_map = {**TYPE_MAP, "task": "Story"}  # story and task both map to "Story"
    with pytest.raises(WorkItemValidationError, match="type_map"):
        YouTrackWorkItemProvider(
            "/proj", make_config(type_map=bad_map), token="t", request_json=lambda *a, **k: None
        )
