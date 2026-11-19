"""An in-memory YouTrack for tests: `_FakeYouTrack` answers the REST calls the
`youtrack` provider makes (issues, links, commands, bundles, project fields) and
records what was sent. Shared by the provider's own tests and by every test that
needs a youtrack work-item provider without a network. Not collected by pytest
itself -- imported explicitly, hence the leading underscore.
"""

from urllib.parse import unquote

from ccpr.engine.workitems.http import NotFoundError, TransportError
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
            created = {"id": f"bv-{len(existing) + 1}", **body}
            existing.append(created)
            return self._respond(created, fields_param)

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
