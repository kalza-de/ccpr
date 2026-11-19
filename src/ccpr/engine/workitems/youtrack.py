"""The `youtrack` work-item provider: items are YouTrack issues, a milestone
is a Fix-version, and ccpr type/state/priority are custom fields mapped
through `YouTrackConfig.type_map`/`state_map`/`priority_map` (never guessed).

Uses stdlib `urllib` via `ccpr.engine.workitems.http` (no redirect follows
with the token attached).

Invariants against the real API:
- A child names its parent via an **INWARD** `Subtask` link; an OUTWARD one
  names its own children and must never be read as a parent
  (`_read_parent()`).
- An item names what it depends on via an **INWARD** `Depend` link
  ("depends on"); the OUTWARD one ("is required for") sits on the other
  issue and is never read (`_read_depends_on()`). Written with the
  `depends on <id>` / `remove depends on <id>` commands, like the parent.
- `/api/commands` can report success without applying, so every parent
  mutation re-reads the issue and raises `WorkItemError` on mismatch.
- Unverified live: the "subtask of"/"remove subtask of" and "depends on"/
  "remove depends on" command syntax, the INWARD direction of the `Depend`
  link and the `releaseDate` shape; see `docs/youtrack-provider-manual-check.md`.

`update_item()` is read-then-write with no remote lock (the tracker has no
compare-and-swap): concurrent writes to the same field are last-writer-wins,
by design, narrowed by sending only the changed delta.

See docs/adr/0002-work-items-and-conditional-gate-passes.md.
"""

import dataclasses
import re
import urllib.error
import urllib.request
from datetime import date, datetime, time, timezone
from urllib.parse import quote, urlsplit

from ... import credentials
from ...credentials import CredentialsError, resolve_token
from ...schema.credentials import MAX_LOGIN_LENGTH
from ...schema.loader import load_dataclass
from ...schema.workitem import OPEN_STATES, TERMINAL_STATES, Milestone, Sprint, WorkItem
from . import http as workitems_http
from .sprints import next_sprint_name
from .provider import (
    CredentialsFiling,
    CredentialsStatus,
    HealthStatus,
    Item,
    check_dependency_graph,
    check_ready_has_no_open_questions,
    same_login,
    WorkItemAuthError,
    WorkItemError,
    WorkItemUnavailableError,
    WorkItemNotFoundError,
    WorkItemProvider,
    WorkItemValidationError,
)

_FIELD_TYPE = "Type"
_FIELD_STATE = "State"
_FIELD_PRIORITY = "Priority"
_FIELD_ASSIGNEE = "Assignee"
_REQUIRED_FIELDS = (_FIELD_TYPE, _FIELD_STATE, _FIELD_PRIORITY)
_LINK_TYPE_SUBTASK = "Subtask"
_LINK_TYPE_DEPEND = "Depend"

_SOURCE_FOOTER_PREFIX = "ccpr-source: "
_SOURCE_FOOTER_SEP = "\n\n---\n"

_LIST_PAGE_SIZE = 200

_UPDATABLE_FIELDS = frozenset(
    {"title", "type", "state", "priority", "parent", "milestone", "sprint", "source", "depends_on", "body"}
)

# Every id interpolated into a URL path or /api/commands query (item_id,
# parent, project) must match this shape first, or a value like
# "PROJ/../../admin" or "X-1&muteUpdateNotifications=true" could smuggle a
# path segment or query parameter into a request carrying the token. It
# mirrors the schema check (ccpr.schema.config._PROJECT_ID_RE) but is
# re-checked here since a config may skip schema validation; quote(safe="")
# at each interpolation site is the second layer.
# `\A`/`\Z` rather than `^`/`$`: `$` also matches before a trailing "\n".
_ID_SHAPE_RE = re.compile(r"\A[A-Za-z0-9_-]+\Z")


def _validate_id_shape(kind, value):
    if not _ID_SHAPE_RE.match(value):
        raise WorkItemValidationError(
            f"{kind}: {value!r} is not a valid youtrack id (must match {_ID_SHAPE_RE.pattern})"
        )


def _epoch_millis_to_iso(release_date):
    """A Fix-version `releaseDate` (epoch milliseconds UTC, unverified live) ->
    an ISO date string.
    """
    return datetime.fromtimestamp(release_date / 1000, tz=timezone.utc).date().isoformat()


def _iso_to_epoch_millis(iso_date):
    """Reverse of `_epoch_millis_to_iso()`: midnight UTC as epoch milliseconds."""
    midnight = datetime.combine(date.fromisoformat(iso_date), time.min, tzinfo=timezone.utc)
    return int(midnight.timestamp() * 1000)


def _tracker_values(mapped_value):
    """A map entry's value as a list (a single string becomes a one-element
    list). A ccpr value may map to several tracker values (e.g. YouTrack's 5
    priorities vs ccpr's 4): all map back to it on read, writes use the first.
    """
    return mapped_value if isinstance(mapped_value, list) else [mapped_value]


def _validate_value_map(name, value_map):
    """A configured `*_map` must exist, hold non-empty lists of non-empty
    strings, and be injective (a tracker value under two ccpr values would make
    the reverse lookup on read ambiguous).

    Re-checked here because a hand-built `YouTrackConfig` can skip the schema
    loader. `isinstance(str)` rather than truthiness: a non-string or a nested
    list would otherwise slip through or raise a bare `TypeError`.
    """
    if value_map is None:
        raise WorkItemValidationError(f"{name}: required for the youtrack provider -- configure it in ccpr.config.yml")
    seen = {}
    for ccpr_value, mapped_value in value_map.items():
        tracker_values = _tracker_values(mapped_value)
        if not tracker_values:
            raise WorkItemValidationError(f"{name}.{ccpr_value}: must be a non-empty list of tracker values")
        for tracker_value in tracker_values:
            if not isinstance(tracker_value, str) or not tracker_value:
                raise WorkItemValidationError(
                    f"{name}.{ccpr_value}: tracker value entries must be non-empty strings, got {tracker_value!r}"
                )
            if tracker_value in seen:
                raise WorkItemValidationError(
                    f"{name}: {seen[tracker_value]!r} and {ccpr_value!r} both map to {tracker_value!r} -- "
                    "a tracker value read back would be ambiguous"
                )
            seen[tracker_value] = ccpr_value


def _build_reverse_map(value_map):
    """`{tracker_value: ccpr_value}` for every tracker value in `value_map`
    (injective, see `_validate_value_map()`).
    """
    reverse = {}
    for ccpr_value, mapped_value in value_map.items():
        for tracker_value in _tracker_values(mapped_value):
            reverse[tracker_value] = ccpr_value
    return reverse


def _rebound_from(youtrack, new_base_url, project_root):
    """The host an existing instance entry is bound to when this write binds it to
    another one, else `None` (a new entry, or the same host).
    """
    try:
        filed = credentials.filed_instance_base_url(youtrack.instance, project_root=project_root)
    except CredentialsError:
        return None
    if filed is None:
        return None
    try:
        same = credentials.normalize_base_url(filed) == credentials.normalize_base_url(new_base_url)
    except ValueError:
        same = filed == new_base_url
    return None if same else filed


def _filed_login(youtrack, project_root):
    """The login already filed for the tracker, which a write without one keeps; `None` if there is none."""
    try:
        return credentials.resolve_login(youtrack.instance, project_root=project_root)
    except CredentialsError:
        return None


def _unexpected_shape(what):
    return WorkItemError(f"unexpected response from the youtrack tracker: {what} do not have the expected shape")


def _expect_list(value, what):
    """`value` as a list (`None` is an empty one); anything else is a tracker
    answering with an unexpected shape.
    """
    if value is None:
        return []
    if not isinstance(value, list):
        raise _unexpected_shape(what)
    return value


def _validate_hostname(base_url):
    # The schema's https check only looks at the scheme: "https:10.0.0.5"
    # has no hostname (urlsplit() parses it as a path) yet would resolve a
    # token and send it nowhere sensible. Refused here independently.
    try:
        has_hostname = bool(urlsplit(base_url).hostname)
    except ValueError:
        has_hostname = False
    if not has_hostname:
        raise WorkItemValidationError(f"base_url: {base_url!r} has no parseable hostname")


# The address a client built with the `token=` test seam talks to: no
# credentials entry is read there, so no real host is involved.
_TEST_SEAM_BASE_URL = "https://tracker.example.com"


class _YouTrackClient:
    """What reaching the tracker needs: the validated project/base_url, the
    token resolved through `ccpr.credentials` (never passed in by a caller
    outside tests) and the request layer. Shared by the provider and by
    `propose_mappings()`, which runs before a complete mapping exists.
    """

    def __init__(self, project_root, config, *, token=None, request_json=None):
        """`token`/`request_json` are test seams. The token is otherwise resolved
        lazily via `ccpr.credentials.resolve_token()`: constructing a client
        needs no credentials, only a request does.
        """
        _validate_id_shape("project", config.project)

        self._project_root = project_root
        self._config = config
        self._token_override = token
        self._request_json = request_json if request_json is not None else workitems_http.request_json

    # -- token / transport -------------------------------------------

    def _resolve_endpoint(self):
        """`(base_url, token)`. The base_url is the one the local credentials entry
        of the configured instance stores, checked in the same lookup that
        clears the token for it, so the two cannot come from different reads.
        The `token=` test seam answers with `_TEST_SEAM_BASE_URL` instead.
        """
        if self._token_override is not None:
            return _TEST_SEAM_BASE_URL, self._token_override
        # resolve_token() raises CredentialsError for a base_url it refuses
        # to send a token over; fold it into WorkItemError like every other
        # resolution/transport failure. Its message never holds the token.
        try:
            resolved, error = resolve_token(self._config.instance, project_root=self._project_root)
        except CredentialsError as exc:
            raise WorkItemError(f"could not resolve a youtrack token: {exc}") from exc
        if error is not None:
            raise WorkItemError(f"could not resolve a youtrack token: {error}")
        _validate_hostname(resolved.base_url)
        return resolved.base_url, resolved.value

    def _request(self, path, *, method="GET", body=None):
        base_url, token = self._resolve_endpoint()
        url = base_url.rstrip("/") + "/api" + path
        try:
            return self._request_json(url, token=token, method=method, body=body)
        except workitems_http.NotFoundError as exc:
            raise WorkItemNotFoundError(str(exc)) from exc
        except workitems_http.AuthError as exc:
            raise WorkItemAuthError(f"the youtrack tracker is not reachable/usable: {exc}", reason=str(exc)) from exc
        except workitems_http.TransportError as exc:
            raise WorkItemUnavailableError(
                f"the youtrack tracker is not reachable/usable: {exc}", reason=str(exc)
            ) from exc

    def _project_custom_fields(self):
        """`[(id, field name), ...]` of the project's custom fields, one request."""
        project = quote(self._config.project, safe="")
        entries = self._request(f"/admin/projects/{project}/customFields?fields=id,field(name)")
        listing = "the project's custom field listing"
        try:
            return [(entry["id"], entry["field"]["name"]) for entry in _expect_list(entries, listing)]
        except (KeyError, TypeError):
            raise _unexpected_shape(listing) from None

    def _find_project_custom_field_id(self, field_name, *, config_key=None):
        for field_id, name in self._project_custom_fields():
            if name == field_name:
                return field_id
        # The project is right (the request succeeded); the field is what's
        # missing in the tracker.
        if config_key is not None:
            hint = f"add it to this project in youtrack, or set {config_key} in ccpr.config.yml"
        else:
            hint = f"add a {field_name!r} field to this project in youtrack"
        raise WorkItemError(
            f"youtrack project {self._config.project!r} has no custom field named {field_name!r} -- {hint}"
        )

    def missing_project_fields(self):
        """`(required, optional)`: the required field names (`Type`, `State`,
        `Priority`) and the `(field name, config key)` pairs of the milestone
        and sprint fields that the project lacks. One listing request; raises
        `WorkItemError` like any other request.
        """
        present = {name for _, name in self._project_custom_fields()}
        required = [name for name in _REQUIRED_FIELDS if name not in present]
        optional = [
            (name, key)
            for name, key in (
                (self._config.milestone_field, "milestone_field"),
                (self._config.sprint_field, "sprint_field"),
            )
            if name not in present
        ]
        return required, optional

    def _bundle_values_path(self, field_name, *, config_key=None):
        pcf_id = self._find_project_custom_field_id(field_name, config_key=config_key)
        project = quote(self._config.project, safe="")
        return f"/admin/projects/{project}/customFields/{quote(str(pcf_id), safe='')}/bundle/values"

    def bundle_value_names(self, field_name, *, config_key=None):
        values = self._request(f"{self._bundle_values_path(field_name, config_key=config_key)}?fields=name")
        try:
            names = [v["name"] for v in _expect_list(values, f"the {field_name!r} bundle values")]
        except (KeyError, TypeError):
            raise _unexpected_shape(f"the {field_name!r} bundle values") from None
        if not all(isinstance(name, str) for name in names):
            raise _unexpected_shape(f"the {field_name!r} bundle values")
        return names


class YouTrackWorkItemProvider(_YouTrackClient, WorkItemProvider):
    name = "youtrack"

    def __init__(self, project_root, config, *, token=None, request_json=None, login=None):
        """`token`/`request_json`/`login` are test seams. The token is otherwise resolved
        lazily via `ccpr.credentials.resolve_token()` (constructing a provider must
        not need credentials, so `health_check()` can report instead of raise), the
        login via `ccpr.credentials.resolve_login()`.
        """
        _validate_value_map("type_map", config.type_map)
        _validate_value_map("state_map", config.state_map)
        _validate_value_map("priority_map", config.priority_map)
        super().__init__(project_root, config, token=token, request_json=request_json)
        self._login_override = login

        self._type_reverse = _build_reverse_map(config.type_map)
        self._state_reverse = _build_reverse_map(config.state_map)
        self._priority_reverse = _build_reverse_map(config.priority_map)
        # Lazily resolved (network call), once per instance.
        self._project_ids_cache = None
        # Safe for the instance's lifetime: one provider per CLI command.
        # Dropped centrally by _request() before every non-GET.
        self._all_issues_cache = None

    @classmethod
    def from_config(cls, project_root, work_items_config, *, project_key=None):
        if work_items_config.youtrack is None:
            raise WorkItemValidationError("work_items.youtrack: required when provider is 'youtrack'")
        return cls(project_root, work_items_config.youtrack)

    @classmethod
    def credentials_status(cls, project_root, work_items_config):
        """Never reveals the token. A broken credentials file (or a credentials
        dir inside `project_root`) is its own state, not "missing": telling the
        user to re-run setup for a setup that exists would mislead.
        """
        youtrack = work_items_config.youtrack
        if youtrack is None:
            return None
        try:
            exists, source = credentials.has_credential(youtrack.instance, project_root=project_root)
        except CredentialsError as exc:
            return CredentialsStatus("error", str(exc), youtrack.label, "youtrack")
        if exists:
            return CredentialsStatus("found", source, youtrack.label, "youtrack")
        return CredentialsStatus("missing", None, youtrack.label, "youtrack")

    @classmethod
    def insecure_http_warning(cls, project_root, work_items_config, *, entry=None, target=None):
        if work_items_config.youtrack is None:
            return None
        instance = work_items_config.youtrack.instance
        if entry is not None:
            return credentials.entry_insecure_http_warning(instance, entry, target)
        return credentials.insecure_http_warning(instance, project_root=project_root)

    takes_credentials = True

    @classmethod
    def sprint_discard_notes(cls, base, branch, *, worktree):
        return ["with the youtrack provider these items stay done in the tracker; cleaning them up there is up to you"]

    @classmethod
    def self_test_checks(cls, project_root, work_items_config):
        youtrack = work_items_config.youtrack
        try:
            resolved, token_error = credentials.resolve_token(youtrack.instance, project_root=project_root)
        except CredentialsError as exc:
            # resolve_token() raises for plain http to a non-loopback host without
            # the allow_insecure_http opt-in; report it as an ordinary failing check.
            return [("workitems-youtrack-token", "fail", str(exc))]
        if token_error is not None:
            return [("workitems-youtrack-token", "fail", token_error)]

        # The transparency line is a check (not a bare print) so it goes through
        # the same rendering as every other check, including `--json`; its position
        # ahead of "...-reachable" means "before the live request".
        checks = [
            (
                "workitems-youtrack-checking",
                "info",
                f"checking {youtrack.label} ({resolved.base_url}) with {resolved.source_description}",
            ),
            ("workitems-youtrack-token", "ok", "youtrack token resolved"),
        ]
        reachable = _check_reachable(youtrack.label, resolved.base_url, resolved.value)
        checks.append(reachable)
        if reachable[1] == "ok":
            checks.append(_check_fields(youtrack, project_root))
        return checks

    @classmethod
    def check_credentials_writable(cls, project_root):
        _, error = credentials.load_credentials_file(project_root=project_root)
        if error is not None:
            raise WorkItemValidationError(error)

    @classmethod
    def file_credentials(cls, project_root, work_items_config, entry, *, dry_run):
        youtrack = work_items_config.youtrack
        path = credentials.credentials_path()
        filing = CredentialsFiling(
            path=path,
            source=credentials.describe_credential_source(entry),
            instance=youtrack.instance,
            base_url=entry.base_url,
            login=entry.login or _filed_login(youtrack, project_root),
            previous_base_url=_rebound_from(youtrack, entry.base_url, project_root),
            written=False,
        )
        if dry_run:
            return filing
        try:
            written_path = credentials.upsert_credential(youtrack.instance, entry, project_root=project_root)
        except CredentialsError as exc:
            raise WorkItemError(str(exc)) from exc
        return dataclasses.replace(filing, path=written_path, written=True)

    @classmethod
    def propose_mappings(cls, project_root, work_items_config):
        return propose_mappings(project_root, work_items_config.youtrack)

    def check_states_settable(self, states):
        missing = [state for state in states if state not in (self._config.state_map or {})]
        if not missing:
            return
        advice = "add " + ", ".join(f"`{state}: <tracker state>`" for state in missing)
        message = f"state_map has no entry for {', '.join(missing)} -- {advice} to work_items.youtrack.state_map in ccpr.config.yml"
        if "resolved" in missing:
            message += "; map resolved to a non-terminal 'waiting for acceptance' state, not one that closes the issue"
        raise WorkItemValidationError(message)

    # -- login ---------------------------------------------------------

    def acting_login(self):
        if self._login_override is not None:
            return self._login_override
        try:
            return credentials.resolve_login(self._config.instance, project_root=self._project_root) or None
        except CredentialsError as exc:
            raise WorkItemError(f"could not read the youtrack login: {exc}") from exc

    def missing_login_hint(self):
        if self.acting_login() is not None:
            return None
        return (
            f"no login is set for {self._config.label}, so work items are not assigned to you -- "
            f"add `login: <your youtrack login>` to that entry in {credentials.credentials_path()}"
        )

    def _request(self, path, *, method="GET", body=None):
        # Every non-GET this provider sends is a write. Invalidating here,
        # before the request, covers every write method and also a write
        # that fails partway.
        if method != "GET":
            self._all_issues_cache = None
        return super()._request(path, method=method, body=body)

    # -- parsing -------------------------------------------------------

    def _custom_field(self, raw, name):
        for field in raw["customFields"]:
            if field["name"] == name:
                return field["value"]
        return None

    def _mapped_field(self, raw, name, reverse_map, ccpr_field):
        value = self._custom_field(raw, name)
        tracker_value = value["name"] if value is not None else None
        if tracker_value not in reverse_map:
            raise WorkItemValidationError(
                f"{ccpr_field}: {raw.get('idReadable', '?')!r} has no ccpr mapping for tracker "
                f"{name} value {tracker_value!r} -- add it to {ccpr_field}_map in ccpr.config.yml"
            )
        return reverse_map[tracker_value]

    def _read_milestone(self, raw):
        versions = self._custom_field(raw, self._config.milestone_field) or []
        if len(versions) > 1:
            # `!r`: a Fix-version name is tracker-controlled free text and must
            # not reach a terminal unescaped.
            names = ", ".join(repr(v["name"]) for v in versions)
            raise WorkItemValidationError(
                f"milestone: {raw.get('idReadable', '?')!r} has more than one value in {self._config.milestone_field!r} ({names})"
            )
        return versions[0]["name"] if versions else None

    def _read_sprint(self, raw):
        """The item's single sprint: the one value of the configured sprint field.
        More than one is ambiguous and refused (as for Fix versions); ccpr only
        ever writes one.
        """
        values = self._custom_field(raw, self._config.sprint_field) or []
        if not isinstance(values, list):
            raise WorkItemValidationError(
                f"sprint: field {self._config.sprint_field!r} of {raw.get('idReadable', '?')!r} is not a "
                "multi-version field -- sprint_field must name a version[*] custom field"
            )
        if len(values) > 1:
            names = ", ".join(repr(v["name"]) for v in values)
            raise WorkItemValidationError(
                f"sprint: {raw.get('idReadable', '?')!r} has more than one value in "
                f"{self._config.sprint_field!r} ({names}) -- ccpr supports exactly one sprint per item"
            )
        return values[0]["name"] if values else None

    def _read_assignee(self, raw):
        """The assignee's login (capped: it is tracker-controlled text). `None` for an
        empty field and for any shape but a single user (e.g. a multi-user field):
        such a project must stay readable, it just never shows an assignee.
        """
        value = self._custom_field(raw, _FIELD_ASSIGNEE)
        login = value.get("login") if isinstance(value, dict) else None
        return login[:MAX_LOGIN_LENGTH] if isinstance(login, str) else None

    def _read_parent(self, raw):
        """The id of the issue this one is a subtask of: the first **INWARD**
        `Subtask` link. An OUTWARD one names a child and is ignored.
        """
        for link in raw.get("links", []):
            if link.get("linkType", {}).get("name") == _LINK_TYPE_SUBTASK and link.get("direction") == "INWARD":
                issues = link.get("issues") or []
                if issues:
                    return issues[0]["idReadable"]
        return None

    def _read_depends_on(self, raw):
        """The ids this issue depends on: every issue of its **INWARD** `Depend`
        links. The OUTWARD one names an issue that needs this one and is ignored.
        """
        depends_on = []
        for link in raw.get("links", []):
            if link.get("linkType", {}).get("name") == _LINK_TYPE_DEPEND and link.get("direction") == "INWARD":
                depends_on.extend(issue["idReadable"] for issue in link.get("issues") or [])
        return depends_on

    def _split_source_footer(self, description):
        """`(body, source)`: `description` minus a trailing `ccpr-source: <value>`
        footer written by `_render_description()`, plus that value; else
        `(description, None)`.

        The description is editable by anyone in the tracker, so `source` is
        provenance only, never a basis for access or business decisions. Known
        limitation: a body that itself ends with the footer shape is
        indistinguishable from a real footer.
        """
        marker = description.rfind(_SOURCE_FOOTER_SEP)
        if marker == -1:
            return description, None
        tail = description[marker + len(_SOURCE_FOOTER_SEP) :]
        if not tail.startswith(_SOURCE_FOOTER_PREFIX):
            return description, None
        source = tail[len(_SOURCE_FOOTER_PREFIX) :].strip()
        return description[:marker], source or None

    def _render_description(self, body, source):
        if source is None:
            return body
        return f"{body}{_SOURCE_FOOTER_SEP}{_SOURCE_FOOTER_PREFIX}{source}"

    def _parse_issue(self, raw):
        if not raw:
            # An empty 2xx must be a clean WorkItemError, not a TypeError below.
            raise WorkItemError("youtrack returned an empty response where an issue was expected")
        item_type = self._mapped_field(raw, _FIELD_TYPE, self._type_reverse, "type")
        state = self._mapped_field(raw, _FIELD_STATE, self._state_reverse, "state")
        priority = self._mapped_field(raw, _FIELD_PRIORITY, self._priority_reverse, "priority")
        milestone = self._read_milestone(raw)
        sprint = self._read_sprint(raw)
        parent = self._read_parent(raw)
        depends_on = self._read_depends_on(raw)
        body, source = self._split_source_footer(raw.get("description") or "")

        # A map may name a ccpr key that isn't a valid WorkItem value (typo);
        # load_dataclass() rejects it as the files provider does.
        data = {
            "id": raw["idReadable"],
            "title": raw["summary"],
            "type": item_type,
            "state": state,
            "priority": priority,
        }
        if parent is not None:
            data["parent"] = parent
        if milestone is not None:
            data["milestone"] = milestone
        if sprint is not None:
            data["sprint"] = sprint
        if source is not None:
            data["source"] = source
        if depends_on:
            data["depends_on"] = depends_on
        instance, issues = load_dataclass(data, WorkItem)
        if issues:
            raise WorkItemValidationError("; ".join(f"{i.field_path}: {i.reason}" for i in issues))
        return Item(fields=instance, body=body, assignee=self._read_assignee(raw))

    # -- items ------------------------------------------------------

    def get_item(self, item_id):
        _validate_id_shape("item_id", item_id)
        raw = self._request(f"/issues/{quote(item_id, safe='')}?fields={self._ISSUE_FIELDS}")
        return self._parse_issue(raw)

    _ISSUE_FIELDS = (
        "idReadable,summary,description,customFields(name,$type,value(name,login)),"
        "links(direction,linkType(name),issues(idReadable))"
    )

    def _resolve_project_ids(self):
        """`(internal_id, short_name)` of the configured project, resolved once and
        cached. `config.project` may hold either form and
        `GET /admin/projects/{x}` returns both for either.

        The two forms are not interchangeable: the `/api/issues` search query
        `project: <x>` accepts only the short name (else HTTP 400), while
        `POST /issues` `project: {id: <x>}` accepts only the internal id.
        """
        if self._project_ids_cache is None:
            entry = self._request(f"/admin/projects/{quote(self._config.project, safe='')}?fields=id,shortName")
            internal_id = entry.get("id") if entry else None
            short_name = entry.get("shortName") if entry else None
            if not internal_id or not short_name:
                raise WorkItemError(f"could not resolve an id/shortName for youtrack project {self._config.project!r}")
            # Both are interpolated into a query and a payload: check the id
            # shape rather than trust the tracker's response.
            _validate_id_shape("id", internal_id)
            _validate_id_shape("shortName", short_name)
            self._project_ids_cache = (internal_id, short_name)
        return self._project_ids_cache

    def _fetch_all_issues(self):
        """Every issue in the project, loaded client-side and filtered in Python
        (like the `files` provider; no search-query syntax needed for filters).

        Cached on the instance (one provider per CLI command); `_request()` drops
        the cache before any non-GET.
        """
        if self._all_issues_cache is not None:
            return self._all_issues_cache
        query = quote(f"project: {self._resolve_project_ids()[1]}", safe="")
        issues = []
        skip = 0
        while True:
            page = self._request(
                f"/issues?query={query}&fields={self._ISSUE_FIELDS}&$top={_LIST_PAGE_SIZE}&$skip={skip}"
            )
            page = page or []
            issues.extend(page)
            if len(page) < _LIST_PAGE_SIZE:
                break
            skip += _LIST_PAGE_SIZE
        self._all_issues_cache = issues
        return issues

    def list_items(self, *, epic=None, milestone=None, state=None, sprint=None):
        items = []
        for raw in self._fetch_all_issues():
            item = self._parse_issue(raw)
            if epic is not None and item.fields.parent != epic:
                continue
            if milestone is not None and item.fields.milestone != milestone:
                continue
            if state is not None and item.fields.state != state:
                continue
            if sprint is not None and item.fields.sprint != sprint:
                continue
            items.append(item)
        return sorted(items, key=lambda item: item.fields.id)

    def _map_forward(self, name, value, value_map):
        if value not in value_map:
            raise WorkItemValidationError(
                f"{name}: {value!r} has no mapping in {name}_map -- add `{value}: <tracker value>` to "
                f"work_items.youtrack.{name}_map in ccpr.config.yml"
            )
        # Writes always use the first tracker value (see _tracker_values()).
        return _tracker_values(value_map[value])[0]

    def _check_parent_is_epic(self, parent):
        try:
            parent_item = self.get_item(parent)
        except WorkItemNotFoundError as exc:
            raise WorkItemValidationError(f"parent: unknown work item {parent!r}") from exc
        if parent_item.fields.type != "epic":
            raise WorkItemValidationError(f"parent: {parent!r} is not an epic (type={parent_item.fields.type!r})")

    def _check_milestone_exists(self, milestone):
        if not any(m.name == milestone for m in self.list_milestones()):
            raise WorkItemValidationError(f"milestone: unknown milestone {milestone!r}")

    def _check_sprint_exists(self, sprint):
        if not any(s.name == sprint for s in self.list_sprints()):
            raise WorkItemValidationError(f"sprint: unknown sprint {sprint!r}")

    def _sprint_custom_field(self, sprint):
        return {
            "name": self._config.sprint_field,
            "$type": "MultiVersionIssueCustomField",
            "value": [{"name": sprint}] if sprint is not None else [],
        }

    def _verify_parent(self, item_id, expected_parent):
        """Raises `WorkItemError` unless `item_id`'s parent, freshly re-read, is
        `expected_parent` (`None` = no parent): `/api/commands` may report success
        without applying.
        """
        actual = self.get_item(item_id).fields.parent
        if actual != expected_parent:
            raise WorkItemError(
                f"{item_id!r}: expected parent {expected_parent!r} after a youtrack /api/commands mutation, "
                f"but the tracker reports {actual!r} -- the command may not have applied"
            )

    def _link_subtask(self, item_id, parent):
        _validate_id_shape("item_id", item_id)
        _validate_id_shape("parent", parent)
        self._request(
            "/commands", method="POST", body={"query": f"subtask of {parent}", "issues": [{"idReadable": item_id}]}
        )
        self._verify_parent(item_id, parent)

    def _unlink_subtask(self, item_id, old_parent):
        # old_parent comes from the tracker's response, not the caller, so
        # it is validated independently.
        _validate_id_shape("item_id", item_id)
        _validate_id_shape("parent", old_parent)
        self._request(
            "/commands",
            method="POST",
            body={"query": f"remove subtask of {old_parent}", "issues": [{"idReadable": item_id}]},
        )
        self._verify_parent(item_id, None)

    def _ensure_depend_link_type(self):
        """Raises `WorkItemError` with a hint unless the tracker defines the
        `Depend` link type; checked before anything is written, so a missing
        type leaves no half-created item behind.
        """
        names = [
            entry.get("name") for entry in _expect_list(self._request("/issueLinkTypes?fields=name"), "link types")
        ]
        if _LINK_TYPE_DEPEND not in names:
            raise WorkItemError(
                f"the youtrack tracker has no link type {_LINK_TYPE_DEPEND!r}, which ccpr uses for depends_on -- "
                f"add it under Administration > Issue Link Types (outward 'is required for', inward 'depends on')"
            )

    def _check_dependencies(self, item_id, depends_on):
        """Shape of every id (they go into a command query), then unknown ids, a
        self-dependency and a cycle against the project's other items.
        """
        for dep in depends_on:
            _validate_id_shape("depends_on", dep)
        others = {item.fields.id: item.fields.depends_on for item in self.list_items() if item.fields.id != item_id}
        check_dependency_graph(item_id, depends_on, others)

    def _verify_depends_on(self, item_id, expected):
        actual = self.get_item(item_id).fields.depends_on
        if set(actual) != set(expected):
            raise WorkItemError(
                f"{item_id!r}: expected depends_on {sorted(expected)!r} after a youtrack /api/commands mutation, "
                f"but the tracker reports {sorted(actual)!r} -- the command may not have applied"
            )

    def _change_dependencies(self, item_id, current, wanted):
        """Add and remove only the differing links (additions first), then
        re-read to confirm. A failure midway names what was already applied and
        how to repair, like a failed parent link.
        """
        commands = [("depends on", dep) for dep in sorted(set(wanted) - set(current))]
        commands += [("remove depends on", dep) for dep in sorted(set(current) - set(wanted))]
        applied = []
        try:
            for verb, dep in commands:
                _validate_id_shape("depends_on", dep)  # removals are read back from the tracker, not the caller
                self._request(
                    "/commands", method="POST", body={"query": f"{verb} {dep}", "issues": [{"idReadable": item_id}]}
                )
                applied.append(f"{verb} {dep}")
            self._verify_depends_on(item_id, wanted)
        except WorkItemError as exc:
            repair = " ".join(f"--depends-on {dep}" for dep in wanted) or "--clear-depends-on"
            done = ", ".join(applied) if applied else "nothing"
            raise WorkItemError(
                f"changing the dependencies of {item_id} failed after applying {done}: {exc} -- the tracker may "
                f"hold only part of the change; repair with `ccpr item set {item_id} {repair}`"
            ) from exc

    def _validate_shape(
        self, item_id, *, title, type, state, priority, parent, milestone, sprint, source, depends_on=()
    ):
        """Round-trip the fields through the generic schema loader (like the `files`
        provider) so shape errors are caught identically for every provider, before
        any network call.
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

    def create_item(
        self,
        *,
        title,
        type,
        priority,
        state="open",
        parent=None,
        milestone=None,
        sprint=None,
        source=None,
        depends_on=None,
        body="",
    ):
        depends_on = list(depends_on or ())
        self._validate_shape(
            "PENDING",
            title=title,
            type=type,
            state=state,
            priority=priority,
            parent=parent,
            milestone=milestone,
            sprint=sprint,
            source=source,
            depends_on=depends_on,
        )
        if state == "ready":
            check_ready_has_no_open_questions(body)

        tracker_type = self._map_forward("type", type, self._config.type_map)
        tracker_state = self._map_forward("state", state, self._config.state_map)
        tracker_priority = self._map_forward("priority", priority, self._config.priority_map)

        if parent is not None:
            self._check_parent_is_epic(parent)
        if milestone is not None:
            self._check_milestone_exists(milestone)
        if sprint is not None:
            self._check_sprint_exists(sprint)
        if depends_on:
            self._ensure_depend_link_type()
            self._check_dependencies("PENDING", depends_on)

        custom_fields = [
            {"name": _FIELD_TYPE, "$type": "SingleEnumIssueCustomField", "value": {"name": tracker_type}},
            {"name": _FIELD_STATE, "$type": "StateIssueCustomField", "value": {"name": tracker_state}},
            {"name": _FIELD_PRIORITY, "$type": "SingleEnumIssueCustomField", "value": {"name": tracker_priority}},
        ]
        if milestone is not None:
            custom_fields.append(
                {
                    "name": self._config.milestone_field,
                    "$type": "MultiVersionIssueCustomField",
                    "value": [{"name": milestone}],
                }
            )
        if sprint is not None:
            custom_fields.append(self._sprint_custom_field(sprint))

        payload = {
            # The internal id, not necessarily what config.project holds.
            "project": {"id": self._resolve_project_ids()[0]},
            "summary": title,
            "description": self._render_description(body, source),
            "customFields": custom_fields,
        }
        # The tracker returns only the fields named by `fields=`; without it
        # there is no idReadable and a retry would create a duplicate issue.
        raw = self._request("/issues?fields=idReadable", method="POST", body=payload)
        item_id = raw.get("idReadable") if raw else None
        if not item_id:
            raise WorkItemError("youtrack did not return an idReadable for the created issue")

        # The issue exists from here on. A retry of the whole create would make
        # a second one, so a later failure names the id and the repair instead.
        if parent is not None:
            try:
                self._link_subtask(item_id, parent)
            except WorkItemError as exc:
                raise WorkItemError(
                    f"work item {item_id} was created, but linking it to parent {parent} failed: {exc} -- do "
                    f"not create it again; repair with `ccpr item set {item_id} --parent {parent}`"
                ) from exc

        if depends_on:
            try:
                self._change_dependencies(item_id, [], depends_on)
            except WorkItemError as exc:
                raise WorkItemError(f"work item {item_id} was created, but {exc} -- do not create it again") from exc

        try:
            return self.get_item(item_id)
        except WorkItemError as exc:
            raise WorkItemError(
                f"work item {item_id} was created, but reading it back failed: {exc} -- do not create it "
                f"again; check it with `ccpr item show {item_id}`"
            ) from exc

    def _check_retype_away_from_epic(self, item_id, current_type, candidate_type):
        """Mirror of the `files` provider's check: refuse retyping an epic while
        another item still has it as `parent`.
        """
        if current_type != "epic" or candidate_type == "epic":
            return
        dependents = sorted(item.fields.id for item in self.list_items(epic=item_id))
        if dependents:
            raise WorkItemValidationError(
                f"type: cannot change {item_id!r} away from epic while "
                f"{', '.join(dependents)} still reference it as parent"
            )

    def update_item(self, item_id, **fields):
        unknown = set(fields) - _UPDATABLE_FIELDS
        if unknown:
            raise WorkItemValidationError(f"unknown field(s): {', '.join(sorted(unknown))}")

        current = self.get_item(item_id)
        current_fields = current.fields

        title = fields.get("title", current_fields.title)
        item_type = fields.get("type", current_fields.type)
        state = fields.get("state", current_fields.state)
        priority = fields.get("priority", current_fields.priority)
        parent = fields["parent"] if "parent" in fields else current_fields.parent
        milestone = fields["milestone"] if "milestone" in fields else current_fields.milestone
        sprint = fields["sprint"] if "sprint" in fields else current_fields.sprint
        source = fields["source"] if "source" in fields else current_fields.source
        depends_on = list(fields["depends_on"] or ()) if "depends_on" in fields else current_fields.depends_on
        body = fields.get("body", current.body)

        self._validate_shape(
            item_id,
            title=title,
            type=item_type,
            state=state,
            priority=priority,
            parent=parent,
            milestone=milestone,
            sprint=sprint,
            source=source,
            depends_on=depends_on,
        )
        if state == "ready" and current_fields.state != "ready":
            check_ready_has_no_open_questions(body)
        self._check_retype_away_from_epic(item_id, current_fields.type, item_type)

        tracker_type = self._map_forward("type", item_type, self._config.type_map)
        tracker_state = self._map_forward("state", state, self._config.state_map)
        tracker_priority = self._map_forward("priority", priority, self._config.priority_map)

        if parent is not None and parent != current_fields.parent:
            self._check_parent_is_epic(parent)
        if milestone is not None and milestone != current_fields.milestone:
            self._check_milestone_exists(milestone)
        if sprint is not None and sprint != current_fields.sprint:
            self._check_sprint_exists(sprint)
        dependencies_change = set(depends_on) != set(current_fields.depends_on)
        if "depends_on" in fields:
            # Checked even when unchanged: a set that keeps an id this project
            # cannot resolve (e.g. another project's issue) is refused.
            self._check_dependencies(item_id, depends_on)
        if dependencies_change:
            self._ensure_depend_link_type()

        # Send only the changed delta: unchanged values come from a snapshot
        # that may already be stale, so re-sending them could revert a
        # concurrent writer (narrowed, not eliminated; see module docstring).
        custom_fields = []
        if item_type != current_fields.type:
            custom_fields.append(
                {"name": _FIELD_TYPE, "$type": "SingleEnumIssueCustomField", "value": {"name": tracker_type}}
            )
        if state != current_fields.state:
            custom_fields.append(
                {"name": _FIELD_STATE, "$type": "StateIssueCustomField", "value": {"name": tracker_state}}
            )
        if priority != current_fields.priority:
            custom_fields.append(
                {"name": _FIELD_PRIORITY, "$type": "SingleEnumIssueCustomField", "value": {"name": tracker_priority}}
            )
        if milestone != current_fields.milestone:
            custom_fields.append(
                {
                    "name": self._config.milestone_field,
                    "$type": "MultiVersionIssueCustomField",
                    "value": [{"name": milestone}] if milestone is not None else [],
                }
            )
        if sprint != current_fields.sprint:
            custom_fields.append(self._sprint_custom_field(sprint))

        payload = {}
        if title != current_fields.title:
            payload["summary"] = title
        new_description = self._render_description(body, source)
        current_description = self._render_description(current.body, current_fields.source)
        if new_description != current_description:
            payload["description"] = new_description
        if custom_fields:
            payload["customFields"] = custom_fields

        if payload:
            self._request(f"/issues/{quote(item_id, safe='')}", method="POST", body=payload)

        if parent != current_fields.parent:
            if current_fields.parent is not None:
                self._unlink_subtask(item_id, current_fields.parent)
                if parent is not None:
                    # The old parent is already gone: a failure here leaves the
                    # item parentless, so the error says so and how to repair it.
                    try:
                        self._link_subtask(item_id, parent)
                    except WorkItemError as exc:
                        raise WorkItemError(
                            f"work item {item_id} is now without a parent (the old one was unlinked), but "
                            f"linking it to {parent} failed: {exc} -- repair with "
                            f"`ccpr item set {item_id} --parent {parent}`"
                        ) from exc
            elif parent is not None:
                self._link_subtask(item_id, parent)

        if dependencies_change:
            self._change_dependencies(item_id, current_fields.depends_on, depends_on)

        return self.get_item(item_id)

    def set_state(self, item_id, state):
        return self.update_item(item_id, state=state)

    def set_assignee(self, item_id, login):
        """Writes only the `Assignee` field, then re-reads it: an unknown login
        is refused by the tracker with a bare HTTP error, which is re-raised
        naming the login and the item.
        """
        _validate_id_shape("item_id", item_id)
        field = {
            "name": _FIELD_ASSIGNEE,
            "$type": "SingleUserIssueCustomField",
            "value": {"login": login} if login is not None else None,
        }
        try:
            self._request(f"/issues/{quote(item_id, safe='')}", method="POST", body={"customFields": [field]})
        except WorkItemNotFoundError:
            raise
        except WorkItemError as exc:
            raise WorkItemError(f"could not set assignee {login!r} on work item {item_id!r}: {exc}") from exc
        actual = self.get_item(item_id).assignee
        if not (actual is None if login is None else same_login(actual, login)):
            raise WorkItemError(
                f"work item {item_id!r}: expected assignee {login!r} after the update, but the tracker "
                f"reports {actual!r}"
            )

    # -- milestones ---------------------------------------------------

    def _milestone_values_path(self):
        return self._bundle_values_path(self._config.milestone_field, config_key="milestone_field")

    def _build_milestone(self, name, *, target, description, released=False):
        data = {"name": name, "released": released}
        if target is not None:
            data["target"] = target
        if description is not None:
            data["description"] = description
        instance, issues = load_dataclass(data, Milestone)
        if issues:
            raise WorkItemValidationError("; ".join(f"{i.field_path}: {i.reason}" for i in issues))
        return instance

    def list_milestones(self):
        values = self._request(f"{self._milestone_values_path()}?fields=name,description,releaseDate,archived,released")
        return [
            self._build_milestone(
                v["name"],
                target=_epoch_millis_to_iso(v["releaseDate"]) if v.get("releaseDate") else None,
                description=v.get("description"),
                released=v.get("released") is True,
            )
            for v in (values or [])
        ]

    def create_milestone(self, name, *, target=None, description=None):
        if self._config.milestone_mode == "human":
            raise WorkItemValidationError(
                f"milestone {name!r}: this project's youtrack provider is configured with "
                f"milestone_mode: human -- create the {self._config.milestone_field!r} value directly in the tracker instead"
            )

        existing = self.list_milestones()
        if any(m.name == name for m in existing):
            raise WorkItemValidationError(f"milestone {name!r} already exists")

        milestone = self._build_milestone(name, target=target, description=description)

        body = {"name": milestone.name}
        if milestone.description is not None:
            body["description"] = milestone.description
        if milestone.target is not None:
            body["releaseDate"] = _iso_to_epoch_millis(milestone.target)
        self._request(self._milestone_values_path(), method="POST", body=body)
        return milestone

    def _milestone_entries(self, values):
        entries = _expect_list(values, f"the {self._config.milestone_field!r} bundle values")
        for entry in entries:
            if not isinstance(entry, dict) or "name" not in entry or "id" not in entry:
                raise _unexpected_shape(f"the {self._config.milestone_field!r} bundle values")
        return entries

    def release_milestone(self, name):
        if self._config.milestone_mode == "human":
            raise WorkItemValidationError(
                f"milestone {name!r}: this project's youtrack provider is configured with "
                f"milestone_mode: human -- mark the {self._config.milestone_field!r} value as released directly in the tracker instead"
            )

        values_path = self._milestone_values_path()
        values = self._request(f"{values_path}?fields=id,name,description,releaseDate,released")
        current = next((v for v in self._milestone_entries(values) if v["name"] == name), None)
        if current is None:
            raise WorkItemValidationError(f"milestone: unknown milestone {name!r}")
        if current.get("released") is True:
            raise WorkItemValidationError(f"milestone {name!r} is already released")

        self._request(f"{values_path}/{quote(str(current['id']), safe='')}", method="POST", body={"released": True})
        return self._build_milestone(
            name,
            target=_epoch_millis_to_iso(current["releaseDate"]) if current.get("releaseDate") else None,
            description=current.get("description"),
            released=True,
        )

    # -- sprints ------------------------------------------------------

    def _sprint_values_path(self):
        return self._bundle_values_path(self._config.sprint_field, config_key="sprint_field")

    def sprint_key(self):
        return self._resolve_project_ids()[1]

    def list_sprints(self):
        return [
            Sprint(name=name) for name in self.bundle_value_names(self._config.sprint_field, config_key="sprint_field")
        ]

    def create_sprint(self, name):
        if not name.strip():
            raise WorkItemValidationError("sprint name must not be empty")
        if any(s.name == name for s in self.list_sprints()):
            raise WorkItemValidationError(f"sprint {name!r} already exists")
        self._post_sprint(name)
        return Sprint(name=name)

    def _post_sprint(self, name):
        self._request(self._sprint_values_path(), method="POST", body={"name": name})

    def create_next_sprint(self):
        """The tracker has no lock, so the number can be taken between the
        listing and the create. A tracker that rejects a duplicate name
        (YouTrack answers HTTP 400) gets one recompute; one that accepts it is
        caught by reading the bundle back, and the duplicate is reported.
        """
        for attempt in (1, 2):
            names = [s.name for s in self.list_sprints()]
            name = next_sprint_name(self.sprint_key(), names)
            try:
                self._post_sprint(name)
            except WorkItemError:
                # A rejection because someone else took the name meanwhile is
                # retried once; any other failure surfaces as it is.
                if attempt == 1 and any(s.name == name for s in self.list_sprints()):
                    continue
                raise
            after = [s.name for s in self.list_sprints()]
            if after.count(name) > 1:
                raise WorkItemError(
                    f"sprint {name!r} now exists more than once in {self._config.sprint_field!r} -- "
                    "another session created it at the same time; remove the duplicate in the tracker"
                )
            return Sprint(name=name)
        raise WorkItemError("could not create the next sprint: its name was taken twice in a row")

    # -- health ---------------------------------------------------------

    def health_check(self):
        try:
            login = self._request("/users/me?fields=login")
        except WorkItemError as exc:
            return HealthStatus(ok=False, detail=_health_detail(exc))
        parts = [f"connected as {login.get('login', '?')}" if login else "connected"]
        try:
            required, optional = self.missing_project_fields()
        except WorkItemAuthError:
            parts.append(FIELDS_NOT_CHECKED)
            return HealthStatus(ok=True, detail="; ".join(parts))
        except WorkItemError as exc:
            return HealthStatus(ok=False, detail=_health_detail(exc))
        if required:
            return HealthStatus(ok=False, detail=required_field_gap(self._config.project, required))
        parts.extend(optional_field_gap(name, key) for name, key in optional)
        return HealthStatus(ok=True, detail="; ".join(parts))


def _health_detail(error):
    """The failure for `HealthStatus.detail`: `get_checked_provider` adds the
    tracker-unusable prefix itself, so a request failure leaves its own out."""
    return error.reason if isinstance(error, WorkItemUnavailableError) else str(error)


def missing_project_fields(project_root, config):
    """`_YouTrackClient.missing_project_fields()` for a config that need not hold
    the value maps yet (the `ccpr init` self-test)."""
    return _YouTrackClient(project_root, config).missing_project_fields()


FIELDS_NOT_CHECKED = "project custom fields not checked: the token has no permission to list them"


def required_field_gap(project, field_names):
    """The sentence for missing required fields, shared by the provider health
    check and the `ccpr init` self-test."""
    names = ", ".join(repr(name) for name in field_names)
    return f"youtrack project {project!r} has no custom field {names} -- add the field to this project in youtrack"


def optional_field_gap(field_name, config_key):
    """One line for a missing milestone or sprint field, shared by the provider
    health check and the `ccpr init` self-test."""
    commands = "milestone" if config_key == "milestone_field" else "sprint"
    return (
        f"no field {field_name!r} ({config_key}) -- {commands} commands fail until it exists "
        f"or {config_key} names another field"
    )


# `resolved` is never proposed: a tracker state literally named "Resolved" is
# often terminal, while ccpr's `resolved` is the non-terminal "waiting for
# acceptance" state, so the human places it deliberately.
_PROPOSED_STATES = [state for state in (*OPEN_STATES, *TERMINAL_STATES) if state != "resolved"]


# Default bundle values of a YouTrack project, proposed for a ccpr value only
# when the tracker has them: ccpr value -> tracker values, in proposal order.
_DEFAULT_PRIORITIES = {
    "critical": ["Show-stopper"],
    "high": ["Major"],
    "medium": ["Normal"],
    "low": ["Minor"],
}
_DEFAULT_STATES = {"open": ["Backlog"], "wont-do": ["Cancelled"]}
_DEFAULT_TYPES = {
    "story": ["Feature"],
    "bug": ["Cosmetics", "Exception", "Usability Problem", "Performance Problem"],
}


def _name_key(name):
    """A name compared ignoring case and the separators hyphen, space, underscore."""
    return name.lower().replace("-", " ").replace("_", " ")


def propose_mappings(project_root, config, *, request_json=None):
    """Best-effort `type_map`/`state_map`/`priority_map` proposal for the
    `project-setup` recipe. A ccpr value maps to the bundle value whose name
    equals it ignoring case, hyphen, space and underscore (ASCII names only;
    two bundle values with the same normalised name are placed under no key),
    then to the default bundle values of the tables above that the tracker
    has. Takes the (mapping-less) `YouTrackConfig` rather than the provider
    because the provider constructor requires a complete mapping. The token is
    resolved from the user-local credentials like for every provider call; a
    caller cannot hand one in.

    Returns `{"type_map": {...}, "state_map": {...}, "priority_map": {...},
    "unmatched": {"type_map": [tracker names], ...},
    "defaults": {"type_map": {ccpr value: [tracker names]}, ...}}`: one tracker
    value is a string, several a list; `unmatched` lists the tracker values no
    ccpr value was matched to, for the human to place; `defaults` holds the
    entries (or parts of them) that came from the default tables, i.e. guesses.
    """
    client = _YouTrackClient(project_root, config, request_json=request_json)

    unmatched = {}
    defaults_used = {}

    def _propose(map_name, ccpr_values, field_name, defaults):
        tracker_names = client.bundle_value_names(field_name)
        # ASCII names only for matching: a non-ASCII character can lower-case to
        # an ASCII one (Kelvin sign -> "k"), which would pass a lookalike as a match.
        names_by_key = {}
        for name in tracker_names:
            if name.isascii():
                names_by_key.setdefault(_name_key(name), []).append(name)
        unique = {key: names[0] for key, names in names_by_key.items() if len(names) == 1}
        placed = {value: [unique[_name_key(value)]] for value in ccpr_values if _name_key(value) in unique}
        guessed = {}
        for value, default_names in defaults.items():
            for default_name in default_names:
                name = unique.get(_name_key(default_name))
                if name is not None:
                    placed.setdefault(value, []).append(name)
                    guessed.setdefault(value, []).append(name)
        taken = {name for names in placed.values() for name in names}
        unmatched[map_name] = [name for name in tracker_names if name not in taken]
        defaults_used[map_name] = guessed
        return {
            value: placed[value][0] if len(placed[value]) == 1 else placed[value]
            for value in ccpr_values
            if value in placed
        }

    return {
        "type_map": _propose("type_map", ["epic", "story", "bug", "task"], _FIELD_TYPE, _DEFAULT_TYPES),
        "state_map": _propose("state_map", _PROPOSED_STATES, _FIELD_STATE, _DEFAULT_STATES),
        "priority_map": _propose(
            "priority_map", ["critical", "high", "medium", "low"], _FIELD_PRIORITY, _DEFAULT_PRIORITIES
        ),
        "unmatched": unmatched,
        "defaults": defaults_used,
    }


_PING_TIMEOUT_SECONDS = 5
_PING_PATH = "/api/users/me?fields=login"


def _check_fields(youtrack, project_root):
    """The project lacks a required field (fail), only the milestone or sprint
    field (warn), or none (ok). A failing listing is a fail with its message."""
    check_id = "workitems-youtrack-fields"
    try:
        required, optional = missing_project_fields(project_root, youtrack)
    except WorkItemAuthError:
        return (check_id, "warn", f"{youtrack.label}: {FIELDS_NOT_CHECKED}")
    except WorkItemError as exc:
        return (check_id, "fail", f"{youtrack.label}: {exc}")
    problems = []
    if required:
        problems.append(required_field_gap(youtrack.project, required))
    problems.extend(optional_field_gap(name, key) for name, key in optional)
    if not problems:
        return (check_id, "ok", f"{youtrack.label}: project fields present")
    return (check_id, "fail" if required else "warn", f"{youtrack.label}: " + "; ".join(problems))


def _check_reachable(label, base_url, token):
    check_id = "workitems-youtrack-reachable"
    url = base_url.rstrip("/") + _PING_PATH
    request = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
    )
    opener = urllib.request.build_opener(workitems_http.NoRedirectHandler)

    try:
        with opener.open(request, timeout=_PING_TIMEOUT_SECONDS):
            pass
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            message = f"{label}: authentication failed (HTTP {exc.code}) -- check the token"
        elif exc.code == 404:
            message = f"{label}: not found (HTTP 404) -- check base_url"
        else:
            message = f"{label}: HTTP {exc.code}"
        return (check_id, "fail", message)
    except urllib.error.URLError as exc:
        return (check_id, "fail", f"{label}: unreachable -- {exc.reason} (check host/VPN)")
    except OSError as exc:
        return (check_id, "fail", f"{label}: unreachable -- {exc}")
    except ValueError:
        # http.client's header-injection guard raises a ValueError whose message
        # embeds the raw header value, i.e. the token. Never surface its text.
        return (
            check_id,
            "fail",
            f"{label}: the resolved token contains a character that isn't valid in an HTTP header",
        )

    return (check_id, "ok", f"{label}: reachable")
