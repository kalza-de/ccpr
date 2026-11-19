"""Work-item provider interface: the seam between ccpr's engine/CLI and
whichever tracker stores work items (`files` or `youtrack`). Nothing above
it branches on which tracker is configured: what differs by tracker is reached
through this interface or the class-level methods of the provider class
(`ccpr.engine.workitems.provider_class`), and
`tests/test_no_provider_names_outside_providers.py` fails on a provider name or
provider import outside `ccpr.engine.workitems`.

Deliberately tracker-agnostic: no method or exception here may name a
concept specific to one tracker. See `ccpr.schema.workitem` for the shared
item/milestone shape.
"""

from ...errors import EngineError
from ...schema.workitem import UNKNOWN_DEPENDENCY_REASON
from ...schema.sections import ANSWERED_HEADING, QUESTIONS_HEADING, section_entries
import abc
from dataclasses import dataclass


class WorkItemError(EngineError):
    """Base class for every work-item provider error."""


class WorkItemUnavailableError(WorkItemError):
    """A request to the tracker failed at the transport or the token level.
    `reason` is the failure without the tracker prefix of the message.
    """

    def __init__(self, message, *, reason):
        super().__init__(message)
        self.reason = reason


class WorkItemAuthError(WorkItemUnavailableError):
    """The tracker refused the token (HTTP 401 or 403)."""


class WorkItemNotFoundError(WorkItemError):
    """No work item exists for a given id."""


class WorkItemKeptChangingError(WorkItemError):
    """An item's text changed on every read while a write was being built from it, so nothing was written."""


class WorkItemValidationError(WorkItemError):
    """A requested create/update would produce an invalid item or milestone,
    including a schema error found while reading the store back (the files
    may be hand-edited).
    """


def same_login(first, second):
    """Whether two tracker logins name the same person: a tracker matches logins
    case-insensitively and returns its own spelling. `None` matches nothing.
    """
    return first is not None and second is not None and first.casefold() == second.casefold()


def _path_between(start, goal, graph):
    """A dependency path `start -> ... -> goal` in `{id: [dep ids]}`, or `None`."""
    previous = {start: None}
    queue = [start]
    for node in queue:
        if node == goal:
            path = []
            while node is not None:
                path.append(node)
                node = previous[node]
            return path[::-1]
        for dep in graph.get(node, ()):
            if dep not in previous:
                previous[dep] = node
                queue.append(dep)
    return None


def check_ready_has_no_open_questions(body):
    """Raise `WorkItemValidationError` if `body` still has entries under
    `## Open Questions`: an item with an unanswered question is not ready.
    """
    entries = section_entries(body, QUESTIONS_HEADING)
    if entries:
        raise WorkItemValidationError(
            f"state: cannot set 'ready' while the ticket has {len(entries)} open question(s) under "
            f"`{QUESTIONS_HEADING}` -- answer each one first: move its entry to `{ANSWERED_HEADING}` as "
            "`- <date>: <question> -- Answer: <text>` (edit the body with `ccpr item set <id> --body-file <path>`)"
        )


def check_dependency_graph(item_id, depends_on, others):
    """Raise `WorkItemValidationError` if giving `item_id` the dependencies
    `depends_on` would be refused: the item itself, an id that is not among
    `others` (`{id: [dep ids]}` of every other existing item) or one from which
    `item_id` is reachable, which would close a cycle. Only this write's own
    effect is judged, so a problem already elsewhere in the store neither
    blocks nor hides it.
    """
    reasons = []
    for dep in depends_on:
        if dep == item_id:
            reasons.append(f"{item_id!r} must not depend on itself")
        elif dep not in others:
            reasons.append(UNKNOWN_DEPENDENCY_REASON.format(dep=dep))
        else:
            path = _path_between(dep, item_id, {**others, item_id: []})
            if path is not None:
                reasons.append(f"dependency cycle: {' -> '.join([item_id, *path])}")
    if reasons:
        raise WorkItemValidationError("; ".join(f"depends_on: {reason}" for reason in reasons))


@dataclass
class Item:
    """A work item's frontmatter fields (`ccpr.schema.workitem.WorkItem`) plus
    its Markdown body. `assignee` is the tracker login the item is assigned
    to, `None` when nobody is (always, for a provider without assignees); it
    is not part of the stored work-item shape.
    """

    fields: object  # ccpr.schema.workitem.WorkItem
    body: str
    assignee: str | None = None


@dataclass
class HealthStatus:
    """The result of a provider's connection/health check."""

    ok: bool
    detail: str  # human-readable detail, e.g. the error or "3 item(s), 1 milestone(s)"


@dataclass
class CredentialsStatus:
    """Whether the local credentials hold an entry for the configured tracker.
    `kind` is `found` (`detail` names the token source), `missing` or `error`
    (`detail` is why the credentials file cannot be read). `label` names the
    tracker in messages, `tracker` is the provider's name as shown to the
    human (`<tracker> credentials: ...`). Never holds the token.
    """

    kind: str
    detail: str | None
    label: str
    tracker: str


@dataclass
class CredentialsFiling:
    """What `file_credentials()` bound (or, in a dry run, would bind): the
    credentials file `path`, the token `source` description (never the token),
    the tracker `instance` name, its `base_url`, the `login` kept or given,
    the host the instance was bound to before when this rebinds it, and whether
    the file was `written`.
    """

    path: object
    source: str
    instance: str
    base_url: str
    login: str | None
    previous_base_url: str | None
    written: bool


class WorkItemProvider(abc.ABC):
    """A work-item tracker: items (epics/stories/bugs/tasks) grouped under
    optional milestones. Failures are always a `WorkItemError` subclass, never
    a provider-specific exception type.
    """

    @classmethod
    @abc.abstractmethod
    def from_config(cls, project_root, work_items_config, *, project_key=None):
        """The provider for `work_items_config` (a `WorkItemsConfig` naming this
        class). `project_key` is the config's `project.key`. Raises
        `WorkItemValidationError` when the config lacks what this provider needs.
        """

    @classmethod
    def credentials_status(cls, project_root, work_items_config):
        """A `CredentialsStatus`, or `None` for a provider without credentials
        (the default). Class-level: `config show` asks it without constructing
        a provider.
        """
        return None

    @classmethod
    def insecure_http_warning(cls, project_root, work_items_config, *, entry=None, target=None):
        """A warning line when the credentials send a token over plain http, else
        `None` (the default). Never raises: it is a status line, not a gate. With
        an `entry` (and the file `target` it is or will be filed in) it judges that
        entry instead of the filed one.
        """
        return None

    @classmethod
    @abc.abstractmethod
    def self_test_checks(cls, project_root, work_items_config):
        """The `ccpr init` self-test's checks of this provider: a list of
        `(check_id, status, detail)` with status `ok`/`warn`/`fail`/`info`, in
        the order they ran. Reaches the tracker when it has one, so it is left
        out of the quick (session-start) run.
        """

    name = ""  # the provider's name in `work_items.provider`

    @classmethod
    @abc.abstractmethod
    def sprint_discard_notes(cls, base, branch, *, worktree):
        """What a discarded sprint means for the items this provider stores, as
        sentences for the human: `base` is the branch the sprint was cut from,
        `branch` the kept sprint branch, `worktree` whether the sprint was built in
        its own worktree.
        """

    takes_credentials = False  # whether a setup answers file may carry credentials for this provider

    @classmethod
    def check_credentials_writable(cls, project_root):
        """Raise `WorkItemValidationError` if the local credentials cannot be
        written to (a file that fails to load). The default has none.
        """

    @classmethod
    def file_credentials(cls, project_root, work_items_config, entry, *, dry_run):
        """File `entry` (the answers' credentials) for the configured tracker and
        return a `CredentialsFiling`; nothing is written in a `dry_run`. Raises
        `WorkItemError` if writing fails. Only for a provider with `takes_credentials`.
        """
        raise WorkItemValidationError("this work-item provider takes no credentials")

    @classmethod
    def propose_mappings(cls, project_root, work_items_config):
        """A proposal of the tracker's type/state/priority mappings (a dict, see
        the implementation that has a tracker). The default has no tracker to read from and
        raises `WorkItemValidationError`.
        """
        raise WorkItemValidationError("work_items.provider: there is no tracker to read mappings from")

    @abc.abstractmethod
    def get_item(self, item_id):
        """Return the `Item` for `item_id`. Raises
        `WorkItemNotFoundError` if it doesn't exist,
        `WorkItemValidationError` if it exists but fails validation.
        """

    @abc.abstractmethod
    def list_items(self, *, epic=None, milestone=None, state=None, sprint=None):
        """Every `Item` matching all given filters (an omitted filter
        is not applied). `epic` matches `fields.parent`, `milestone`
        matches `fields.milestone`, `state` matches `fields.state`,
        `sprint` matches `fields.sprint`, each by exact value.
        """

    @abc.abstractmethod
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
        """Create and return a new `Item`. Raises
        `WorkItemValidationError` if the given fields don't form a
        valid item (an unknown `type`/`state`/`priority`, a `parent`
        that doesn't exist or isn't an epic, a `milestone` or `sprint`
        that doesn't exist, an epic given a `parent`, a `depends_on` naming an
        unknown item).
        """

    @abc.abstractmethod
    def update_item(self, item_id, **fields):
        """Apply `fields` (any subset of `title`/`type`/`state`/
        `priority`/`parent`/`milestone`/`sprint`/`source`/`depends_on`/`body`) to
        `item_id` and return the updated `Item`. A field not given is left
        unchanged; a field given as `None` clears it (only meaningful
        for the optional ones: `parent`/`milestone`/`sprint`/`source`; `depends_on`
        takes the whole new list, `None` or `[]` clears it). A `depends_on`
        naming an unknown item, the item itself or closing a cycle is refused. Raises
        `WorkItemNotFoundError`/`WorkItemValidationError`.
        """

    @abc.abstractmethod
    def set_state(self, item_id, state):
        """Shorthand for `update_item(item_id, state=state)`."""

    def check_states_settable(self, states):
        """Raise `WorkItemValidationError` naming what to fix unless this provider
        can write every state in `states` (the sprint runner needs `resolved`).
        The default suits a provider that stores any state.
        """

    def acting_login(self):
        """The acting person's own login in this tracker, or `None` when it
        is unknown or the provider has no assignees. The default suits a
        provider without them.
        """
        return None

    def missing_login_hint(self):
        """A one-line hint on how to make `acting_login()` known, or `None`
        when it is known or not needed.
        """
        return None

    def set_assignee(self, item_id, login):
        """Assign `item_id` to `login`; `None` clears the assignee. Raises
        `WorkItemNotFoundError`/`WorkItemError`, the latter also when the
        tracker rejects `login`. The default is a no-op, for a provider
        without assignees.
        """

    @abc.abstractmethod
    def list_milestones(self):
        """Every `Milestone`, in provider-defined order."""

    @abc.abstractmethod
    def create_milestone(self, name, *, target=None, description=None):
        """Create and return a new `Milestone`. Raises
        `WorkItemValidationError` if `name` is already taken or the
        fields are otherwise invalid (e.g. a malformed `target`).
        """

    @abc.abstractmethod
    def release_milestone(self, name):
        """Mark the milestone `name` released and return it. Raises
        `WorkItemValidationError` if there is no such milestone, it is
        already released, or the provider cannot write the flag itself.
        Nothing is written on a refusal.
        """

    @abc.abstractmethod
    def list_sprints(self):
        """Every `Sprint`, in provider-defined order."""

    @abc.abstractmethod
    def create_next_sprint(self):
        """Create and return the project's next sprint, named
        `<sprint_key()> Sprint <N>` (see `ccpr.engine.workitems.sprints`).
        Listing, choosing the number and creating are one operation, so two
        concurrent callers never get the same name.
        """

    @abc.abstractmethod
    def sprint_key(self):
        """The `<KEY>` of this project's sprint names (`<KEY> Sprint <N>`):
        the one place that key is decided.
        """

    @abc.abstractmethod
    def health_check(self):
        """Return a `HealthStatus` describing whether this provider is
        reachable/usable right now. Never raises for a routine
        connectivity or validation problem -- that's exactly what
        `HealthStatus.ok=False` is for; only a genuine programming
        error should still raise.
        """
