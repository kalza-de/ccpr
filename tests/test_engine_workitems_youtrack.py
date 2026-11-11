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
from urllib.parse import unquote

import pytest

from ccpr.credentials import CredentialEntry, upsert_credential
from ccpr.engine.workitems.http import AuthError, NotFoundError, TransportError
from ccpr.engine.workitems.provider import WorkItemError, WorkItemNotFoundError, WorkItemValidationError
from ccpr.engine.workitems.youtrack import YouTrackWorkItemProvider, propose_mappings
from ccpr.schema.config import YouTrackConfig

TYPE_MAP = {"epic": "Epic", "story": "Story", "bug": "Bug", "task": "Task"}
STATE_MAP = {"open": "Open", "in-progress": "In Progress", "done": "Fixed", "wont-do": "Won't fix"}
PRIORITY_MAP = {"critical": "Critical", "high": "High", "medium": "Normal", "low": "Low"}


def make_config(**overrides):
    fields = {
        "instance": "tracker-1",
        "project": "0-0",
        "type_map": dict(TYPE_MAP),
        "state_map": dict(STATE_MAP),
        "priority_map": dict(PRIORITY_MAP),
        "milestone_mode": "engine",
    }
    fields.update(overrides)
    return YouTrackConfig(**fields)


def _inward_subtask_link(parent_id):
    """The link shape a real YouTrack instance puts on a CHILD issue's
    own `links` array to name its parent: `direction: "INWARD"` (the
    child occupies the link type's "target" position, described via
    `targetToSource: "subtask of"`) -- verified against a real instance
    during the IC-58 fix pass; see this module's own top-of-file note
    and `docs/youtrack-provider-manual-check.md`.
    """
    return {
        "direction": "INWARD",
        "linkType": {
            "name": "Subtask",
            "sourceToTarget": "parent for",
            "targetToSource": "subtask of",
            "directed": True,
        },
        "issues": [{"idReadable": parent_id}],
    }


def _outward_parent_for_link(child_id):
    """The mirror-image link a real instance puts on the PARENT's own
    `links` array for the same relationship -- `direction: "OUTWARD"`,
    described via `sourceToTarget: "parent for"`. Never a source of
    `parent` for the issue that carries it (it names a *child*, not a
    parent) -- see `test_get_item_ignores_an_outward_parent_for_link`.
    """
    return {
        "direction": "OUTWARD",
        "linkType": {
            "name": "Subtask",
            "sourceToTarget": "parent for",
            "targetToSource": "subtask of",
            "directed": True,
        },
        "issues": [{"idReadable": child_id}],
    }


def _is_inward_subtask(link):
    return link.get("linkType", {}).get("name") == "Subtask" and link.get("direction") == "INWARD"


def _depend_link(direction, *issue_ids):
    """The link shape YouTrack puts on an issue for the built-in `Depend` type:
    one entry per (type, direction) holding every related issue. INWARD
    (`targetToSource`, "depends on") is on the issue that depends on others,
    OUTWARD (`sourceToTarget`, "is required for") on the issue they are needed by.
    """
    return {
        "direction": direction,
        "linkType": {
            "name": "Depend",
            "sourceToTarget": "is required for",
            "targetToSource": "depends on",
            "directed": True,
        },
        "issues": [{"idReadable": issue_id} for issue_id in issue_ids],
    }


def _set_depend_link(issue, direction, issue_id, *, present):
    entries = [
        link for link in issue["links"] if link["linkType"]["name"] == "Depend" and link["direction"] == direction
    ]
    ids = [i["idReadable"] for link in entries for i in link["issues"]]
    ids = [*ids, issue_id] if present and issue_id not in ids else [i for i in ids if present or i != issue_id]
    issue["links"] = [link for link in issue["links"] if link not in entries]
    if ids:
        issue["links"].append(_depend_link(direction, *ids))


def _parse_fields_spec(spec):
    """A YouTrack `fields=` query value (already unquoted), parsed into
    `{name: sub_spec_or_None}` -- `sub_spec_or_None` is the same
    structure again for a parenthesised nested selection (e.g.
    `"customFields(name,value(name))"` -> `{"customFields": {"name":
    None, "value": {"name": None}}}`), or `None` for a plain field.

    IC-58 manual-check finding F1: a real instance's REST responses
    only ever contain the fields named here (plus `$type`/sometimes
    `id`, see `_minimal_entity()`) -- the fake used to ignore `fields=`
    entirely and return every field it happened to store, which is
    more lenient than reality and is exactly how F1 (`create_item()`
    not asking for `idReadable` on its own `POST /issues`) slipped
    through review undetected.
    """
    pos = 0

    def parse_group():
        nonlocal pos
        fields = {}
        while True:
            start = pos
            while pos < len(spec) and spec[pos] not in ",()":
                pos += 1
            name = spec[start:pos]
            sub = None
            if pos < len(spec) and spec[pos] == "(":
                pos += 1  # consume "("
                sub = parse_group()
                pos += 1  # consume ")"
            fields[name] = sub
            if pos < len(spec) and spec[pos] == ",":
                pos += 1
                continue
            return fields

    return parse_group()


def _project_fields(value, spec):
    """`value` (a dict, or a list of dicts) trimmed down to exactly the
    fields named in `spec` (see `_parse_fields_spec()`), recursively
    for a nested selection, plus `$type` if present -- what a real
    instance's response to a `fields=`-bearing request actually
    contains.
    """
    if isinstance(value, list):
        return [_project_fields(item, spec) for item in value]
    if not isinstance(value, dict):
        return value
    result = {}
    if "$type" in value:
        result["$type"] = value["$type"]
    for name, sub in spec.items():
        if name not in value:
            continue
        result[name] = _project_fields(value[name], sub) if sub is not None else value[name]
    return result


def _minimal_entity(value):
    """What a real instance's response contains when a request carries
    no `fields=` query parameter at all: just `id` (never `idReadable`
    -- IC-58 manual-check finding F1) and `$type`.
    """
    if isinstance(value, list):
        return [_minimal_entity(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {}
    if "$type" in value:
        result["$type"] = value["$type"]
    if "id" in value:
        result["id"] = value["id"]
    return result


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

    def __init__(self, *, project="0-0", short_name="TESTPROJ", token="test-token"):
        self.project = project  # the internal id -- what "project: {id: ...}" on a write must hold
        self.short_name = short_name
        self.token = token
        self.issues = {}
        self._next_id = 1
        self._next_internal_id = 1
        self.bundle_values = {"Fix versions": [], "Sprints": []}
        self.custom_field_ids = {
            "Type": "pcf-type",
            "State": "pcf-state",
            "Priority": "pcf-priority",
            "Fix versions": "pcf-fixversions",
            "Sprints": "pcf-sprints",
        }
        # A real instance answers HTTP 400 "Element name should be unique" for
        # a bundle value that already exists (verified live); set True to
        # simulate a tracker that accepts duplicates.
        self.accept_duplicate_bundle_values = False
        self.bundle_value_updates = []  # (field name, value id, request body) per POST to one value
        # The link types the tracker defines; `Depend` is built in on a real
        # instance but an administrator can delete it.
        self.link_types = ["Subtask", "Depend"]
        self.commands = []
        self.seen_urls = []
        self.issue_update_bodies = []
        # Simulates YouTrack's documented "a command can return success
        # without the mutation actually applying" quirk (IC-58 fix
        # pass, MEDIUM): when True, /commands still records the call
        # and returns 200, but never touches the issue's links.
        self.ignore_commands = False
        # Round 3 MEDIUM finding: the admin project-lookup response's
        # own id/shortName fields are tracker-controlled content, not
        # necessarily equal to whatever address (self.project/
        # self.short_name) was actually used to reach this route --
        # None means "report the real ones", overridable in a test to
        # simulate a compromised/malicious tracker's response without
        # also breaking every other route's own address matching.
        self.reported_project_id = None
        self.reported_short_name = None
        # None accepts any assignee login; a set makes an unknown login a
        # HTTP 400, as a tracker does for a user it cannot find.
        self.known_logins = None
        # A tracker matches logins case-insensitively and answers with its own
        # spelling: {"CCPR-BOT": "ccpr-bot"} makes that write read back lower-case.
        self.canonical_logins = {}

    def _next_id_pair(self):
        internal_id = f"3-{self._next_internal_id}"
        self._next_internal_id += 1
        return internal_id

    def seed_issue(self, idReadable, *, project_short_name=None, **fields):
        issue = {
            "id": self._next_id_pair(),
            "$type": "Issue",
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
            # A test-only tag, never part of the real API shape -- used
            # by the /issues GET route below to honour the search
            # query's "project: <shortName>" filter (pentest finding
            # #7: the fake used to ignore this entirely and return
            # every issue regardless of project, which is how the
            # short-name-vs-id mixup slipped through review).
            "_project": project_short_name or self.short_name,
        }
        issue.update(fields)
        self.issues[idReadable] = issue
        # A hand-seeded id can collide with one create_item() would
        # allocate next (both use the "TEST-<n>" pattern) -- bump the
        # counter past it so create_item() in the same test never
        # overwrites a fixture the test just set up.
        if idReadable.startswith("TEST-") and idReadable.removeprefix("TEST-").isdigit():
            self._next_id = max(self._next_id, int(idReadable.removeprefix("TEST-")) + 1)
        return issue

    def _admin_project_paths(self, suffix=""):
        """Every `/admin/projects/{x}{suffix}` path this project might
        legitimately be addressed by -- a real instance's admin
        endpoints accept both the internal id and the short name as
        `{x}` (IC-58 manual-check finding F2), unlike the `/issues`
        search query (short name only) and a `POST /issues` write
        (internal id only, checked explicitly below).
        """
        return [f"/admin/projects/{self.project}{suffix}", f"/admin/projects/{self.short_name}{suffix}"]

    def _respond(self, raw, fields_param):
        """Project `raw` (a dict or list of dicts, whatever this fake
        actually stores) down to what a real instance would return for
        this exact request -- only the fields named in `fields_param`
        (plus `$type`), or just `id`/`$type` if no `fields=` was given
        at all (IC-58 manual-check finding F1).
        """
        if fields_param is None:
            return _minimal_entity(raw)
        return _project_fields(raw, _parse_fields_spec(unquote(fields_param)))

    def __call__(self, url, *, token, method="GET", body=None, timeout=10):
        assert token == self.token, "wrong bearer token sent to the tracker"
        self.seen_urls.append(url)
        path = url.split("/api", 1)[1]
        path, _, query = path.partition("?")
        params = dict(pair.split("=", 1) for pair in query.split("&") if "=" in pair)
        fields_param = params.get("fields")

        if method == "GET" and path == "/users/me":
            return self._respond({"login": "test-user"}, fields_param)

        if method == "GET" and path.startswith("/issues/"):
            item_id = path.removeprefix("/issues/")
            if item_id not in self.issues:
                raise NotFoundError(f"no such issue {item_id}")
            return self._respond(self.issues[item_id], fields_param)

        if method == "GET" and path == "/issues":
            query_text = unquote(params.get("query", ""))
            project_filter = query_text.removeprefix("project: ") if query_text.startswith("project: ") else None
            matching = [
                issue
                for issue in self.issues.values()
                if project_filter is None or issue.get("_project") == project_filter
            ]
            skip = int(params.get("$skip", 0))
            top = int(params.get("$top", len(matching)))
            return self._respond(matching[skip : skip + top], fields_param)

        if method == "GET" and path in self._admin_project_paths():
            return self._respond(
                {
                    "id": self.reported_project_id or self.project,
                    "shortName": self.reported_short_name or self.short_name,
                },
                fields_param,
            )

        if method == "POST" and path == "/issues":
            # Pentest finding F2: a real instance's `POST /issues`
            # rejects anything but the project's internal id in
            # `project.id` -- the short name (what
            # `work_items.youtrack.project` normally holds) makes it
            # respond HTTP 400 "Invalid structure of entity id: <x>".
            given_project_id = (body.get("project") or {}).get("id")
            if given_project_id != self.project:
                raise TransportError(f"POST {url}: HTTP 400 -- Invalid structure of entity id: {given_project_id}")
            item_id = f"TEST-{self._next_id}"
            self._next_id += 1
            issue = {
                "id": self._next_id_pair(),
                "$type": "Issue",
                "idReadable": item_id,
                "summary": body["summary"],
                "description": body.get("description", ""),
                "customFields": body.get("customFields", []),
                "links": [],
                "_project": self.short_name,
            }
            self.issues[item_id] = issue
            return self._respond(issue, fields_param)

        if method == "POST" and path.startswith("/issues/"):
            item_id = path.removeprefix("/issues/")
            if item_id not in self.issues:
                raise NotFoundError(f"no such issue {item_id}")
            self.issue_update_bodies.append((item_id, body))
            for cf in body.get("customFields", []):
                login = (cf.get("value") or {}).get("login") if cf["name"] == "Assignee" else None
                if login is not None and self.known_logins is not None and login not in self.known_logins:
                    raise TransportError(f"POST {url}: HTTP 400 -- Unknown user: {login}")
            for cf in body.get("customFields", []):
                value = cf.get("value") or {}
                if cf["name"] == "Assignee" and value.get("login") in self.canonical_logins:
                    cf["value"] = {"login": self.canonical_logins[value["login"]]}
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
            return self._respond(issue, fields_param)

        if method == "POST" and path == "/commands":
            self.commands.append(body)
            if self.ignore_commands:
                return {}
            query_text = body["query"]
            target_id = body["issues"][0]["idReadable"]
            issue = self.issues[target_id]
            # A "subtask of"/"remove subtask of" command changes the
            # target issue's own INWARD Subtask link (the one pointing
            # at its parent) -- never an OUTWARD "parent for" link,
            # which describes this same issue's own children, not its
            # parent (see the real-instance shape this mirrors, IC-58
            # fix pass).
            if query_text.startswith("subtask of "):
                parent = query_text.removeprefix("subtask of ")
                issue["links"] = [link for link in issue["links"] if not _is_inward_subtask(link)]
                issue["links"].append(_inward_subtask_link(parent))
            elif query_text.startswith("remove subtask of "):
                issue["links"] = [link for link in issue["links"] if not _is_inward_subtask(link)]
            elif query_text.startswith(("depends on ", "remove depends on ")):
                # A real instance rejects a link command naming an unknown
                # link type or issue with HTTP 400, and puts the mirror link
                # on the other issue.
                if "Depend" not in self.link_types:
                    raise TransportError(f"POST {url}: HTTP 400 -- Unknown command: {query_text}")
                other_id = query_text.rsplit(" ", 1)[1]
                if other_id not in self.issues:
                    raise TransportError(f"POST {url}: HTTP 400 -- Issue not found: {other_id}")
                present = not query_text.startswith("remove ")
                _set_depend_link(issue, "INWARD", other_id, present=present)
                _set_depend_link(self.issues[other_id], "OUTWARD", target_id, present=present)
            return {}

        if method == "GET" and path == "/issueLinkTypes":
            return self._respond(
                [{"id": f"lt-{i}", "name": name} for i, name in enumerate(self.link_types)], fields_param
            )

        if method == "GET" and path in self._admin_project_paths("/customFields"):
            entries = [{"id": pcf_id, "field": {"name": name}} for name, pcf_id in self.custom_field_ids.items()]
            return self._respond(entries, fields_param)

        if (
            method == "GET"
            and path.endswith("/bundle/values")
            and any(path.startswith(p + "/customFields/") for p in self._admin_project_paths())
        ):
            pcf_id = path.rsplit("/customFields/", 1)[1].removesuffix("/bundle/values")
            field_name = next(name for name, id_ in self.custom_field_ids.items() if id_ == pcf_id)
            return self._respond(self.bundle_values.get(field_name, []), fields_param)

        if (
            method == "POST"
            and path.endswith("/bundle/values")
            and any(path.startswith(p + "/customFields/") for p in self._admin_project_paths())
        ):
            pcf_id = path.rsplit("/customFields/", 1)[1].removesuffix("/bundle/values")
            field_name = next(name for name, id_ in self.custom_field_ids.items() if id_ == pcf_id)
            existing = self.bundle_values.setdefault(field_name, [])
            if not self.accept_duplicate_bundle_values and any(v["name"] == body["name"] for v in existing):
                raise TransportError(f"POST {url}: HTTP 400 -- Element name should be unique")
            existing.append(body)
            return self._respond(body, fields_param)

        if (
            method == "POST"
            and "/bundle/values/" in path
            and any(path.startswith(p + "/customFields/") for p in self._admin_project_paths())
        ):
            pcf_id, value_id = path.rsplit("/customFields/", 1)[1].split("/bundle/values/")
            field_name = next(name for name, id_ in self.custom_field_ids.items() if id_ == pcf_id)
            value = next(v for v in self.bundle_values[field_name] if v["id"] == value_id)
            value.update(body)
            self.bundle_value_updates.append((field_name, value_id, body))
            return self._respond(value, fields_param)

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
        YouTrackWorkItemProvider("/proj", make_config(priority_map=None), token="t", request_json=lambda *a, **k: None)


@pytest.mark.parametrize(
    ("map_name", "bad_map"),
    [
        ("type_map", {**TYPE_MAP, "task": "Story"}),  # story and task both map to "Story"
        ("state_map", {**STATE_MAP, "in-progress": "Open"}),  # open and in-progress both map to "Open"
        ("priority_map", {**PRIORITY_MAP, "low": "Normal"}),  # medium and low both map to "Normal"
    ],
)
def test_provider_rejects_a_map_with_duplicate_tracker_values(map_name, bad_map):
    with pytest.raises(WorkItemValidationError, match=map_name):
        YouTrackWorkItemProvider(
            "/proj", make_config(**{map_name: bad_map}), token="t", request_json=lambda *a, **k: None
        )


def test_provider_rejects_resolved_mapped_to_the_tracker_value_of_done():
    bad_map = {**STATE_MAP, "resolved": "Fixed"}  # done is "Fixed"
    with pytest.raises(WorkItemValidationError, match="state_map"):
        YouTrackWorkItemProvider("/proj", make_config(state_map=bad_map), token="t", request_json=lambda *a, **k: None)


# -- depends_on -------------------------------------------------------------


def _depends_on_of(provider, item_id):
    return provider.get_item(item_id).fields.depends_on


def test_get_item_reads_depends_on_from_the_inward_depend_link(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields())
    fake.seed_issue("TEST-2", **_basic_fields())
    fake.seed_issue("TEST-3", **_basic_fields(links=[_depend_link("INWARD", "TEST-1", "TEST-2")]))

    assert _depends_on_of(provider, "TEST-3") == ["TEST-1", "TEST-2"]


def test_get_item_ignores_the_outward_depend_link_that_names_who_needs_it(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields(links=[_depend_link("OUTWARD", "TEST-2")]))

    assert _depends_on_of(provider, "TEST-1") == []


def test_create_item_links_its_dependencies(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields())

    item = provider.create_item(title="X", type="story", priority="medium", depends_on=["TEST-1"])

    assert item.fields.depends_on == ["TEST-1"]
    assert fake.commands[-1] == {"query": "depends on TEST-1", "issues": [{"idReadable": item.fields.id}]}


def test_create_item_without_dependencies_never_asks_for_link_types(provider, fake):
    provider.create_item(title="X", type="story", priority="medium")

    assert not any("issueLinkTypes" in url for url in fake.seen_urls)


def test_update_item_sends_only_the_changed_dependencies(provider, fake):
    for n in (1, 2, 3):
        fake.seed_issue(f"TEST-{n}", **_basic_fields())
    fake.seed_issue("TEST-4", **_basic_fields())
    provider.update_item("TEST-4", depends_on=["TEST-1", "TEST-2"])
    fake.commands.clear()

    updated = provider.update_item("TEST-4", depends_on=["TEST-2", "TEST-3"])

    assert [c["query"] for c in fake.commands] == ["depends on TEST-3", "remove depends on TEST-1"]
    assert sorted(updated.fields.depends_on) == ["TEST-2", "TEST-3"]


def test_update_item_clears_all_dependencies_with_none(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields())
    fake.seed_issue("TEST-2", **_basic_fields(links=[_depend_link("INWARD", "TEST-1")]))

    updated = provider.update_item("TEST-2", depends_on=None)

    assert updated.fields.depends_on == []
    assert fake.commands[-1]["query"] == "remove depends on TEST-1"


def test_update_item_with_unchanged_dependencies_sends_no_command(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields())
    fake.seed_issue("TEST-2", **_basic_fields(links=[_depend_link("INWARD", "TEST-1")]))

    provider.update_item("TEST-2", title="Renamed", depends_on=["TEST-1"])

    assert fake.commands == []


def test_update_item_refuses_an_unknown_dependency_before_any_write(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields())

    with pytest.raises(WorkItemValidationError, match="TEST-99"):
        provider.update_item("TEST-1", depends_on=["TEST-99"])

    assert fake.commands == [] and fake.issue_update_bodies == []


def test_update_item_refuses_a_self_dependency_and_a_cycle(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields())
    fake.seed_issue("TEST-2", **_basic_fields(links=[_depend_link("INWARD", "TEST-1")]))

    with pytest.raises(WorkItemValidationError, match="itself"):
        provider.update_item("TEST-1", depends_on=["TEST-1"])
    with pytest.raises(WorkItemValidationError, match="cycle"):
        provider.update_item("TEST-1", depends_on=["TEST-2"])

    assert fake.commands == []


def test_update_item_refuses_a_poisoned_dependency_id_before_any_command(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields())

    with pytest.raises(WorkItemValidationError):
        provider.update_item("TEST-1", depends_on=["TEST-2; delete"])

    assert fake.commands == []


def test_a_missing_depend_link_type_fails_loudly_with_a_hint_before_anything_is_written(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields())
    fake.seed_issue("TEST-2", **_basic_fields())
    fake.link_types = ["Subtask"]

    with pytest.raises(WorkItemError, match="Depend") as excinfo:
        provider.update_item("TEST-2", depends_on=["TEST-1"])
    with pytest.raises(WorkItemError, match="Depend"):
        provider.create_item(title="X", type="story", priority="low", depends_on=["TEST-1"])

    assert "depends on" in str(excinfo.value) and "is required for" in str(excinfo.value)
    assert fake.commands == []
    assert len(fake.issues) == 2  # nothing was created either


def test_update_item_raises_when_the_dependency_command_does_not_actually_apply(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields())
    fake.seed_issue("TEST-2", **_basic_fields())
    fake.ignore_commands = True

    with pytest.raises(WorkItemError, match="TEST-1"):
        provider.update_item("TEST-2", depends_on=["TEST-1"])


def test_create_item_names_the_id_and_the_repair_when_linking_a_dependency_fails(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields())
    fake.ignore_commands = True

    with pytest.raises(WorkItemError, match="do not create it again") as excinfo:
        provider.create_item(title="X", type="story", priority="low", depends_on=["TEST-1"])

    assert "--depends-on TEST-1" in str(excinfo.value)


# -- list-valued map entries (manual-check finding F3) --------------------


def test_provider_rejects_a_list_entry_that_duplicates_another_keys_tracker_value():
    bad_map = {**PRIORITY_MAP, "critical": ["Critical", "High"]}  # "High" also maps from "high" below
    with pytest.raises(WorkItemValidationError, match="priority_map"):
        YouTrackWorkItemProvider(
            "/proj", make_config(priority_map=bad_map), token="t", request_json=lambda *a, **k: None
        )


def test_provider_rejects_an_empty_list_entry():
    bad_map = {**PRIORITY_MAP, "critical": []}
    with pytest.raises(WorkItemValidationError, match="critical"):
        YouTrackWorkItemProvider(
            "/proj", make_config(priority_map=bad_map), token="t", request_json=lambda *a, **k: None
        )


def test_provider_rejects_an_empty_string_inside_a_list_entry():
    bad_map = {**PRIORITY_MAP, "critical": ["Critical", ""]}
    with pytest.raises(WorkItemValidationError, match="critical"):
        YouTrackWorkItemProvider(
            "/proj", make_config(priority_map=bad_map), token="t", request_json=lambda *a, **k: None
        )


def test_provider_rejects_a_non_string_entry():
    # NIT (round 3): only reachable via direct YouTrackConfig
    # construction (the schema loader itself already rejects a
    # non-string dict[str, str | list[str]] entry, see
    # test_schema_config.py) -- but this module re-checks
    # independently of the schema by design (same stance as
    # _validate_id_shape()'s own docstring). An int used to slip
    # through silently (truthy, hashable) instead of being rejected.
    bad_map = {**PRIORITY_MAP, "critical": 5}
    with pytest.raises(WorkItemValidationError, match="critical"):
        YouTrackWorkItemProvider(
            "/proj", make_config(priority_map=bad_map), token="t", request_json=lambda *a, **k: None
        )


def test_provider_rejects_a_nested_list_entry():
    # A nested list used to raise a bare TypeError ("unhashable type:
    # 'list'") from the `in seen` membership check instead of a clean
    # WorkItemValidationError.
    bad_map = {**PRIORITY_MAP, "critical": ["Critical", ["nested"]]}
    with pytest.raises(WorkItemValidationError, match="critical"):
        YouTrackWorkItemProvider(
            "/proj", make_config(priority_map=bad_map), token="t", request_json=lambda *a, **k: None
        )


def test_get_item_reads_either_listed_tracker_value_back_to_the_same_ccpr_value(fake, tmp_path):
    # YouTrack's default Priority bundle has 5 values (Show-stopper,
    # Critical, Major, Normal, Minor) vs ccpr's 4 -- both "Critical" and
    # "Show-stopper" must read back as ccpr's "critical", not just
    # whichever one happens to be listed first.
    config = make_config(priority_map={**PRIORITY_MAP, "critical": ["Critical", "Show-stopper"]})
    provider_ = YouTrackWorkItemProvider(tmp_path, config, token=fake.token, request_json=fake)
    fake.seed_issue("TEST-1", **_basic_fields(priority_name="Critical"))
    fake.seed_issue("TEST-2", **_basic_fields(priority_name="Show-stopper"))

    assert provider_.get_item("TEST-1").fields.priority == "critical"
    assert provider_.get_item("TEST-2").fields.priority == "critical"


def test_create_item_writes_the_first_listed_tracker_value(fake, tmp_path):
    config = make_config(priority_map={**PRIORITY_MAP, "critical": ["Critical", "Show-stopper"]})
    provider_ = YouTrackWorkItemProvider(tmp_path, config, token=fake.token, request_json=fake)

    item = provider_.create_item(title="X", type="task", priority="critical")

    raw = fake.issues[item.fields.id]
    by_name = {cf["name"]: cf for cf in raw["customFields"]}
    assert by_name["Priority"]["value"]["name"] == "Critical"


def test_provider_rejects_a_malformed_project_shape_at_construction():
    # Defense-in-depth alongside YouTrackConfig's own schema-level
    # check (test_schema_config.py) -- this provider must refuse a bad
    # project shape even when constructed from a hand-built config that
    # never went through the generic schema loader (pentest HIGH-001).
    with pytest.raises(WorkItemValidationError, match="project"):
        YouTrackWorkItemProvider(
            "/proj", make_config(project="PROJ/../../../admin/users"), token="t", request_json=lambda *a, **k: None
        )


# -- get_item -------------------------------------------------------------


def test_get_item_maps_tracker_values_back_to_ccpr_values(provider, fake):
    fake.seed_issue(
        "TEST-1",
        summary="Add login form",
        description="Steps to reproduce.",
        customFields=[
            {"name": "Type", "$type": "SingleEnumIssueCustomField", "value": {"name": "Story"}},
            {"name": "State", "$type": "StateIssueCustomField", "value": {"name": "Open"}},
            {"name": "Priority", "$type": "SingleEnumIssueCustomField", "value": {"name": "Normal"}},
            {"name": "Fix versions", "$type": "MultiVersionIssueCustomField", "value": []},
        ],
    )

    item = provider.get_item("TEST-1")

    assert item.fields.id == "TEST-1"
    assert item.fields.title == "Add login form"
    assert item.fields.type == "story"
    assert item.fields.state == "open"
    assert item.fields.priority == "medium"
    assert item.fields.milestone is None
    assert item.fields.parent is None
    assert item.body == "Steps to reproduce."


def test_get_item_raises_not_found_for_a_missing_issue(provider):
    with pytest.raises(WorkItemNotFoundError):
        provider.get_item("TEST-404")


def test_get_item_raises_a_clean_error_for_an_empty_response(tmp_path, fake):
    # Pentest LOW finding #9: a raw None/empty response (a malformed or
    # unexpected 2xx-with-no-body reply) used to blow up with a bare
    # TypeError inside _parse_issue() ("raw['idReadable']" on None) --
    # must be a clean WorkItemError instead, like every other transport
    # oddity this module handles.
    def empty_response(*args, **kwargs):
        return None

    provider_ = YouTrackWorkItemProvider(tmp_path, make_config(), token=fake.token, request_json=empty_response)

    with pytest.raises(WorkItemError):
        provider_.get_item("TEST-1")


@pytest.mark.parametrize(
    "bad_id",
    [
        "TEST-1?fields=x",
        "TEST-1&muteUpdateNotifications=true",
        "../admin",
        "a b",
        "TEST-1\n",
    ],
)
def test_get_item_rejects_a_malformed_item_id_before_any_request(provider, fake, bad_id):
    # Pentest HIGH-002: item_id is interpolated into /issues/{id} --
    # reject an id shape that could smuggle extra query parameters or
    # path segments before it's ever sent, rather than letting the
    # tracker (mis)interpret it. The trailing "\n" case is pentest
    # LOW-003: Python's `$` matches just before a single trailing
    # newline, so a naive `^...$` shape check lets "TEST-1\n" through.
    with pytest.raises(WorkItemValidationError, match="item_id"):
        provider.get_item(bad_id)

    assert fake.seen_urls == []


def test_get_item_raises_validation_error_for_an_unmapped_tracker_type_value(provider, fake):
    fake.seed_issue(
        "TEST-1",
        customFields=[
            {"name": "Type", "$type": "SingleEnumIssueCustomField", "value": {"name": "Sub-Bug"}},
            {"name": "State", "$type": "StateIssueCustomField", "value": {"name": "Open"}},
            {"name": "Priority", "$type": "SingleEnumIssueCustomField", "value": {"name": "Normal"}},
            {"name": "Fix versions", "$type": "MultiVersionIssueCustomField", "value": []},
        ],
    )

    with pytest.raises(WorkItemValidationError, match="Sub-Bug"):
        provider.get_item("TEST-1")


def test_get_item_raises_validation_error_for_more_than_one_fix_version(provider, fake):
    fake.seed_issue(
        "TEST-1",
        customFields=[
            {"name": "Type", "$type": "SingleEnumIssueCustomField", "value": {"name": "Story"}},
            {"name": "State", "$type": "StateIssueCustomField", "value": {"name": "Open"}},
            {"name": "Priority", "$type": "SingleEnumIssueCustomField", "value": {"name": "Normal"}},
            {
                "name": "Fix versions",
                "$type": "MultiVersionIssueCustomField",
                "value": [{"name": "Sprint 1"}, {"name": "Sprint 2"}],
            },
        ],
    )

    with pytest.raises(WorkItemValidationError, match="milestone"):
        provider.get_item("TEST-1")


def test_get_item_reads_the_milestone_from_a_single_fix_version(provider, fake):
    fake.seed_issue(
        "TEST-1",
        customFields=[
            {"name": "Type", "$type": "SingleEnumIssueCustomField", "value": {"name": "Story"}},
            {"name": "State", "$type": "StateIssueCustomField", "value": {"name": "Open"}},
            {"name": "Priority", "$type": "SingleEnumIssueCustomField", "value": {"name": "Normal"}},
            {"name": "Fix versions", "$type": "MultiVersionIssueCustomField", "value": [{"name": "Sprint 1"}]},
        ],
    )

    item = provider.get_item("TEST-1")

    assert item.fields.milestone == "Sprint 1"


def test_get_item_reads_the_parent_from_an_inward_subtask_link(provider, fake):
    fake.seed_issue(
        "TEST-2",
        customFields=[
            {"name": "Type", "$type": "SingleEnumIssueCustomField", "value": {"name": "Story"}},
            {"name": "State", "$type": "StateIssueCustomField", "value": {"name": "Open"}},
            {"name": "Priority", "$type": "SingleEnumIssueCustomField", "value": {"name": "Normal"}},
            {"name": "Fix versions", "$type": "MultiVersionIssueCustomField", "value": []},
        ],
        links=[_inward_subtask_link("TEST-1")],
    )

    item = provider.get_item("TEST-2")

    assert item.fields.parent == "TEST-1"


def test_get_item_ignores_an_outward_parent_for_link_alongside_the_inward_one(provider, fake):
    # A real instance's issue JSON can carry both directions of the
    # same "Subtask" link type at once: an INWARD link naming this
    # issue's own parent, and an OUTWARD "parent for" link naming one
    # of ITS OWN children -- only the INWARD one may ever become
    # `parent` (IC-58 fix pass, HIGH finding: the direction convention
    # was inverted before this).
    fake.seed_issue(
        "TEST-2",
        customFields=[
            {"name": "Type", "$type": "SingleEnumIssueCustomField", "value": {"name": "Story"}},
            {"name": "State", "$type": "StateIssueCustomField", "value": {"name": "Open"}},
            {"name": "Priority", "$type": "SingleEnumIssueCustomField", "value": {"name": "Normal"}},
            {"name": "Fix versions", "$type": "MultiVersionIssueCustomField", "value": []},
        ],
        links=[_inward_subtask_link("TEST-1"), _outward_parent_for_link("TEST-3")],
    )

    item = provider.get_item("TEST-2")

    assert item.fields.parent == "TEST-1"


def test_get_item_parses_the_source_footer_and_strips_it_from_the_body(provider, fake):
    fake.seed_issue(
        "TEST-1",
        description="The real description.\n\n---\nccpr-source: wi-abc123",
        customFields=[
            {"name": "Type", "$type": "SingleEnumIssueCustomField", "value": {"name": "Story"}},
            {"name": "State", "$type": "StateIssueCustomField", "value": {"name": "Open"}},
            {"name": "Priority", "$type": "SingleEnumIssueCustomField", "value": {"name": "Normal"}},
            {"name": "Fix versions", "$type": "MultiVersionIssueCustomField", "value": []},
        ],
    )

    item = provider.get_item("TEST-1")

    assert item.fields.source == "wi-abc123"
    assert item.body == "The real description."


def test_get_item_source_is_none_without_a_footer(provider, fake):
    fake.seed_issue(
        "TEST-1",
        description="Just a plain description.",
        customFields=[
            {"name": "Type", "$type": "SingleEnumIssueCustomField", "value": {"name": "Story"}},
            {"name": "State", "$type": "StateIssueCustomField", "value": {"name": "Open"}},
            {"name": "Priority", "$type": "SingleEnumIssueCustomField", "value": {"name": "Normal"}},
            {"name": "Fix versions", "$type": "MultiVersionIssueCustomField", "value": []},
        ],
    )

    item = provider.get_item("TEST-1")

    assert item.fields.source is None
    assert item.body == "Just a plain description."


def test_get_item_misinterprets_a_body_that_itself_ends_with_the_footer_marker(provider, fake):
    """Known limitation (pentest LOW finding #10), demonstrated rather
    than fixed: a body whose own last paragraph happens to look exactly
    like the footer this provider writes on create/update is
    indistinguishable from a real one, since _split_source_footer()
    finds the LAST occurrence of the separator with no way to tell
    "this is ccpr's own footer" from "the tracker-stored text just
    happens to end this way" -- see that method's own docstring.
    """
    fake.seed_issue(
        "TEST-1",
        description="Real body.\n\n---\nccpr-source: not-actually-a-source",
        customFields=[
            {"name": "Type", "$type": "SingleEnumIssueCustomField", "value": {"name": "Story"}},
            {"name": "State", "$type": "StateIssueCustomField", "value": {"name": "Open"}},
            {"name": "Priority", "$type": "SingleEnumIssueCustomField", "value": {"name": "Normal"}},
            {"name": "Fix versions", "$type": "MultiVersionIssueCustomField", "value": []},
        ],
    )

    item = provider.get_item("TEST-1")

    # The tracker-stored text is misread as ccpr's own footer, even
    # though this provider never wrote it -- documented limitation, not
    # a bug this test is asserting should be fixed.
    assert item.fields.source == "not-actually-a-source"
    assert item.body == "Real body."


# -- list_items -------------------------------------------------------


def _basic_fields(type_name="Story", state_name="Open", priority_name="Normal", versions=None, links=None):
    return {
        "customFields": [
            {"name": "Type", "$type": "SingleEnumIssueCustomField", "value": {"name": type_name}},
            {"name": "State", "$type": "StateIssueCustomField", "value": {"name": state_name}},
            {"name": "Priority", "$type": "SingleEnumIssueCustomField", "value": {"name": priority_name}},
            {
                "name": "Fix versions",
                "$type": "MultiVersionIssueCustomField",
                "value": [{"name": v} for v in (versions or [])],
            },
        ],
        "links": links or [],
    }


def test_list_items_returns_every_item_with_no_filter(provider, fake):
    fake.seed_issue("TEST-1", summary="A", **_basic_fields())
    fake.seed_issue("TEST-2", summary="B", **_basic_fields())

    items = provider.list_items()

    assert {i.fields.id for i in items} == {"TEST-1", "TEST-2"}


def test_list_items_filters_by_state(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields(state_name="Open"))
    fake.seed_issue("TEST-2", **_basic_fields(state_name="Fixed"))

    items = provider.list_items(state="done")

    assert [i.fields.id for i in items] == ["TEST-2"]


def test_list_items_filters_by_milestone(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields(versions=["Sprint 1"]))
    fake.seed_issue("TEST-2", **_basic_fields(versions=["Sprint 2"]))

    items = provider.list_items(milestone="Sprint 1")

    assert [i.fields.id for i in items] == ["TEST-1"]


def test_list_items_filters_by_epic(provider, fake):
    fake.seed_issue("TEST-2", **_basic_fields(links=[_inward_subtask_link("TEST-1")]))
    fake.seed_issue("TEST-3", **_basic_fields())

    items = provider.list_items(epic="TEST-1")

    assert [i.fields.id for i in items] == ["TEST-2"]


# test_list_items_url_encodes_the_search_query used to live here,
# exercising a project id containing a space -- superseded by the
# IC-58 review fix pass's project shape validation (a project id can
# no longer contain a space at all). A short name used to be exempt
# from that same shape check (pentest finding #7's own fix pass treated
# it as unrestricted server-returned content, only ever percent-encoded
# as a whole via quote()) -- round 3's MEDIUM finding closed that gap:
# quote() protects the URL transport layer, not the tracker's own
# search-query parser once it decodes the value back, so an
# unrestricted short name could smuggle YouTrack search-query syntax
# (e.g. "TESTPROJ or project: OTHERPROJ") and widen a search past the
# configured project -- exactly the isolation "Project scoping" (the
# manual-check doc's step 9) exists to guarantee. See
# test_resolve_project_ids_rejects_a_malformed_short_name below for the
# current (rejecting) behaviour.


def test_list_items_paginates_past_the_page_size(provider, fake, monkeypatch):
    monkeypatch.setattr("ccpr.engine.workitems.youtrack._LIST_PAGE_SIZE", 1)
    fake.seed_issue("TEST-1", **_basic_fields())
    fake.seed_issue("TEST-2", **_basic_fields())

    items = provider.list_items()

    assert {i.fields.id for i in items} == {"TEST-1", "TEST-2"}


def test_list_items_scopes_the_search_query_to_the_configured_project(provider, fake):
    # Pentest finding #7: the search query needs the project's short
    # name (resolved via GET /admin/projects/{id}?fields=id,shortName),
    # not its id -- and the fake must actually honour that filter
    # (before this fix pass it ignored the query entirely and returned
    # every issue regardless of project, which is how the short-name-
    # vs-id mixup slipped through review in the first place).
    fake.seed_issue("TEST-1", project_short_name=fake.short_name, **_basic_fields())
    fake.seed_issue("OTHER-1", project_short_name="OTHERPROJ", **_basic_fields())

    items = provider.list_items()

    assert {i.fields.id for i in items} == {"TEST-1"}


def _listing_requests(fake):
    return [u for u in fake.seen_urls if u.split("?", 1)[0].endswith("/issues") and "query=" in u]


def test_list_items_resolves_and_caches_the_project_ids(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields())

    provider.list_items()
    provider.list_items()

    # Manual-check finding F2: both id and shortName are resolved
    # together in one request (see _resolve_project_ids()'s own
    # docstring) -- still only once per provider instance, then cached.
    project_lookup_requests = [u for u in fake.seen_urls if u.endswith("fields=id,shortName")]
    assert len(project_lookup_requests) == 1  # resolved once, then cached

    # IC-71: this test used to also demonstrate two list_items() calls
    # hitting the tracker's issue search twice -- the full listing
    # itself is now cached per provider instance too (see
    # _fetch_all_issues()'s own docstring), so that's deliberately no
    # longer true; see the dedicated caching tests below for why.
    assert len(_listing_requests(fake)) == 1


# -- per-instance caching of the full listing (IC-71) ----------------------


def test_list_items_fetches_the_full_listing_at_most_once_per_provider_instance(provider, fake):
    """Mirrors one gate evaluation (`ccpr.engine.gate._check_epic_done`/
    `_check_milestone_done`/`_check_epic_planned` each call
    `provider.list_items()` with a different filter against the same
    provider instance): several `list_items()` calls with different
    filters must trigger the underlying full-listing fetch (`GET
    /issues?query=...`) at most once, not once per call -- a provider
    instance never outlives one CLI command (`workitems.get_provider()`
    builds a fresh one per invocation), so caching the raw listing for
    the instance's whole lifetime is safe.
    """
    fake.seed_issue("EPIC-1", **_basic_fields(type_name="Epic"))
    fake.seed_issue("TEST-1", **_basic_fields(links=[_inward_subtask_link("EPIC-1")], versions=["Sprint 1"]))
    fake.seed_issue("TEST-2", **_basic_fields(state_name="Fixed"))

    provider.list_items(epic="EPIC-1")
    provider.list_items(milestone="Sprint 1")
    provider.list_items(state="done")
    provider.list_items()

    assert len(_listing_requests(fake)) == 1


def test_list_items_sees_a_change_made_through_this_same_provider_instance(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields(state_name="Open"))

    before = provider.list_items()
    assert [i.fields.state for i in before] == ["open"]

    provider.set_state("TEST-1", "done")

    after = provider.list_items()
    assert [i.fields.state for i in after] == ["done"]
    # The write forced a second full listing -- the cache is dropped
    # before every non-GET request is sent (see _request()'s own
    # docstring), not served stale after a write in the same command.
    assert len(_listing_requests(fake)) == 2


def test_list_items_refetches_after_a_write_request_that_raises(provider, fake):
    """A write that never actually reaches the tracker (rejected before
    the response comes back) must still drop the cache -- IC-71's own
    requirement is "before every write request is sent (not after
    success)", precisely so a partially failed write never leaves a
    stale listing cached behind it.
    """
    fake.seed_issue("TEST-1", **_basic_fields(state_name="Open"))
    real_request_json = provider._request_json

    def _failing_request_json(url, *, method="GET", **kwargs):
        if method != "GET":
            raise TransportError("simulated: the tracker rejected this write")
        return real_request_json(url, method=method, **kwargs)

    provider.list_items()  # warms the cache

    provider._request_json = _failing_request_json
    with pytest.raises(WorkItemError):
        provider.set_state("TEST-1", "done")
    provider._request_json = real_request_json

    # Seeded directly in the fake -- not through this provider, so a
    # still-cached listing would never see it.
    fake.seed_issue("TEST-2", **_basic_fields(state_name="Open"))
    items = provider.list_items()

    assert {i.fields.id for i in items} == {"TEST-1", "TEST-2"}
    assert len(_listing_requests(fake)) == 2


# -- _resolve_project_ids() trusts the tracker's response (round 3 MEDIUM) -


def test_resolve_project_ids_rejects_a_malformed_short_name(provider, fake):
    # _resolve_project_ids() interpolates both id and shortName into a
    # search query (project: <shortName>) and a POST payload (project:
    # {id: <id>}) right after resolving them -- the module's own
    # invariant (_ID_SHAPE_RE, see this file's docstring) is that every
    # interpolated id is checked against that shape first, but this
    # method skipped it and trusted the tracker's response directly.
    fake.reported_short_name = "CT or project: KAL"

    with pytest.raises(WorkItemValidationError, match="shortName"):
        provider.list_items()

    # Never cached: a malformed value must fail every call the same
    # way, not succeed on a second attempt because __init__ already
    # squirreled it away.
    assert provider._project_ids_cache is None


def test_resolve_project_ids_rejects_a_trailing_newline_internal_id(provider, fake):
    fake.reported_project_id = "0-0\n"

    with pytest.raises(WorkItemValidationError, match="id"):
        provider.create_item(title="X", type="task", priority="low")


def test_list_items_rejects_a_short_name_with_a_space_rather_than_encode_it(provider, fake):
    # Superseded property from the removed
    # test_list_items_url_encodes_the_search_query (see the note above)
    # -- a short name containing a space used to be percent-encoded and
    # sent through; round 3's MEDIUM finding means it's now rejected by
    # the same id-shape check as every other id/name this module
    # interpolates, before any request carrying it is ever sent.
    fake.reported_short_name = "My Project"
    fake.seed_issue("TEST-1", **_basic_fields())

    with pytest.raises(WorkItemValidationError, match="shortName"):
        provider.list_items()


# -- milestones -------------------------------------------------------


def test_list_milestones_reads_fix_version_bundle_values(provider, fake):
    fake.bundle_values["Fix versions"] = [{"name": "Sprint 1"}, {"name": "Sprint 2", "description": "Q1 release"}]

    milestones = provider.list_milestones()

    by_name = {m.name: m for m in milestones}
    assert set(by_name) == {"Sprint 1", "Sprint 2"}
    assert by_name["Sprint 2"].description == "Q1 release"


def test_list_milestones_converts_a_release_date_to_iso(provider, fake):
    # 2025-01-15T00:00:00Z in epoch milliseconds.
    fake.bundle_values["Fix versions"] = [{"name": "Sprint 1", "releaseDate": 1736899200000}]

    milestones = provider.list_milestones()

    assert milestones[0].target == "2025-01-15"


def test_list_milestones_reads_the_released_flag_of_a_fix_version(provider, fake):
    fake.bundle_values["Fix versions"] = [
        {"name": "v1", "released": True},
        {"name": "v2", "released": False},
        {"name": "v3"},
    ]

    released = {m.name: m.released for m in provider.list_milestones()}

    assert released == {"v1": True, "v2": False, "v3": False}


def test_list_milestones_empty_bundle_is_an_empty_list(provider, fake):
    assert provider.list_milestones() == []


def test_list_milestones_reports_a_missing_custom_field_as_the_projects_own_gap(provider, fake):
    # The old message ("check work_items.youtrack.project in
    # ccpr.config.yml") was misleading when the project *is* the right
    # one -- what's actually missing is the custom field itself, on this
    # project, in the tracker.
    del fake.custom_field_ids["Fix versions"]

    with pytest.raises(WorkItemError, match="Fix versions") as exc_info:
        provider.list_milestones()

    error_text = str(exc_info.value)
    assert "check work_items.youtrack.project" not in error_text
    assert "add" in error_text.lower()


def test_a_missing_milestone_field_error_names_the_config_key(provider, fake):
    del fake.custom_field_ids["Fix versions"]

    with pytest.raises(WorkItemError) as exc_info:
        provider.list_milestones()

    assert str(exc_info.value) == (
        "youtrack project '0-0' has no custom field named 'Fix versions' -- add it to this project "
        "in youtrack, or set milestone_field in ccpr.config.yml"
    )


def test_release_milestone_missing_field_error_names_the_config_key(provider, fake):
    del fake.custom_field_ids["Fix versions"]

    with pytest.raises(WorkItemError) as exc_info:
        provider.release_milestone("v1")

    assert str(exc_info.value) == (
        "youtrack project '0-0' has no custom field named 'Fix versions' -- add it to this project "
        "in youtrack, or set milestone_field in ccpr.config.yml"
    )


def test_a_missing_sprint_field_error_names_the_config_key(provider, fake):
    del fake.custom_field_ids["Sprints"]

    with pytest.raises(WorkItemError) as exc_info:
        provider.list_sprints()

    assert str(exc_info.value) == (
        "youtrack project '0-0' has no custom field named 'Sprints' -- add it to this project "
        "in youtrack, or set sprint_field in ccpr.config.yml"
    )


def test_a_missing_type_field_error_keeps_the_add_hint_without_a_config_key(fake, filed_token):
    del fake.custom_field_ids["Type"]

    with pytest.raises(WorkItemError) as exc_info:
        propose_mappings(filed_token, _unmapped_config(), request_json=fake)

    assert "add a 'Type' field to this project in youtrack" in str(exc_info.value)
    assert "ccpr.config.yml" not in str(exc_info.value)


def test_create_milestone_in_engine_mode_creates_a_bundle_value(provider, fake):
    milestone = provider.create_milestone("Sprint 3", target="2025-06-01", description="mid-year")

    assert milestone.name == "Sprint 3"
    assert milestone.target == "2025-06-01"
    assert milestone.description == "mid-year"
    assert any(v["name"] == "Sprint 3" for v in fake.bundle_values["Fix versions"])


def test_create_milestone_in_engine_mode_rejects_a_duplicate_name(provider, fake):
    fake.bundle_values["Fix versions"] = [{"name": "Sprint 1"}]

    with pytest.raises(WorkItemValidationError, match="Sprint 1"):
        provider.create_milestone("Sprint 1")


def test_create_milestone_in_human_mode_refuses_with_a_clear_message(fake, tmp_path):
    human_provider = YouTrackWorkItemProvider(
        tmp_path, make_config(milestone_mode="human"), token=fake.token, request_json=fake
    )

    with pytest.raises(WorkItemValidationError, match="tracker"):
        human_provider.create_milestone("Sprint 1")

    assert fake.bundle_values["Fix versions"] == []


def test_release_milestone_in_engine_mode_posts_released_true_to_the_fix_version(provider, fake):
    fake.bundle_values["Fix versions"] = [{"id": "v-1", "name": "v1"}, {"id": "v-2", "name": "v2"}]

    milestone = provider.release_milestone("v2")

    assert milestone.name == "v2"
    assert milestone.released is True
    assert fake.bundle_value_updates == [("Fix versions", "v-2", {"released": True})]
    assert fake.seen_urls[-1].endswith("/customFields/pcf-fixversions/bundle/values/v-2")
    assert {m.name: m.released for m in provider.list_milestones()} == {"v1": False, "v2": True}


def test_release_milestone_in_engine_mode_rejects_an_unknown_name_without_a_write(provider, fake):
    fake.bundle_values["Fix versions"] = [{"id": "v-1", "name": "v1"}]

    with pytest.raises(WorkItemValidationError, match="unknown milestone 'v9'"):
        provider.release_milestone("v9")

    assert fake.bundle_value_updates == []


def test_release_milestone_in_engine_mode_rejects_an_already_released_one_without_a_write(provider, fake):
    fake.bundle_values["Fix versions"] = [{"id": "v-1", "name": "v1", "released": True}]

    with pytest.raises(WorkItemValidationError, match="milestone 'v1' is already released"):
        provider.release_milestone("v1")

    assert fake.bundle_value_updates == []


def _provider_answering_fix_versions_with(fake, tmp_path, answer):
    def request_json(url, *, token, method="GET", body=None, timeout=10):
        if method == "GET" and "/bundle/values" in url:
            return answer
        return fake(url, token=token, method=method, body=body, timeout=timeout)

    return YouTrackWorkItemProvider(tmp_path, make_config(), token=fake.token, request_json=request_json)


@pytest.mark.parametrize(
    "answer",
    [{"name": "v1", "id": "v-1"}, [{"name": "v1"}], ["v1"]],
    ids=["non-list", "entry-without-id", "entry-not-a-mapping"],
)
def test_release_milestone_with_a_malformed_fix_version_answer_raises_work_item_error_and_posts_nothing(
    fake, tmp_path, answer
):
    malformed = _provider_answering_fix_versions_with(fake, tmp_path, answer)

    with pytest.raises(WorkItemError) as exc_info:
        malformed.release_milestone("v1")

    assert str(exc_info.value) == (
        "unexpected response from the youtrack tracker: the 'Fix versions' bundle values do not have the expected shape"
    )
    assert fake.bundle_value_updates == []


def test_release_milestone_in_human_mode_refuses_and_sends_no_request(fake, tmp_path):
    fake.bundle_values["Fix versions"] = [{"id": "v-1", "name": "v1"}]
    human_provider = YouTrackWorkItemProvider(
        tmp_path, make_config(milestone_mode="human"), token=fake.token, request_json=fake
    )
    urls_before = list(fake.seen_urls)

    with pytest.raises(WorkItemValidationError) as exc_info:
        human_provider.release_milestone("v1")

    assert str(exc_info.value) == (
        "milestone 'v1': this project's youtrack provider is configured with milestone_mode: human -- "
        "mark the 'Fix versions' value as released directly in the tracker instead"
    )
    assert fake.seen_urls == urls_before
    assert fake.bundle_value_updates == []


# -- create_item ------------------------------------------------------


def test_create_item_requests_idreadable_explicitly_on_its_own_post(provider, fake):
    # Manual-check finding F1 (HIGH): a real instance's `POST
    # /issues`, unlike every other request this provider makes,
    # returned no `fields=` at all -- so the tracker created the issue
    # (the fake's stricter, field-accurate response model reflects
    # this: with no `fields=`, only `id`/`$type` come back, never
    # `idReadable`) while create_item() raised "youtrack did not
    # return an idReadable", making a caller believe the create had
    # failed. A caller retrying on that false failure would create a
    # duplicate issue on the tracker.
    item = provider.create_item(title="X", type="task", priority="low")

    assert item.fields.id.startswith("TEST-")
    issues_post_urls = [u for u in fake.seen_urls if u.split("?", 1)[0].endswith("/issues")]
    assert any("fields=" in u and "idReadable" in u.split("?", 1)[1] for u in issues_post_urls)


def test_create_item_resolves_the_internal_project_id_when_config_holds_the_short_name(fake, tmp_path):
    # Manual-check finding F2 (HIGH), verified against a real instance:
    # `work_items.youtrack.project` normally holds the short name (the
    # project-setup recipe asks for a "project key", e.g. "CT") --
    # but `POST /issues` rejects anything except the internal id in
    # `project.id` with HTTP 400 "Invalid structure of entity id: CT".
    # The admin project-lookup endpoint accepts either form as {x}, so
    # this resolves the internal id from whatever the config holds.
    short_name_config = make_config(project=fake.short_name)
    provider_ = YouTrackWorkItemProvider(tmp_path, short_name_config, token=fake.token, request_json=fake)

    item = provider_.create_item(title="X", type="task", priority="low")

    assert item.fields.id.startswith("TEST-")
    # The fake's own POST /issues route already rejects anything but
    # fake.project (the internal id) in project.id -- reaching this
    # point at all proves the right id was sent, but assert it
    # explicitly too, against the raw stored request outcome.
    assert fake.project != fake.short_name  # the two forms must actually differ for this to prove anything


def test_create_item_still_accepts_the_internal_id_form_in_config(provider, fake):
    # The config may already hold the internal id directly (both forms
    # are accepted, see YouTrackConfig.project's docstring) -- resolving
    # it through the admin lookup must be a no-op in that case.
    item = provider.create_item(title="X", type="task", priority="low")

    assert item.fields.id.startswith("TEST-")


def test_create_item_maps_fields_and_returns_the_created_item(provider, fake):
    item = provider.create_item(title="Add login form", type="story", priority="high", body="Some description.")

    assert item.fields.id.startswith("TEST-")
    assert item.fields.title == "Add login form"
    assert item.fields.type == "story"
    assert item.fields.state == "open"
    assert item.fields.priority == "high"
    assert item.body == "Some description."

    raw = fake.issues[item.fields.id]
    by_name = {cf["name"]: cf for cf in raw["customFields"]}
    assert by_name["Type"]["value"]["name"] == "Story"
    assert by_name["State"]["value"]["name"] == "Open"
    assert by_name["Priority"]["value"]["name"] == "High"


def test_create_item_writes_the_source_footer(provider, fake):
    item = provider.create_item(title="X", type="task", priority="low", source="wi-abc123", body="Body text.")

    assert item.fields.source == "wi-abc123"
    assert item.body == "Body text."
    assert fake.issues[item.fields.id]["description"] == "Body text.\n\n---\nccpr-source: wi-abc123"


def test_create_item_rejects_an_unknown_type(provider):
    with pytest.raises(WorkItemValidationError):
        provider.create_item(title="X", type="feature", priority="medium")


def test_create_item_rejects_an_epic_with_a_parent(provider):
    with pytest.raises(WorkItemValidationError, match="parent"):
        provider.create_item(title="X", type="epic", priority="medium", parent="TEST-1")


def test_create_item_rejects_a_type_with_no_mapping_entry(fake, tmp_path):
    incomplete_config = make_config(type_map={"epic": "Epic", "story": "Story", "bug": "Bug"})
    incomplete_provider = YouTrackWorkItemProvider(tmp_path, incomplete_config, token=fake.token, request_json=fake)

    with pytest.raises(WorkItemValidationError, match="task"):
        incomplete_provider.create_item(title="X", type="task", priority="medium")


def test_create_item_rejects_an_unknown_parent(provider):
    with pytest.raises(WorkItemValidationError, match="TEST-999"):
        provider.create_item(title="X", type="story", priority="medium", parent="TEST-999")


def test_create_item_rejects_a_parent_that_is_not_an_epic(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields(type_name="Story"))

    with pytest.raises(WorkItemValidationError, match="epic"):
        provider.create_item(title="X", type="task", priority="medium", parent="TEST-1")


def test_create_item_links_to_its_parent_epic(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields(type_name="Epic"))

    item = provider.create_item(title="X", type="story", priority="medium", parent="TEST-1")

    assert item.fields.parent == "TEST-1"
    assert fake.commands[-1] == {"query": "subtask of TEST-1", "issues": [{"idReadable": item.fields.id}]}


def test_create_item_raises_when_the_link_command_does_not_actually_apply(provider, fake):
    # YouTrack's /api/commands can report success without the mutation
    # actually applying (IC-58 fix pass, MEDIUM) -- create_item() must
    # re-read the issue and raise rather than silently return an item
    # with the wrong (or no) parent.
    fake.seed_issue("TEST-1", **_basic_fields(type_name="Epic"))
    fake.ignore_commands = True

    with pytest.raises(WorkItemError, match="TEST-1"):
        provider.create_item(title="X", type="story", priority="medium", parent="TEST-1")


def _provider_failing_when(fake, tmp_path, should_fail):
    """A provider whose tracker answers like `fake` except that a request for
    which `should_fail(url, method, body)` is true fails at transport level.
    """

    def request_json(url, *, token, method="GET", body=None, timeout=10):
        if should_fail(url, method, body):
            raise TransportError("simulated outage")
        return fake(url, token=token, method=method, body=body, timeout=timeout)

    return YouTrackWorkItemProvider(tmp_path, make_config(), token=fake.token, request_json=request_json)


def _issue_ids(fake):
    return set(fake.issues)


def test_create_item_names_the_created_id_and_the_repair_command_when_the_link_request_fails(fake, tmp_path):
    fake.seed_issue("TEST-1", **_basic_fields(type_name="Epic"))
    failing = _provider_failing_when(fake, tmp_path, lambda url, method, body: url.endswith("/commands"))

    with pytest.raises(WorkItemError) as excinfo:
        failing.create_item(title="X", type="story", priority="medium", parent="TEST-1")

    created = _issue_ids(fake) - {"TEST-1"}
    assert len(created) == 1
    message = str(excinfo.value)
    assert next(iter(created)) in message
    assert f"ccpr item set {next(iter(created))} --parent TEST-1" in message
    assert "do not" in message


def test_create_item_names_the_created_id_when_the_verify_read_after_the_link_fails(fake, tmp_path):
    fake.seed_issue("TEST-1", **_basic_fields(type_name="Epic"))
    linked = []

    def should_fail(url, method, body):
        if method == "POST" and url.endswith("/commands"):
            linked.append(True)
            return False
        return bool(linked) and method == "GET" and "/issues/" in url

    failing = _provider_failing_when(fake, tmp_path, should_fail)

    with pytest.raises(WorkItemError) as excinfo:
        failing.create_item(title="X", type="story", priority="medium", parent="TEST-1")

    created = next(iter(_issue_ids(fake) - {"TEST-1"}))
    assert len(_issue_ids(fake)) == 2
    assert created in str(excinfo.value)
    assert f"ccpr item set {created} --parent TEST-1" in str(excinfo.value)


def test_create_item_names_the_created_id_when_reading_the_item_back_fails(fake, tmp_path):
    failing = _provider_failing_when(
        fake, tmp_path, lambda url, method, body: method == "GET" and "/issues/" in url.split("?")[0]
    )

    with pytest.raises(WorkItemError) as excinfo:
        failing.create_item(title="X", type="story", priority="medium")

    assert len(fake.issues) == 1
    created = next(iter(fake.issues))
    assert created in str(excinfo.value)
    assert f"ccpr item show {created}" in str(excinfo.value)


def test_update_item_says_the_item_has_no_parent_when_the_relink_fails_after_the_unlink(fake, tmp_path):
    fake.seed_issue("TEST-1", **_basic_fields(type_name="Epic"))
    fake.seed_issue("TEST-2", **_basic_fields(type_name="Epic"))
    created = provider_for(fake, tmp_path).create_item(title="X", type="story", priority="medium", parent="TEST-1")
    failing = _provider_failing_when(
        fake, tmp_path, lambda url, method, body: bool(body) and body.get("query") == "subtask of TEST-2"
    )

    with pytest.raises(WorkItemError) as excinfo:
        failing.update_item(created.fields.id, parent="TEST-2")

    message = str(excinfo.value)
    assert created.fields.id in message
    assert "without a parent" in message
    assert f"ccpr item set {created.fields.id} --parent TEST-2" in message


def provider_for(fake, tmp_path):
    return YouTrackWorkItemProvider(tmp_path, make_config(), token=fake.token, request_json=fake)


def test_create_item_names_the_id_and_item_show_when_only_the_final_read_back_fails(fake, tmp_path):
    fake.seed_issue("TEST-1", **_basic_fields(type_name="Epic"))
    state = {"commands": 0, "gets_after_link": 0}

    def should_fail(url, method, body):
        if method == "POST" and url.endswith("/commands"):
            state["commands"] += 1
            return False
        if state["commands"] and method == "GET" and "/issues/" in url.split("?")[0]:
            state["gets_after_link"] += 1
            return state["gets_after_link"] >= 2  # the verify read passes, the final get_item fails
        return False

    failing = _provider_failing_when(fake, tmp_path, should_fail)

    with pytest.raises(WorkItemError) as excinfo:
        failing.create_item(title="X", type="story", priority="medium", parent="TEST-1")

    created = next(iter(set(fake.issues) - {"TEST-1"}))
    assert created in str(excinfo.value)
    assert f"ccpr item show {created}" in str(excinfo.value)
    assert "linking" not in str(excinfo.value)


def test_update_item_does_not_claim_an_unlink_when_the_item_had_no_parent(fake, tmp_path):
    fake.seed_issue("TEST-1", **_basic_fields(type_name="Epic"))
    created = provider_for(fake, tmp_path).create_item(title="X", type="story", priority="medium")
    failing = _provider_failing_when(fake, tmp_path, lambda url, method, body: url.endswith("/commands"))

    with pytest.raises(WorkItemError) as excinfo:
        failing.update_item(created.fields.id, parent="TEST-1")

    assert "unlinked" not in str(excinfo.value)
    assert "without a parent" not in str(excinfo.value)


def test_create_item_rejects_an_unknown_milestone(provider):
    with pytest.raises(WorkItemValidationError, match="Sprint 9"):
        provider.create_item(title="X", type="story", priority="medium", milestone="Sprint 9")


def test_create_item_sets_the_milestone_fix_version(provider, fake):
    fake.bundle_values["Fix versions"] = [{"name": "Sprint 1"}]

    item = provider.create_item(title="X", type="story", priority="medium", milestone="Sprint 1")

    assert item.fields.milestone == "Sprint 1"


# -- update_item / set_state -------------------------------------------


def test_update_item_changes_the_title_and_leaves_other_fields(provider, fake):
    created = provider.create_item(title="Old title", type="story", priority="medium")

    updated = provider.update_item(created.fields.id, title="New title")

    assert updated.fields.title == "New title"
    assert updated.fields.type == "story"
    assert updated.fields.priority == "medium"


def test_update_item_sends_only_the_changed_fields(provider, fake):
    # PO decision: sending every field every time (a stale snapshot,
    # since it's whatever update_item() itself just re-derived from a
    # get_item() at the start of the call) risks a concurrent writer's
    # change to an unrelated field being silently reverted -- "last
    # writer wins per field" is an accepted, documented limitation
    # (see this module's docstring), but "last writer wins for every
    # field regardless of which one it actually meant to touch" is not.
    created = provider.create_item(title="Old title", type="story", priority="medium")
    fake.issue_update_bodies.clear()

    provider.update_item(created.fields.id, title="New title")

    assert len(fake.issue_update_bodies) == 1
    _, sent_body = fake.issue_update_bodies[0]
    assert sent_body == {"summary": "New title"}


def test_update_item_sends_only_the_changed_custom_field(provider, fake):
    created = provider.create_item(title="X", type="story", priority="medium")
    fake.issue_update_bodies.clear()

    provider.update_item(created.fields.id, priority="high")

    _, sent_body = fake.issue_update_bodies[0]
    assert "summary" not in sent_body
    assert "description" not in sent_body
    assert [cf["name"] for cf in sent_body["customFields"]] == ["Priority"]


def test_update_item_with_no_actual_change_sends_no_write_at_all(provider, fake):
    created = provider.create_item(title="X", type="story", priority="medium")
    fake.issue_update_bodies.clear()

    provider.update_item(created.fields.id, title="X", type="story", priority="medium")

    assert fake.issue_update_bodies == []


def test_update_item_rejects_an_unknown_field(provider):
    with pytest.raises(WorkItemValidationError, match="bogus"):
        provider.update_item("TEST-1", bogus="x")


def test_update_item_raises_not_found_for_a_missing_item(provider):
    with pytest.raises(WorkItemNotFoundError):
        provider.update_item("TEST-404", title="x")


def test_update_item_rejects_a_malformed_item_id_before_any_request(provider, fake):
    with pytest.raises(WorkItemValidationError, match="item_id"):
        provider.update_item("TEST-1?fields=x", title="x")

    assert fake.seen_urls == []


def test_update_item_rejects_a_poisoned_parent_id_read_back_from_the_tracker(provider, fake):
    # Pentest LOW-002: old_parent for the "remove subtask of" command
    # comes from _read_parent(), i.e. from the tracker's own response
    # -- validate it too before building the command string, not just
    # ids a caller supplied directly, in case a compromised/malicious
    # tracker response tries to smuggle extra command syntax there.
    fake.seed_issue("TEST-1", **_basic_fields(type_name="Epic"))
    created = provider.create_item(title="X", type="story", priority="medium", parent="TEST-1")
    # Poison the stored link's target id directly in the fake store,
    # bypassing the normal (validated) /api/commands write path.
    fake.issues[created.fields.id]["links"] = [_inward_subtask_link("TEST-1 and Fixed")]

    with pytest.raises(WorkItemValidationError, match="parent"):
        provider.update_item(created.fields.id, parent=None)

    assert fake.commands[-1]["query"] == "subtask of TEST-1"  # no new command was ever sent


def test_update_item_changes_state_and_priority(provider, fake):
    created = provider.create_item(title="X", type="story", priority="low")

    updated = provider.update_item(created.fields.id, state="done", priority="critical")

    assert updated.fields.state == "done"
    assert updated.fields.priority == "critical"


def test_set_state_is_shorthand_for_update_item_state(provider, fake):
    created = provider.create_item(title="X", type="story", priority="low")

    updated = provider.set_state(created.fields.id, "in-progress")

    assert updated.fields.state == "in-progress"


def test_resolved_is_written_with_its_configured_tracker_value(fake, tmp_path):
    config = make_config(state_map={**STATE_MAP, "resolved": "Verified"})
    provider = YouTrackWorkItemProvider(tmp_path, config, token=fake.token, request_json=fake)
    created = provider.create_item(title="X", type="story", priority="low")

    updated = provider.set_state(created.fields.id, "resolved")

    assert updated.fields.state == "resolved"


def test_ready_is_written_with_its_configured_tracker_value_and_needs_a_mapping(fake, tmp_path, provider):
    mapped = YouTrackWorkItemProvider(
        tmp_path, make_config(state_map={**STATE_MAP, "ready": "Ready"}), token=fake.token, request_json=fake
    )
    created = mapped.create_item(title="X", type="story", priority="low")

    assert mapped.set_state(created.fields.id, "ready").fields.state == "ready"
    unmapped_item = provider.create_item(title="Y", type="story", priority="low")
    with pytest.raises(WorkItemValidationError, match="ready.*state_map"):
        provider.set_state(unmapped_item.fields.id, "ready")


def test_propose_mappings_places_ready_on_an_exact_match(fake, filed_token):
    fake.bundle_values["Type"] = []
    fake.bundle_values["State"] = [{"name": "Open"}, {"name": "Ready"}, {"name": "Resolved"}]
    fake.bundle_values["Priority"] = []

    proposal = propose_mappings(filed_token, _unmapped_config(), request_json=fake)

    assert proposal["state_map"] == {"open": "Open", "ready": "Ready"}


def test_setting_resolved_without_a_mapping_fails_loudly_with_a_hint(provider, fake):
    created = provider.create_item(title="X", type="story", priority="low")

    with pytest.raises(WorkItemValidationError) as excinfo:
        provider.set_state(created.fields.id, "resolved")

    assert "state_map" in str(excinfo.value)
    assert "resolved" in str(excinfo.value)
    assert "ccpr.config.yml" in str(excinfo.value)


def test_a_config_without_a_resolved_mapping_still_reads_and_sets_every_other_state(provider, fake):
    created = provider.create_item(title="X", type="story", priority="low")

    provider.set_state(created.fields.id, "in-progress")
    provider.set_state(created.fields.id, "done")

    assert provider.get_item(created.fields.id).fields.state == "done"


def test_update_item_sets_a_milestone(provider, fake):
    fake.bundle_values["Fix versions"] = [{"name": "Sprint 1"}]
    created = provider.create_item(title="X", type="story", priority="medium")

    updated = provider.update_item(created.fields.id, milestone="Sprint 1")

    assert updated.fields.milestone == "Sprint 1"


def test_update_item_clears_a_milestone_when_given_none(provider, fake):
    fake.bundle_values["Fix versions"] = [{"name": "Sprint 1"}]
    created = provider.create_item(title="X", type="story", priority="medium", milestone="Sprint 1")

    updated = provider.update_item(created.fields.id, milestone=None)

    assert updated.fields.milestone is None


def test_update_item_rejects_an_unknown_milestone(provider, fake):
    created = provider.create_item(title="X", type="story", priority="medium")

    with pytest.raises(WorkItemValidationError, match="Sprint 9"):
        provider.update_item(created.fields.id, milestone="Sprint 9")


def test_update_item_clears_the_source_footer_when_given_none(provider, fake):
    created = provider.create_item(title="X", type="story", priority="medium", source="wi-abc", body="Body.")

    updated = provider.update_item(created.fields.id, source=None)

    assert updated.fields.source is None
    assert updated.body == "Body."
    assert fake.issues[created.fields.id]["description"] == "Body."


def test_update_item_sets_a_new_parent(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields(type_name="Epic"))
    created = provider.create_item(title="X", type="story", priority="medium")

    updated = provider.update_item(created.fields.id, parent="TEST-1")

    assert updated.fields.parent == "TEST-1"
    assert fake.commands[-1] == {"query": "subtask of TEST-1", "issues": [{"idReadable": created.fields.id}]}


def test_update_item_clears_the_parent_when_given_none(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields(type_name="Epic"))
    created = provider.create_item(title="X", type="story", priority="medium", parent="TEST-1")

    updated = provider.update_item(created.fields.id, parent=None)

    assert updated.fields.parent is None
    assert fake.commands[-1] == {
        "query": "remove subtask of TEST-1",
        "issues": [{"idReadable": created.fields.id}],
    }


def test_update_item_changes_the_parent_to_a_different_epic(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields(type_name="Epic"))
    fake.seed_issue("TEST-2", **_basic_fields(type_name="Epic"))
    created = provider.create_item(title="X", type="story", priority="medium", parent="TEST-1")

    updated = provider.update_item(created.fields.id, parent="TEST-2")

    assert updated.fields.parent == "TEST-2"
    queries = [c["query"] for c in fake.commands]
    assert "remove subtask of TEST-1" in queries
    assert "subtask of TEST-2" in queries


def test_update_item_rejects_a_parent_that_is_not_an_epic(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields(type_name="Story"))
    created = provider.create_item(title="X", type="task", priority="medium")

    with pytest.raises(WorkItemValidationError, match="epic"):
        provider.update_item(created.fields.id, parent="TEST-1")


def test_update_item_raises_when_the_unlink_command_does_not_actually_apply(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields(type_name="Epic"))
    created = provider.create_item(title="X", type="story", priority="medium", parent="TEST-1")
    fake.ignore_commands = True

    with pytest.raises(WorkItemError, match=created.fields.id):
        provider.update_item(created.fields.id, parent=None)


def test_update_item_raises_when_the_relink_command_does_not_actually_apply(provider, fake):
    # The removal half of a parent *change* is verified first (see
    # update_item()) -- with commands ignored, that's the one that
    # fails, before the "subtask of TEST-2" add command is even sent.
    fake.seed_issue("TEST-1", **_basic_fields(type_name="Epic"))
    fake.seed_issue("TEST-2", **_basic_fields(type_name="Epic"))
    created = provider.create_item(title="X", type="story", priority="medium", parent="TEST-1")
    fake.ignore_commands = True

    with pytest.raises(WorkItemError, match=created.fields.id):
        provider.update_item(created.fields.id, parent="TEST-2")

    assert fake.commands[-1]["query"] == "remove subtask of TEST-1"


def test_update_item_rejects_retyping_an_epic_with_dependents(provider, fake):
    epic = provider.create_item(title="Epic", type="epic", priority="medium")
    provider.create_item(title="Child", type="story", priority="medium", parent=epic.fields.id)

    with pytest.raises(WorkItemValidationError, match=epic.fields.id):
        provider.update_item(epic.fields.id, type="story")


# -- health_check -------------------------------------------------------


def test_health_check_ok_when_the_tracker_responds(provider):
    health = provider.health_check()

    assert health.ok is True
    assert "test-user" in health.detail


def test_health_check_reports_not_ok_on_an_auth_error(fake, tmp_path):
    def failing_request(*args, **kwargs):
        raise AuthError("nope")

    failing_provider = YouTrackWorkItemProvider(tmp_path, make_config(), token="wrong", request_json=failing_request)

    health = failing_provider.health_check()

    assert health.ok is False
    assert health.detail == "nope"


def test_health_check_reports_not_ok_when_no_token_can_be_resolved(tmp_path, monkeypatch):
    project_root = tmp_path / "project"
    project_root.mkdir()
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(tmp_path / "empty-credentials-dir"))
    provider_without_token = YouTrackWorkItemProvider(project_root, make_config())

    health = provider_without_token.health_check()

    assert health.ok is False
    assert "no credentials" in health.detail


def test_health_check_fails_naming_every_missing_required_field_with_the_hint_to_add_it(provider, fake):
    del fake.custom_field_ids["Type"]
    del fake.custom_field_ids["Priority"]

    health = provider.health_check()

    assert health.ok is False
    assert health.detail == (
        "youtrack project '0-0' has no custom field 'Type', 'Priority' -- add the field to this project in youtrack"
    )
    assert "'State'" not in health.detail
    assert "add" in health.detail


def test_health_check_stays_ok_and_names_a_missing_milestone_field_with_its_config_key(provider, fake):
    del fake.custom_field_ids["Fix versions"]

    health = provider.health_check()

    assert health.ok is True
    assert health.detail == (
        "connected as test-user; no field 'Fix versions' (milestone_field) -- milestone commands fail "
        "until it exists or milestone_field names another field"
    )


def test_health_check_names_the_configured_milestone_field_when_it_is_missing(fake, tmp_path):
    custom = YouTrackWorkItemProvider(
        tmp_path, make_config(milestone_field="Releases"), token=fake.token, request_json=fake
    )

    health = custom.health_check()

    assert health.ok is True
    assert "no field 'Releases' (milestone_field)" in health.detail


def test_health_check_stays_ok_and_names_a_missing_sprint_field_with_its_config_key(provider, fake):
    del fake.custom_field_ids["Sprints"]

    health = provider.health_check()

    assert health.ok is True
    assert health.detail == (
        "connected as test-user; no field 'Sprints' (sprint_field) -- sprint commands fail "
        "until it exists or sprint_field names another field"
    )


def test_health_check_keeps_the_login_line_when_no_field_is_missing(provider):
    assert provider.health_check().detail == "connected as test-user"


def test_health_check_fails_naming_only_the_required_fields_when_an_optional_one_is_missing_too(provider, fake):
    del fake.custom_field_ids["State"]
    del fake.custom_field_ids["Sprints"]

    health = provider.health_check()

    assert health.ok is False
    assert "'State'" in health.detail
    assert "Sprints" not in health.detail


def test_health_check_reports_not_ok_with_the_request_message_when_the_field_listing_fails(fake, tmp_path):
    def listing_fails(url, **kwargs):
        if url.split("?")[0].endswith("/customFields"):
            raise TransportError("listing refused")
        return fake(url, **kwargs)

    failing = YouTrackWorkItemProvider(tmp_path, make_config(), token=fake.token, request_json=listing_fails)

    health = failing.health_check()

    assert health.ok is False
    assert health.detail == "listing refused"


def _provider_whose_listing_raises(fake, tmp_path, error):
    def listing_raises(url, **kwargs):
        if url.split("?")[0].endswith("/customFields"):
            raise error
        return fake(url, **kwargs)

    return YouTrackWorkItemProvider(tmp_path, make_config(), token=fake.token, request_json=listing_raises)


@pytest.mark.parametrize("status", [401, 403])
def test_health_check_stays_ok_and_says_the_fields_were_not_checked_when_the_listing_is_refused(fake, tmp_path, status):
    refused = _provider_whose_listing_raises(fake, tmp_path, AuthError(f"authentication failed (HTTP {status})"))

    health = refused.health_check()

    assert health.ok is True
    assert health.detail == (
        "connected as test-user; project custom fields not checked: the token has no permission to list them"
    )


def test_health_check_still_fails_when_the_login_request_is_refused(fake, tmp_path):
    def me_refused(url, **kwargs):
        if "/users/me" in url:
            raise AuthError("authentication failed (HTTP 403)")
        return fake(url, **kwargs)

    refused = YouTrackWorkItemProvider(tmp_path, make_config(), token=fake.token, request_json=me_refused)

    health = refused.health_check()

    assert health.ok is False
    assert "authentication failed (HTTP 403)" in health.detail


def test_health_check_still_fails_when_the_field_listing_is_not_found(fake, tmp_path):
    missing = _provider_whose_listing_raises(fake, tmp_path, NotFoundError("not found (HTTP 404)"))

    health = missing.health_check()

    assert health.ok is False
    assert "not found (HTTP 404)" in health.detail


def test_health_check_still_fails_when_the_field_listing_has_a_bad_shape(fake, tmp_path):
    def bad_shape(url, **kwargs):
        if url.split("?")[0].endswith("/customFields"):
            return {"not": "a list"}
        return fake(url, **kwargs)

    odd = YouTrackWorkItemProvider(tmp_path, make_config(), token=fake.token, request_json=bad_shape)

    assert odd.health_check().ok is False


@pytest.mark.parametrize("error", [AuthError("authentication failed (HTTP 403)"), TransportError("connection refused")])
def test_a_tracker_that_cannot_be_used_is_reported_with_the_unusable_prefix_once(fake, tmp_path, monkeypatch, error):
    from ccpr.engine import workitems
    from ccpr.schema.config import WorkItemsConfig

    def me_fails(url, **kwargs):
        if "/users/me" in url:
            raise error
        return fake(url, **kwargs)

    failing = YouTrackWorkItemProvider(tmp_path, make_config(), token=fake.token, request_json=me_fails)
    monkeypatch.setattr(workitems, "get_provider", lambda *args, **kwargs: failing)

    with pytest.raises(workitems.ProviderUnavailableError) as raised:
        workitems.get_checked_provider(tmp_path, WorkItemsConfig(provider="youtrack"))

    assert str(raised.value) == f"the work-item tracker is not reachable/usable: {error}"


class _YoutrackPingHandler(http.server.BaseHTTPRequestHandler):
    seen_authorization = []

    def do_GET(self):  # noqa: N802
        type(self).seen_authorization.append(self.headers.get("Authorization"))
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        if self.path.split("?")[0].endswith("/customFields"):
            names = ["Type", "State", "Priority", "Fix versions", "Sprints"]
            body = [{"id": f"pcf-{i}", "field": {"name": name}} for i, name in enumerate(names)]
        else:
            body = {"login": "real-http-user"}
        self.wfile.write(json.dumps(body).encode("utf-8"))

    def log_message(self, format, *args):  # noqa: A002
        pass


def test_health_check_uses_real_http_end_to_end(tmp_path, monkeypatch):
    """The provider's *default* wiring -- no injected `request_json` --
    must actually be able to talk to a tracker over a real socket, not
    just satisfy the fake router's contract.
    """
    _YoutrackPingHandler.seen_authorization = []
    server = http.server.HTTPServer(("127.0.0.1", 0), _YoutrackPingHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base_url = f"http://127.0.0.1:{server.server_address[1]}"
        project_root = tmp_path / "project"
        project_root.mkdir()
        credentials_dir = tmp_path / "credentials"
        monkeypatch.setenv("CCPR_CONFIG_DIR", str(credentials_dir))
        upsert_credential("tracker-1", CredentialEntry(token_env="CCPR_TEST_YT_E2E_TOKEN", base_url=base_url))
        monkeypatch.setenv("CCPR_TEST_YT_E2E_TOKEN", "e2e-secret-token")

        provider_ = YouTrackWorkItemProvider(project_root, make_config())

        health = provider_.health_check()
    finally:
        server.shutdown()
        thread.join(timeout=5)

    assert health.ok is True
    assert _YoutrackPingHandler.seen_authorization == ["Bearer e2e-secret-token"] * 2  # login, then field listing


# -- propose_mappings ---------------------------------------------------


@pytest.fixture
def filed_token(fake, tmp_path, monkeypatch):
    """The fake tracker's token, filed the way setup files it: an env-var
    source in the user-local credentials file, bound to the fake's base_url.
    Returns the project root `propose_mappings()` resolves it against.
    """
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("CCPR_TEST_PROPOSE_TOKEN", fake.token)
    upsert_credential(
        "tracker-1", CredentialEntry(token_env="CCPR_TEST_PROPOSE_TOKEN", base_url="https://youtrack.invalid")
    )
    return tmp_path / "project"


def _unmapped_config(**overrides):
    return make_config(type_map=None, state_map=None, priority_map=None, **overrides)


def test_propose_mappings_resolves_the_token_from_credentials(fake, filed_token):
    # fake.__call__ asserts the bearer token it receives is its own: the
    # filed credential is what reaches the tracker.
    fake.bundle_values["Type"] = [{"name": "Epic"}]
    fake.bundle_values["State"] = []
    fake.bundle_values["Priority"] = []

    proposal = propose_mappings(filed_token, _unmapped_config(), request_json=fake)

    assert proposal["type_map"] == {"epic": "Epic"}
    assert all(url.startswith("https://youtrack.invalid/api/") for url in fake.seen_urls)


def test_propose_mappings_matches_tracker_values_case_insensitively(fake, filed_token):
    fake.bundle_values["Type"] = [{"name": "Epic"}, {"name": "Story"}, {"name": "Bug"}, {"name": "task"}]
    fake.bundle_values["State"] = [{"name": "Open"}, {"name": "in-progress"}, {"name": "Fixed"}]
    fake.bundle_values["Priority"] = [{"name": "Critical"}, {"name": "High"}, {"name": "Normal"}, {"name": "Low"}]

    proposal = propose_mappings(filed_token, _unmapped_config(), request_json=fake)

    assert proposal["type_map"] == {"epic": "Epic", "story": "Story", "bug": "Bug", "task": "task"}
    assert proposal["state_map"] == {"open": "Open", "in-progress": "in-progress"}
    assert proposal["priority_map"] == {"critical": "Critical", "high": "High", "medium": "Normal", "low": "Low"}


def test_propose_mappings_never_places_resolved_it_is_mapped_on_purpose(fake, filed_token):
    # A tracker state called "Resolved" is often terminal; `resolved` must be a
    # non-terminal "waiting for acceptance" state the human picks deliberately.
    fake.bundle_values["Type"] = []
    fake.bundle_values["State"] = [{"name": "Open"}, {"name": "Resolved"}]
    fake.bundle_values["Priority"] = []

    proposal = propose_mappings(filed_token, _unmapped_config(), request_json=fake)

    assert proposal["state_map"] == {"open": "Open"}
    assert "Resolved" in proposal["unmatched"]["state_map"]


def test_propose_mappings_reports_the_tracker_values_it_did_not_place(fake, filed_token):
    fake.bundle_values["Type"] = [{"name": "Epic"}, {"name": "Parked"}, {"name": "tas\u212a"}]
    fake.bundle_values["State"] = []
    fake.bundle_values["Priority"] = []

    proposal = propose_mappings(filed_token, _unmapped_config(), request_json=fake)

    assert proposal["type_map"] == {"epic": "Epic"}
    assert proposal["unmatched"]["type_map"] == ["Parked", "tas\u212a"]
    assert proposal["unmatched"]["state_map"] == []


def test_propose_mappings_leaves_out_a_value_with_no_confident_match(fake, filed_token):
    fake.bundle_values["Type"] = [{"name": "Parked"}]
    fake.bundle_values["State"] = []
    fake.bundle_values["Priority"] = []

    proposal = propose_mappings(filed_token, _unmapped_config(), request_json=fake)

    assert proposal["type_map"] == {}
    assert proposal["state_map"] == {}
    assert proposal["priority_map"] == {}


def test_propose_mappings_rejects_a_malformed_project_shape_before_any_request(fake, filed_token):
    # Pentest HIGH-001: the project is interpolated into admin URLs.
    with pytest.raises(WorkItemValidationError, match="project"):
        propose_mappings(filed_token, _unmapped_config(project="PROJ/../../../admin/users"), request_json=fake)

    assert fake.seen_urls == []


def test_propose_mappings_refuses_an_unsafe_base_url_without_sending_anything(fake, filed_token, tmp_path, monkeypatch):
    # Plain http to a public host in the instance's entry: resolve_token() raises
    # CredentialsError, surfaced as a WorkItemError that never holds the token.
    credentials_file = tmp_path / "cfg" / "credentials.yml"
    credentials_file.write_text(
        "credentials:\n  tracker-1:\n    base_url: http://youtrack.example.invalid\n"
        "    token_env: CCPR_TEST_PROPOSE_TOKEN\n",
        encoding="utf-8",
    )
    credentials_file.chmod(0o600)

    with pytest.raises(WorkItemError) as excinfo:
        propose_mappings(filed_token, _unmapped_config(), request_json=fake)

    assert fake.token not in str(excinfo.value)
    assert fake.seen_urls == []


def test_propose_mappings_fails_cleanly_without_a_credentials_entry(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(tmp_path / "empty-cfg"))

    with pytest.raises(WorkItemError, match="no credentials"):
        propose_mappings(tmp_path / "project", _unmapped_config(), request_json=fake)

    assert fake.seen_urls == []


def test_propose_mappings_raises_naming_the_field_when_the_project_has_no_priority_field(fake, filed_token):
    del fake.custom_field_ids["Priority"]

    with pytest.raises(WorkItemError, match="Priority"):
        propose_mappings(filed_token, _unmapped_config(), request_json=fake)


@pytest.mark.parametrize("bad_response", [{"x": 1}, [{"id": 1}], "text", [{"id": 1, "field": {}}]])
def test_propose_mappings_reports_an_unexpected_custom_field_listing_as_a_work_item_error(filed_token, bad_response):
    with pytest.raises(WorkItemError, match="unexpected"):
        propose_mappings(filed_token, _unmapped_config(), request_json=lambda url, **kw: bad_response)


@pytest.mark.parametrize("bad_values", [{"x": 1}, [{"id": 1}], "text"])
def test_propose_mappings_reports_unexpected_bundle_values_as_a_work_item_error(filed_token, bad_values):
    def tracker(url, **kw):
        if url.split("?")[0].endswith("/customFields"):
            return [{"id": "pcf-type", "field": {"name": "Type"}}]
        return bad_values

    with pytest.raises(WorkItemError, match="unexpected"):
        propose_mappings(filed_token, _unmapped_config(), request_json=tracker)


def test_propose_mappings_does_not_match_a_non_ascii_lookalike_name(fake, filed_token):
    # "tas\u212a" (Kelvin sign) lower-cases to "task".
    fake.bundle_values["Type"] = [{"name": "tas\u212a"}, {"name": "Bug"}]
    fake.bundle_values["State"] = []
    fake.bundle_values["Priority"] = []

    proposal = propose_mappings(filed_token, _unmapped_config(), request_json=fake)

    assert proposal["type_map"] == {"bug": "Bug"}


# -- configurable milestone field ---------------------------------------------


@pytest.fixture
def releases_provider(fake, tmp_path):
    fake.custom_field_ids["Releases"] = "pcf-releases"
    fake.bundle_values["Releases"] = [{"id": "r-1", "name": "R1"}]
    return YouTrackWorkItemProvider(
        tmp_path, make_config(milestone_field="Releases"), token=fake.token, request_json=fake
    )


def _releases_field(*names):
    return {
        "name": "Releases",
        "$type": "MultiVersionIssueCustomField",
        "value": [{"name": n} for n in names],
    }


def test_the_milestone_field_name_comes_from_the_config_when_reading(releases_provider, fake):
    with_release = _basic_fields()
    with_release["customFields"].append(_releases_field("R1"))
    fake.seed_issue("TEST-1", **with_release)
    fake.seed_issue("TEST-2", **_basic_fields(versions=["Sprint 1"]))  # the default field: ignored

    assert releases_provider.get_item("TEST-1").fields.milestone == "R1"
    assert releases_provider.get_item("TEST-2").fields.milestone is None
    assert [m.name for m in releases_provider.list_milestones()] == ["R1"]


def test_the_milestone_field_name_comes_from_the_config_when_writing_an_item(releases_provider, fake):
    created = releases_provider.create_item(title="X", type="story", priority="medium", milestone="R1")
    fake.issue_update_bodies.clear()
    fake.bundle_values["Releases"].append({"id": "r-2", "name": "R2"})

    releases_provider.update_item(created.fields.id, milestone="R2")

    _, sent_body = fake.issue_update_bodies[0]
    assert [cf["name"] for cf in sent_body["customFields"]] == ["Releases"]
    assert releases_provider.get_item(created.fields.id).fields.milestone == "R2"


def test_the_milestone_field_name_comes_from_the_config_when_creating_a_milestone(releases_provider, fake):
    releases_provider.create_milestone("R2")

    assert [v["name"] for v in fake.bundle_values["Releases"]] == ["R1", "R2"]
    assert fake.bundle_values["Fix versions"] == []


def test_the_milestone_field_name_comes_from_the_config_when_releasing_a_milestone(releases_provider, fake):
    releases_provider.release_milestone("R1")

    assert fake.bundle_value_updates == [("Releases", "r-1", {"released": True})]


def test_the_human_mode_refusal_names_the_configured_milestone_field(fake, tmp_path):
    custom = YouTrackWorkItemProvider(
        tmp_path, make_config(milestone_mode="human", milestone_field="Releases"), token=fake.token, request_json=fake
    )

    with pytest.raises(WorkItemValidationError, match="'Releases' value as released"):
        custom.release_milestone("R1")
    with pytest.raises(WorkItemValidationError, match="create the 'Releases' value"):
        custom.create_milestone("R2")


def test_a_defective_item_with_two_values_in_the_milestone_field_names_that_field(releases_provider, fake):
    two = _basic_fields()
    two["customFields"].append(_releases_field("R1", "R2"))
    fake.seed_issue("TEST-1", **two)

    with pytest.raises(WorkItemValidationError, match="more than one value in 'Releases'"):
        releases_provider.get_item("TEST-1")


# -- sprints -----------------------------------------------------------------


def _sprint_field(*names, field_name="Sprints"):
    return {
        "name": field_name,
        "$type": "MultiVersionIssueCustomField",
        "value": [{"name": n} for n in names],
    }


def _fields_with_sprints(*names, field_name="Sprints"):
    fields = _basic_fields()
    fields["customFields"].append(_sprint_field(*names, field_name=field_name))
    return fields


def test_get_item_reads_the_sprint_from_a_single_sprints_value(provider, fake):
    fake.seed_issue("TEST-1", **_fields_with_sprints("TESTPROJ Sprint 1"))

    assert provider.get_item("TEST-1").fields.sprint == "TESTPROJ Sprint 1"


def test_get_item_without_a_sprints_field_has_no_sprint(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields())

    assert provider.get_item("TEST-1").fields.sprint is None


def test_get_item_with_an_empty_sprints_field_has_no_sprint(provider, fake):
    fake.seed_issue("TEST-1", **_fields_with_sprints())

    assert provider.get_item("TEST-1").fields.sprint is None


def test_get_item_refuses_more_than_one_sprints_value_loudly(provider, fake):
    fake.seed_issue("TEST-1", **_fields_with_sprints("TESTPROJ Sprint 1", "TESTPROJ Sprint 2"))

    with pytest.raises(WorkItemValidationError, match="sprint") as exc_info:
        provider.get_item("TEST-1")

    assert "TEST-1" in str(exc_info.value)
    assert "TESTPROJ Sprint 2" in str(exc_info.value)


def test_the_sprint_field_name_comes_from_the_config(fake, tmp_path):
    fake.custom_field_ids["Iterations"] = "pcf-iterations"
    fake.bundle_values["Iterations"] = [{"name": "TESTPROJ Sprint 1"}]
    custom = YouTrackWorkItemProvider(
        tmp_path, make_config(sprint_field="Iterations"), token=fake.token, request_json=fake
    )
    fake.seed_issue("TEST-1", **_fields_with_sprints("TESTPROJ Sprint 1", field_name="Iterations"))
    fake.seed_issue(
        "TEST-2", **_fields_with_sprints("TESTPROJ Sprint 1", "TESTPROJ Sprint 2")
    )  # default field: ignored

    assert custom.get_item("TEST-1").fields.sprint == "TESTPROJ Sprint 1"
    assert custom.get_item("TEST-2").fields.sprint is None
    assert [s.name for s in custom.list_sprints()] == ["TESTPROJ Sprint 1"]


def test_list_items_filters_by_sprint(provider, fake):
    fake.seed_issue("TEST-1", **_fields_with_sprints("TESTPROJ Sprint 1"))
    fake.seed_issue("TEST-2", **_fields_with_sprints("TESTPROJ Sprint 2"))
    fake.seed_issue("TEST-3", **_basic_fields())

    items = provider.list_items(sprint="TESTPROJ Sprint 1")

    assert [i.fields.id for i in items] == ["TEST-1"]


def test_list_sprints_reads_the_sprints_bundle(provider, fake):
    fake.bundle_values["Sprints"] = [{"name": "TESTPROJ Sprint 1"}, {"name": "TESTPROJ Sprint 2"}]

    assert [s.name for s in provider.list_sprints()] == ["TESTPROJ Sprint 1", "TESTPROJ Sprint 2"]


def test_list_sprints_reports_a_missing_sprint_field_as_the_projects_own_gap(provider, fake):
    del fake.custom_field_ids["Sprints"]

    with pytest.raises(WorkItemError, match="Sprints"):
        provider.list_sprints()


def test_create_sprint_adds_a_bundle_value(provider, fake):
    sprint = provider.create_sprint("TESTPROJ Sprint 1")

    assert sprint.name == "TESTPROJ Sprint 1"
    assert fake.bundle_values["Sprints"] == [{"name": "TESTPROJ Sprint 1"}]
    assert fake.bundle_values["Fix versions"] == []


def test_create_sprint_rejects_a_duplicate_name(provider, fake):
    fake.bundle_values["Sprints"] = [{"name": "TESTPROJ Sprint 1"}]

    with pytest.raises(WorkItemValidationError, match="already exists"):
        provider.create_sprint("TESTPROJ Sprint 1")


def test_sprint_key_is_the_projects_short_name(provider):
    assert provider.sprint_key() == "TESTPROJ"


def test_create_item_writes_the_sprint_into_the_sprints_field(provider, fake):
    fake.bundle_values["Sprints"] = [{"name": "TESTPROJ Sprint 1"}]

    item = provider.create_item(title="X", type="story", priority="medium", sprint="TESTPROJ Sprint 1")

    assert item.fields.sprint == "TESTPROJ Sprint 1"


def test_create_item_rejects_an_unknown_sprint(provider):
    with pytest.raises(WorkItemValidationError, match="unknown sprint"):
        provider.create_item(title="X", type="story", priority="medium", sprint="TESTPROJ Sprint 9")


def test_update_item_sets_and_clears_the_sprint(provider, fake):
    fake.bundle_values["Sprints"] = [{"name": "TESTPROJ Sprint 1"}]
    created = provider.create_item(title="X", type="story", priority="medium")

    assigned = provider.update_item(created.fields.id, sprint="TESTPROJ Sprint 1")
    cleared = provider.update_item(created.fields.id, sprint=None)

    assert assigned.fields.sprint == "TESTPROJ Sprint 1"
    assert cleared.fields.sprint is None


def test_update_item_sends_only_the_sprints_field_for_a_sprint_change(provider, fake):
    fake.bundle_values["Sprints"] = [{"name": "TESTPROJ Sprint 1"}]
    created = provider.create_item(title="X", type="story", priority="medium")
    fake.issue_update_bodies.clear()

    provider.update_item(created.fields.id, sprint="TESTPROJ Sprint 1")

    _, sent_body = fake.issue_update_bodies[0]
    assert [cf["name"] for cf in sent_body["customFields"]] == ["Sprints"]


def test_update_item_replaces_the_sprint_instead_of_adding_a_second_one(provider, fake):
    fake.bundle_values["Sprints"] = [{"name": "TESTPROJ Sprint 1"}, {"name": "TESTPROJ Sprint 2"}]
    created = provider.create_item(title="X", type="story", priority="medium", sprint="TESTPROJ Sprint 1")

    provider.update_item(created.fields.id, sprint="TESTPROJ Sprint 2")

    sprint_field = next(cf for cf in fake.issues[created.fields.id]["customFields"] if cf["name"] == "Sprints")
    assert sprint_field["value"] == [{"name": "TESTPROJ Sprint 2"}]


def test_update_item_rejects_an_unknown_sprint(provider):
    created = provider.create_item(title="X", type="story", priority="medium")

    with pytest.raises(WorkItemValidationError, match="unknown sprint"):
        provider.update_item(created.fields.id, sprint="TESTPROJ Sprint 9")


# -- create_next_sprint ---------------------------------------------------------


def _stale_once(provider, monkeypatch):
    """Make the provider's first `list_sprints()` return an empty (stale) list."""
    real = provider.list_sprints
    calls = []

    def stale_first():
        calls.append(1)
        return [] if len(calls) == 1 else real()

    monkeypatch.setattr(provider, "list_sprints", stale_first)


def test_create_next_sprint_names_it_after_the_projects_short_name(provider, fake):
    fake.bundle_values["Sprints"] = [{"name": "TESTPROJ Sprint 2"}]

    sprint = provider.create_next_sprint()

    assert sprint.name == "TESTPROJ Sprint 3"
    assert [v["name"] for v in fake.bundle_values["Sprints"]] == ["TESTPROJ Sprint 2", "TESTPROJ Sprint 3"]


def test_create_next_sprint_recomputes_once_when_the_tracker_rejects_a_duplicate_name(provider, fake, monkeypatch):
    fake.bundle_values["Sprints"] = [{"name": "TESTPROJ Sprint 1"}]
    _stale_once(provider, monkeypatch)

    sprint = provider.create_next_sprint()

    assert sprint.name == "TESTPROJ Sprint 2"
    assert [v["name"] for v in fake.bundle_values["Sprints"]] == ["TESTPROJ Sprint 1", "TESTPROJ Sprint 2"]


def test_create_next_sprint_fails_loudly_when_a_tracker_accepts_a_duplicate(provider, fake, monkeypatch):
    fake.accept_duplicate_bundle_values = True
    fake.bundle_values["Sprints"] = [{"name": "TESTPROJ Sprint 1"}]
    _stale_once(provider, monkeypatch)

    with pytest.raises(WorkItemError, match="duplicate"):
        provider.create_next_sprint()


def test_create_next_sprint_does_not_retry_a_failure_that_is_not_a_name_clash(provider, fake, monkeypatch):
    posts = []

    def failing_request(url, *, token, method="GET", body=None, timeout=10):
        if method == "POST":
            posts.append(body)
            raise TransportError("POST: HTTP 500")
        return fake(url, token=token, method=method, body=body, timeout=timeout)

    failing = YouTrackWorkItemProvider(
        provider._project_root, make_config(), token=fake.token, request_json=failing_request
    )

    with pytest.raises(WorkItemError, match="500"):
        failing.create_next_sprint()

    assert len(posts) == 1


def test_list_items_reflects_a_sprint_change_made_through_the_same_provider(provider, fake):
    fake.bundle_values["Sprints"] = [{"name": "TESTPROJ Sprint 1"}]
    created = provider.create_item(title="X", type="story", priority="medium")
    assert provider.list_items(sprint="TESTPROJ Sprint 1") == []

    provider.update_item(created.fields.id, sprint="TESTPROJ Sprint 1")

    assert [i.fields.id for i in provider.list_items(sprint="TESTPROJ Sprint 1")] == [created.fields.id]


def test_list_sprints_reflects_a_sprint_created_through_the_same_provider(provider, fake):
    assert provider.list_sprints() == []

    provider.create_sprint("TESTPROJ Sprint 1")

    assert [s.name for s in provider.list_sprints()] == ["TESTPROJ Sprint 1"]


# -- sprint field shape ------------------------------------------------------------


@pytest.mark.parametrize("value", [{"name": "TESTPROJ Sprint 1"}, "TESTPROJ Sprint 1"])
def test_get_item_refuses_a_sprint_field_that_is_not_a_multi_version_list(provider, fake, value):
    fields = _basic_fields()
    fields["customFields"].append({"name": "Sprints", "$type": "SingleVersionIssueCustomField", "value": value})
    fake.seed_issue("TEST-1", **fields)

    with pytest.raises(WorkItemValidationError, match="Sprints") as exc_info:
        provider.get_item("TEST-1")

    assert "multi-version" in str(exc_info.value)


# -- assignee -------------------------------------------------------------


def _assignee_field(login):
    value = {"login": login, "name": "Some Person"} if login is not None else None
    return {"name": "Assignee", "$type": "SingleUserIssueCustomField", "value": value}


def test_get_item_reads_the_assignee_login(provider, fake):
    fields = _basic_fields()
    fields["customFields"].append(_assignee_field("jdoe"))
    fake.seed_issue("TEST-1", **fields)

    assert provider.get_item("TEST-1").assignee == "jdoe"


def test_get_item_has_no_assignee_for_an_empty_or_missing_field(provider, fake):
    with_empty = _basic_fields()
    with_empty["customFields"].append(_assignee_field(None))
    fake.seed_issue("TEST-1", **with_empty)
    fake.seed_issue("TEST-2", **_basic_fields())

    assert provider.get_item("TEST-1").assignee is None
    assert provider.get_item("TEST-2").assignee is None


def test_set_assignee_writes_only_the_assignee_field(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields())

    provider.set_assignee("TEST-1", "jdoe")

    assert fake.issue_update_bodies == [
        (
            "TEST-1",
            {"customFields": [{"name": "Assignee", "$type": "SingleUserIssueCustomField", "value": {"login": "jdoe"}}]},
        )
    ]
    assert provider.get_item("TEST-1").assignee == "jdoe"


def test_set_assignee_none_clears_the_assignee(provider, fake):
    fields = _basic_fields()
    fields["customFields"].append(_assignee_field("jdoe"))
    fake.seed_issue("TEST-1", **fields)

    provider.set_assignee("TEST-1", None)

    assert provider.get_item("TEST-1").assignee is None


def test_set_assignee_names_the_login_and_the_item_when_the_tracker_rejects_it(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields())
    fake.known_logins = {"someone-else"}

    with pytest.raises(WorkItemError) as excinfo:
        provider.set_assignee("TEST-1", "jdoe")

    assert "'jdoe'" in str(excinfo.value)
    assert "TEST-1" in str(excinfo.value)
    assert "Unknown user" in str(excinfo.value)


def test_set_assignee_rejects_a_malformed_item_id_before_any_request(provider, fake):
    with pytest.raises(WorkItemValidationError):
        provider.set_assignee("TEST-1/../x", "jdoe")

    assert fake.seen_urls == []


def test_acting_login_is_the_login_of_the_credentials_entry(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(tmp_path / "cfg"))
    upsert_credential("tracker-1", CredentialEntry(token_env="X", login="jdoe", base_url="https://youtrack.invalid"))
    provider = YouTrackWorkItemProvider(tmp_path / "project", make_config(), token=fake.token, request_json=fake)

    assert provider.acting_login() == "jdoe"
    assert provider.missing_login_hint() is None


def test_acting_login_is_none_and_the_hint_says_where_to_add_it_without_a_login(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(tmp_path / "cfg"))
    upsert_credential("tracker-1", CredentialEntry(token_env="X", base_url="https://youtrack.invalid"))
    provider = YouTrackWorkItemProvider(tmp_path / "project", make_config(), token=fake.token, request_json=fake)

    assert provider.acting_login() is None
    hint = provider.missing_login_hint()
    assert "login:" in hint
    assert "instance 'tracker-1'" in hint
    assert "youtrack.invalid" not in hint
    assert str(tmp_path / "cfg" / "credentials.yml") in hint


def test_acting_login_reports_a_broken_credentials_file_as_a_work_item_error(fake, tmp_path, monkeypatch):
    cfg = tmp_path / "cfg"
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(cfg))
    cfg.mkdir(mode=0o700)
    (cfg / "credentials.yml").write_text("credentials:\n  x: [unterminated\n", encoding="utf-8")
    (cfg / "credentials.yml").chmod(0o600)
    provider = YouTrackWorkItemProvider(tmp_path / "project", make_config(), token=fake.token, request_json=fake)

    with pytest.raises(WorkItemError):
        provider.acting_login()


def _multi_user_assignee_fields():
    fields = _basic_fields()
    fields["customFields"].append(
        {"name": "Assignee", "$type": "MultiUserIssueCustomField", "value": [{"login": "a"}, {"login": "b"}]}
    )
    return fields


def test_get_item_reads_an_assignee_that_is_not_a_single_user_as_unassigned(provider, fake):
    fake.seed_issue("TEST-1", **_multi_user_assignee_fields())

    assert provider.get_item("TEST-1").assignee is None


def test_list_items_keeps_working_with_an_assignee_that_is_not_a_single_user(provider, fake):
    fake.seed_issue("TEST-1", **_multi_user_assignee_fields())
    fake.seed_issue("TEST-2", **_basic_fields())

    assert [item.fields.id for item in provider.list_items()] == ["TEST-1", "TEST-2"]


def test_get_item_caps_an_overlong_assignee_login(provider, fake):
    fields = _basic_fields()
    fields["customFields"].append(_assignee_field("x" * 150))
    fake.seed_issue("TEST-1", **fields)

    assert provider.get_item("TEST-1").assignee == "x" * 100


def test_set_assignee_accepts_the_trackers_own_spelling_of_the_login(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields())
    fake.canonical_logins = {"CCPR-BOT": "ccpr-bot"}

    provider.set_assignee("TEST-1", "CCPR-BOT")

    assert provider.get_item("TEST-1").assignee == "ccpr-bot"


def test_the_assignee_cap_is_the_credentials_login_limit():
    from ccpr.engine.workitems import youtrack
    from ccpr.schema.credentials import MAX_LOGIN_LENGTH

    assert youtrack.MAX_LOGIN_LENGTH == MAX_LOGIN_LENGTH


def test_update_item_names_what_was_applied_and_the_repair_when_a_dependency_command_fails_midway(fake, tmp_path):
    for n in (1, 2, 3):
        fake.seed_issue(f"TEST-{n}", **_basic_fields())
    failing = _provider_failing_when(
        fake, tmp_path, lambda url, method, body: bool(body) and body.get("query") == "depends on TEST-3"
    )

    with pytest.raises(WorkItemError) as excinfo:
        failing.update_item("TEST-2", depends_on=["TEST-1", "TEST-3"])

    message = str(excinfo.value)
    assert "after applying depends on TEST-1" in message
    assert "ccpr item set TEST-2 --depends-on TEST-1 --depends-on TEST-3" in message


def test_a_dependency_cycle_elsewhere_in_the_project_neither_blocks_nor_hides_a_write(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields(links=[_depend_link("INWARD", "TEST-2")]))
    fake.seed_issue("TEST-2", **_basic_fields(links=[_depend_link("INWARD", "TEST-1")]))
    fake.seed_issue("TEST-3", **_basic_fields())
    fake.seed_issue("TEST-4", **_basic_fields())

    provider.update_item("TEST-4", depends_on=["TEST-3"])

    assert _depends_on_of(provider, "TEST-4") == ["TEST-3"]
    with pytest.raises(WorkItemValidationError, match="cycle"):
        provider.update_item("TEST-3", depends_on=["TEST-4"])


def test_an_unresolvable_cross_project_dependency_is_refused_and_the_message_says_why(provider, fake):
    fake.seed_issue("TEST-1", **_basic_fields(links=[_depend_link("INWARD", "OTHER-7")]))

    with pytest.raises(WorkItemValidationError, match="other projects are not supported"):
        provider.update_item("TEST-1", depends_on=["OTHER-7"])


def test_ask_on_a_youtrack_item_writes_the_question_and_the_state_in_one_update(provider, fake):
    from ccpr.engine import itemflow

    fake.bundle_values["Sprints"] = [{"name": "T Sprint 1"}]
    created = provider.create_item(
        title="X", type="story", priority="low", state="in-progress", sprint="T Sprint 1", body="Build.\n"
    )
    fake.issue_update_bodies.clear()

    result = itemflow.ask(provider, created.fields.id, "Which one?", today="2026-10-04")

    assert result.fields.state == "open"
    assert result.body == "Build.\n\n## Open Questions\n\n- 2026-10-04: Which one?\n"
    assert len(fake.issue_update_bodies) == 1
    posted = fake.issue_update_bodies[0][1]
    assert "Open Questions" in posted["description"]
    assert [cf["value"]["name"] for cf in posted["customFields"] if cf["name"] == "State"] == ["Open"]


def test_youtrack_also_refuses_ready_while_the_ticket_has_an_open_question(fake, tmp_path):
    mapped = YouTrackWorkItemProvider(
        tmp_path, make_config(state_map={**STATE_MAP, "ready": "Ready"}), token=fake.token, request_json=fake
    )
    asked = "T.\n\n## Open Questions\n\n- 2026-10-04: Which?\n"
    item = mapped.create_item(title="X", type="story", priority="low", body=asked)

    with pytest.raises(WorkItemValidationError, match="open question"):
        mapped.set_state(item.fields.id, "ready")
    with pytest.raises(WorkItemValidationError, match="open question"):
        mapped.create_item(title="Y", type="story", priority="low", state="ready", body=asked)
    answered = "T.\n\n## Answered Questions\n\n- 2026-10-04: Which? -- Answer: this\n"
    assert mapped.update_item(item.fields.id, body=answered, state="ready").fields.state == "ready"


def test_a_youtrack_project_without_a_resolved_mapping_cannot_set_the_runner_states(provider, fake, tmp_path):
    with pytest.raises(WorkItemValidationError) as excinfo:
        provider.check_states_settable(("open", "in-progress", "resolved", "done"))

    assert "resolved" in str(excinfo.value) and "work_items.youtrack.state_map" in str(excinfo.value)
    mapped = YouTrackWorkItemProvider(
        tmp_path, make_config(state_map={**STATE_MAP, "resolved": "Verified"}), token=fake.token, request_json=fake
    )
    mapped.check_states_settable(("open", "in-progress", "resolved", "done"))


def test_check_states_settable_names_every_missing_state_and_advises_waiting_for_acceptance_only_for_resolved(provider):
    with pytest.raises(WorkItemValidationError) as both:
        provider.check_states_settable(("open", "ready", "resolved"))
    with pytest.raises(WorkItemValidationError) as ready_only:
        provider.check_states_settable(("open", "ready"))

    assert "ready, resolved" in str(both.value) and "waiting for acceptance" in str(both.value)
    assert "`ready: <tracker state>`" in str(both.value) and "`resolved: <tracker state>`" in str(both.value)
    assert "ready" in str(ready_only.value) and "waiting for acceptance" not in str(ready_only.value)


# -- symbolic instance (IC-154) -----------------------------------------------


@pytest.fixture
def instance_credentials(fake, tmp_path, monkeypatch):
    """A name-keyed entry holding the fake's host and a token source for the fake's token."""
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("CCPR_TEST_INSTANCE_TOKEN", fake.token)
    upsert_credential(
        "tracker-1",
        CredentialEntry(base_url="https://youtrack.invalid", token_env="CCPR_TEST_INSTANCE_TOKEN", login="jdoe"),
    )
    return tmp_path / "project"


def test_provider_with_an_instance_sends_the_requests_to_the_locally_stored_host(fake, instance_credentials):
    provider = YouTrackWorkItemProvider(instance_credentials, make_config(), request_json=fake)

    health = provider.health_check()

    assert health.ok is True
    assert fake.seen_urls
    assert all(url.startswith("https://youtrack.invalid/api/") for url in fake.seen_urls)


def test_constructing_a_provider_with_an_instance_needs_no_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(tmp_path / "empty-cfg"))

    YouTrackWorkItemProvider(tmp_path / "project", make_config())


def test_provider_with_an_unknown_instance_reports_not_ok_naming_the_instance(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(tmp_path / "empty-cfg"))
    provider = YouTrackWorkItemProvider(tmp_path / "project", make_config(), request_json=fake)

    health = provider.health_check()

    assert health.ok is False
    assert "tracker-1" in health.detail
    assert "ccpr config write" in health.detail
    assert fake.seen_urls == []


def test_provider_refuses_a_credentials_file_with_a_url_keyed_entry_before_any_request(
    fake, instance_credentials, tmp_path
):
    credentials_file = tmp_path / "cfg" / "credentials.yml"
    credentials_file.write_text(
        credentials_file.read_text(encoding="utf-8") + "  https://youtrack.example.com:\n    token_env: X\n",
        encoding="utf-8",
    )
    provider = YouTrackWorkItemProvider(instance_credentials, make_config(), request_json=fake)

    health = provider.health_check()

    assert health.ok is False
    assert "https://youtrack.example.com" in health.detail
    assert "delete" in health.detail
    assert "ccpr config write" in health.detail
    assert fake.seen_urls == []


def test_provider_with_an_instance_refuses_plain_http_to_a_public_host_without_leaking_the_token(
    fake, tmp_path, monkeypatch
):
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("CCPR_TEST_INSTANCE_TOKEN", "super-secret-token-value")
    cfg = tmp_path / "cfg"
    cfg.mkdir(mode=0o700)
    credentials_file = cfg / "credentials.yml"
    credentials_file.write_text(
        "credentials:\n  tracker-1:\n    base_url: http://youtrack.example.invalid\n"
        "    token_env: CCPR_TEST_INSTANCE_TOKEN\n    allow_insecure_http: true\n",
        encoding="utf-8",
    )
    credentials_file.chmod(0o600)
    provider = YouTrackWorkItemProvider(tmp_path / "project", make_config(), request_json=fake)

    health = provider.health_check()

    assert health.ok is False
    assert "plain http" in health.detail
    assert "super-secret-token-value" not in health.detail
    assert fake.seen_urls == []


def test_provider_with_an_instance_refuses_a_stored_base_url_without_a_hostname(fake, tmp_path, monkeypatch):
    cfg = tmp_path / "cfg"
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(cfg))
    monkeypatch.setenv("CCPR_TEST_INSTANCE_TOKEN", fake.token)
    cfg.mkdir(mode=0o700)
    credentials_file = cfg / "credentials.yml"
    credentials_file.write_text(
        "credentials:\n  tracker-1:\n    base_url: 'https:10.0.0.5'\n    token_env: CCPR_TEST_INSTANCE_TOKEN\n",
        encoding="utf-8",
    )
    credentials_file.chmod(0o600)
    provider = YouTrackWorkItemProvider(tmp_path / "project", make_config(), request_json=fake)

    with pytest.raises(WorkItemValidationError):
        provider.bundle_value_names("Type")

    assert fake.seen_urls == []


def test_acting_login_and_the_missing_login_hint_with_an_instance(fake, instance_credentials, tmp_path):
    provider = YouTrackWorkItemProvider(instance_credentials, make_config(), request_json=fake)
    assert provider.acting_login() == "jdoe"
    assert provider.missing_login_hint() is None

    # Re-filing an entry without a login keeps the filed one, so drop it by hand.
    credentials_file = tmp_path / "cfg" / "credentials.yml"
    credentials_file.write_text(
        "credentials:\n  tracker-1:\n    base_url: https://youtrack.invalid\n    token_env: CCPR_TEST_INSTANCE_TOKEN\n",
        encoding="utf-8",
    )
    credentials_file.chmod(0o600)

    hint = provider.missing_login_hint()
    assert "tracker-1" in hint
    assert "youtrack.invalid" not in hint


def test_propose_mappings_with_an_instance_uses_the_locally_stored_host(fake, instance_credentials):
    fake.bundle_values["Type"] = [{"name": "Epic"}]
    fake.bundle_values["State"] = []
    fake.bundle_values["Priority"] = []

    proposal = propose_mappings(
        instance_credentials, make_config(type_map=None, state_map=None, priority_map=None), request_json=fake
    )

    assert proposal["type_map"] == {"epic": "Epic"}
    assert all(url.startswith("https://youtrack.invalid/api/") for url in fake.seen_urls)


def _our_tracker_bundles(fake):
    fake.bundle_values["Type"] = [{"name": n} for n in ("Bug", "Feature", "Cosmetics", "Task")]
    fake.bundle_values["State"] = [{"name": n} for n in ("Backlog", "In Progress", "Done", "Cancelled", "Parked")]
    fake.bundle_values["Priority"] = [{"name": n} for n in ("Critical", "Show-stopper", "Major", "Normal", "Minor")]


def test_propose_mappings_matches_names_ignoring_hyphen_space_underscore_and_case(fake, filed_token):
    fake.bundle_values["Type"] = []
    fake.bundle_values["State"] = [{"name": "In Progress"}, {"name": "WONT_DO"}]
    fake.bundle_values["Priority"] = []

    proposal = propose_mappings(filed_token, _unmapped_config(), request_json=fake)

    assert proposal["state_map"] == {"in-progress": "In Progress", "wont-do": "WONT_DO"}


def test_propose_mappings_places_neither_of_two_tracker_values_with_the_same_normalised_name(fake, filed_token):
    fake.bundle_values["Type"] = []
    fake.bundle_values["State"] = [{"name": "In Progress"}, {"name": "in-progress"}]
    fake.bundle_values["Priority"] = []

    proposal = propose_mappings(filed_token, _unmapped_config(), request_json=fake)

    assert "in-progress" not in proposal["state_map"]
    assert proposal["unmatched"]["state_map"] == ["In Progress", "in-progress"]


def test_propose_mappings_adds_the_default_priority_values_the_tracker_has(fake, filed_token):
    _our_tracker_bundles(fake)

    proposal = propose_mappings(filed_token, _unmapped_config(), request_json=fake)

    assert proposal["priority_map"] == {
        "critical": ["Critical", "Show-stopper"],
        "high": "Major",
        "medium": "Normal",
        "low": "Minor",
    }
    assert proposal["unmatched"]["priority_map"] == []


def test_propose_mappings_adds_the_default_state_values_the_tracker_has(fake, filed_token):
    _our_tracker_bundles(fake)

    proposal = propose_mappings(filed_token, _unmapped_config(), request_json=fake)

    assert proposal["state_map"] == {
        "open": "Backlog",
        "in-progress": "In Progress",
        "done": "Done",
        "wont-do": "Cancelled",
    }
    assert proposal["unmatched"]["state_map"] == ["Parked"]


def test_propose_mappings_adds_the_default_type_values_the_tracker_has_in_table_order(fake, filed_token):
    _our_tracker_bundles(fake)
    fake.bundle_values["Type"] = [
        {"name": n}
        for n in (
            "Performance Problem",
            "Usability Problem",
            "Exception",
            "Cosmetics",
            "Bug",
            "Feature",
            "Task",
            "Epic",
        )
    ]

    proposal = propose_mappings(filed_token, _unmapped_config(), request_json=fake)

    assert proposal["type_map"] == {
        "epic": "Epic",
        "story": "Feature",
        "bug": ["Bug", "Cosmetics", "Exception", "Usability Problem", "Performance Problem"],
        "task": "Task",
    }


def test_propose_mappings_does_not_propose_a_default_the_tracker_lacks(fake, filed_token):
    fake.bundle_values["Type"] = [{"name": "Task"}]
    fake.bundle_values["State"] = [{"name": "Done"}]
    fake.bundle_values["Priority"] = [{"name": "Normal"}]

    proposal = propose_mappings(filed_token, _unmapped_config(), request_json=fake)

    assert proposal["type_map"] == {"task": "Task"}
    assert proposal["state_map"] == {"done": "Done"}
    assert proposal["priority_map"] == {"medium": "Normal"}
    assert proposal["defaults"] == {
        "type_map": {},
        "state_map": {},
        "priority_map": {"medium": ["Normal"]},
    }


def test_propose_mappings_reports_which_entries_came_from_the_default_table(fake, filed_token):
    _our_tracker_bundles(fake)

    proposal = propose_mappings(filed_token, _unmapped_config(), request_json=fake)

    assert proposal["defaults"]["priority_map"] == {
        "critical": ["Show-stopper"],
        "high": ["Major"],
        "medium": ["Normal"],
        "low": ["Minor"],
    }
    assert proposal["defaults"]["state_map"] == {"open": ["Backlog"], "wont-do": ["Cancelled"]}
    assert proposal["defaults"]["type_map"] == {"story": ["Feature"], "bug": ["Cosmetics"]}


def test_propose_mappings_puts_the_name_match_before_the_default_value(fake, filed_token):
    fake.bundle_values["Type"] = []
    fake.bundle_values["State"] = [{"name": "Backlog"}, {"name": "Open"}]
    fake.bundle_values["Priority"] = []

    proposal = propose_mappings(filed_token, _unmapped_config(), request_json=fake)

    assert proposal["state_map"] == {"open": ["Open", "Backlog"]}


def test_propose_mappings_does_not_propose_a_default_whose_name_is_ambiguous(fake, filed_token):
    fake.bundle_values["Type"] = []
    fake.bundle_values["State"] = []
    fake.bundle_values["Priority"] = [{"name": "Major"}, {"name": "major"}]

    proposal = propose_mappings(filed_token, _unmapped_config(), request_json=fake)

    assert "high" not in proposal["priority_map"]
    assert proposal["defaults"]["priority_map"] == {}
    assert proposal["unmatched"]["priority_map"] == ["Major", "major"]


def test_propose_mappings_does_not_propose_a_non_ascii_lookalike_of_a_default_name(fake, filed_token):
    kelvin_backlog = "Bac\u212alog"  # the Kelvin sign lower-cases to "k"
    assert kelvin_backlog.lower() == "backlog"
    fake.bundle_values["Type"] = []
    fake.bundle_values["State"] = [{"name": kelvin_backlog}]
    fake.bundle_values["Priority"] = []

    proposal = propose_mappings(filed_token, _unmapped_config(), request_json=fake)

    assert "open" not in proposal["state_map"]
    assert proposal["defaults"]["state_map"] == {}
    assert proposal["unmatched"]["state_map"] == [kelvin_backlog]


def _complete_with_unplaced_values(proposed, ccpr_values):
    """The proposal plus a distinct tracker value for each ccpr value it left out."""
    return {value: proposed.get(value, f"Added by hand: {value}") for value in ccpr_values}


def test_a_proposal_with_list_entries_reads_every_tracker_value_back_and_writes_the_first(fake, filed_token, tmp_path):
    fake.bundle_values["Type"] = [
        {"name": n} for n in ("Epic", "Story", "Feature", "Bug", "Cosmetics", "Exception", "Task")
    ]
    fake.bundle_values["State"] = [{"name": n} for n in ("Backlog", "Open", "In Progress", "Done", "Cancelled")]
    fake.bundle_values["Priority"] = [{"name": n} for n in ("Critical", "Show-stopper", "Major", "Normal", "Minor")]
    proposal = propose_mappings(filed_token, _unmapped_config(), request_json=fake)
    assert isinstance(proposal["priority_map"]["critical"], list)
    assert isinstance(proposal["type_map"]["story"], list)
    assert isinstance(proposal["type_map"]["bug"], list)

    maps = {
        "type_map": _complete_with_unplaced_values(proposal["type_map"], ["epic", "story", "bug", "task"]),
        "state_map": _complete_with_unplaced_values(
            proposal["state_map"], ["open", "ready", "in-progress", "done", "wont-do"]
        ),
        "priority_map": _complete_with_unplaced_values(proposal["priority_map"], ["critical", "high", "medium", "low"]),
    }
    config = make_config(**maps)
    provider_ = YouTrackWorkItemProvider(tmp_path, config, token=fake.token, request_json=fake)
    reverse_maps = {
        "type_map": provider_._type_reverse,
        "state_map": provider_._state_reverse,
        "priority_map": provider_._priority_reverse,
    }

    for map_name, proposed in proposal.items():
        if map_name not in maps:
            continue
        for ccpr_value, tracker_values in proposed.items():
            listed = tracker_values if isinstance(tracker_values, list) else [tracker_values]
            for tracker_value in listed:
                assert reverse_maps[map_name][tracker_value] == ccpr_value
            assert provider_._map_forward(map_name, ccpr_value, maps[map_name]) == listed[0]
