"""The `files` work-item provider: one Markdown file per item under
`.ccpr-state/workitems/<id>.md` (YAML frontmatter + body) and every
milestone in a single `.ccpr-state/milestones.yml`.

The files are hand-editable and have no tamper check, so every read goes
through `ccpr.schema.check.load_work_items()` and raises
`WorkItemValidationError` on *any* issue in the whole store: a hand-edit
that breaks one file must never be silently ignored or yield a wrong result
for an unrelated item. `ccpr check` surfaces the same issues without raising.

See docs/adr/0002-work-items-and-conditional-gate-passes.md.
"""

import contextlib
import secrets
from dataclasses import dataclass, replace
from pathlib import Path

from ... import paths as ccpr_paths
import yaml
from ...schema import check as schema_check
from ...schema.loader import dump_dataclass, load_dataclass
from ...schema.workitem import Milestone, MilestonesFile, Sprint, SprintsFile, WorkItem
from ... import atomic
from .. import filelock, gitops
from .sprints import next_sprint_name
from .provider import (
    HealthStatus,
    Item,
    check_dependency_graph,
    check_ready_has_no_open_questions,
    WorkItemError,
    WorkItemNotFoundError,
    WorkItemProvider,
    WorkItemValidationError,
)

_LOCK_FILENAME = "workitems.lock"

_ID_PREFIX = "wi-"
_ID_HEX_BYTES = 3  # wi- + 6 lowercase hex characters

_UPDATABLE_FIELDS = frozenset(
    {"title", "type", "state", "priority", "parent", "milestone", "sprint", "source", "depends_on", "body"}
)


@dataclass
class _Universe:
    """Every item/milestone currently on disk, already validated."""

    items: dict  # id -> WorkItem
    bodies: dict  # id -> Markdown body
    milestones: list  # Milestone
    sprints: list  # Sprint

    @property
    def milestone_names(self):
        return {m.name for m in self.milestones}

    @property
    def sprint_names(self):
        return {s.name for s in self.sprints}


def _lock_path(project_root):
    return Path(project_root) / ccpr_paths.STATE_DIRNAME / _LOCK_FILENAME


def _item_path(project_root, item_id):
    return schema_check.workitems_dir(project_root) / f"{item_id}.md"


def _one_line(name):
    """A name for a commit subject: whitespace runs (newlines included) collapsed."""
    return " ".join(name.split())


def _render_item(item, body):
    data = dump_dataclass(item, drop_none=True)
    if not data["depends_on"]:
        del data["depends_on"]  # an empty list is "no dependencies": leave the file as it was before the field
    yaml_text = yaml.safe_dump(data, sort_keys=False, default_flow_style=False)
    return f"---\n{yaml_text}---\n{body}"


def _render_milestones(milestones_file):
    data = dump_dataclass(milestones_file, drop_none=True)
    for milestone in data["milestones"]:
        if not milestone["released"]:
            del milestone["released"]  # written only once released, so a ccpr without the field still reads the file
    return yaml.safe_dump(data, sort_keys=False, default_flow_style=False)


def _render_sprints(sprints_file):
    return yaml.safe_dump(dump_dataclass(sprints_file, drop_none=True), sort_keys=False, default_flow_style=False)


def _allocate_item_id(existing_ids, max_attempts=50):
    """Pick a `wi-<6 lowercase hex>` id not in `existing_ids`.

    No on-disk reservation: `create_item()` runs under the store-wide write
    lock, so `existing_ids` guarantees uniqueness, and no half-created file
    ever sits at a path that `*.md`-globbing readers watch.
    """
    for _ in range(max_attempts):
        item_id = f"{_ID_PREFIX}{secrets.token_hex(_ID_HEX_BYTES)}"
        if item_id not in existing_ids:
            return item_id
    raise WorkItemError(f"could not allocate a unique work-item id after {max_attempts} attempts")


def _build_and_validate(item_id, *, title, type, state, priority, parent, milestone, sprint, source, depends_on=()):
    """Round-trip the fields through the generic schema loader so an unknown
    `type`/`state`/`priority` or an epic with a parent is caught like a
    hand-edited file would be (a plain dataclass never validates itself).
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


class FilesWorkItemProvider(WorkItemProvider):
    name = "files"

    def __init__(self, project_root, project_key=None, commit=None):
        """`commit(relative_path, message)`, if given, is called right after each
        write of a state file; the provider itself stays git-free. A failing
        commit puts the previous file back (see `atomic.write_atomic_then()`).
        """
        self._project_root = Path(project_root)
        self._project_key = project_key
        self._commit = commit

    @classmethod
    def from_config(cls, project_root, work_items_config, *, project_key=None):
        return cls(
            project_root,
            project_key=project_key,
            commit=lambda relative_path, message: gitops.commit_changes(project_root, [relative_path], message),
        )

    @classmethod
    def sprint_discard_notes(cls, base, branch, *, worktree):
        if worktree:
            return [
                f"with the files provider these items are committed on {base!r} and keep their state; "
                "reopen what should be built again"
            ]
        return [
            f"with the files provider these items live on {branch} and went with it; "
            f"{base!r} shows their state from before the sprint",
            f"the sprint's entry in .ccpr-state/sprints.yml stays on {base!r} "
            "(sprint start committed it there before the branch existed)",
        ]

    @classmethod
    def self_test_checks(cls, project_root, work_items_config):
        try:
            workitems_dir = ccpr_paths.verify_state_dir(project_root, "workitems")
        except ccpr_paths.UnsafeStatePathError as exc:
            # A symlinked .ccpr-state/workitems should fail loudly here, not later as
            # a WorkItemValidationError on the first `ccpr item` call.
            return [("workitems-files", "fail", str(exc))]
        if workitems_dir.is_dir():
            return [("workitems-files", "ok", f"{workitems_dir}: present")]
        return [
            (
                "workitems-files",
                "warn",
                f"{workitems_dir}: not created yet -- the files provider creates it lazily on first work-item write",
            )
        ]

    def _write(self, path, text, message):
        """Write `path` and, when a commit callback is wired, commit it as `message`."""
        if self._commit is None:
            atomic.write_atomic(path, text)
            return
        relative = Path(path).relative_to(self._project_root).as_posix()
        atomic.write_atomic_then(path, text, lambda: self._commit(relative, f"chore(ccpr): {message}"))

    @contextlib.contextmanager
    def _locked(self):
        """Hold the store-wide write lock (`.ccpr-state/workitems.lock`) around one
        read-validate-write call; without it two callers can race a read against
        each other's write.

        Verifies `.ccpr-state` is a real directory (not a symlink) *before* touching
        the lock file, or the sentinel would be created wherever a symlink points.
        A lock timeout, unsafe state path or `OSError` while acquiring surfaces as
        `WorkItemError`, so the CLI prints a one-line message. Only the acquisition
        is guarded: an `OSError` from the wrapped body is never mislabeled as a
        lock problem.

        Not reentrant (no deadlock detection): call it at most once per public
        method, directly around its own read-validate-write.
        """
        try:
            ccpr_paths.verify_state_dir(self._project_root, create=True)
        except ccpr_paths.UnsafeStatePathError as exc:
            raise WorkItemValidationError(str(exc)) from exc

        with contextlib.ExitStack() as stack:
            try:
                stack.enter_context(filelock.exclusive_lock(_lock_path(self._project_root)))
            except (filelock.LockTimeoutError, OSError) as exc:
                raise WorkItemError(str(exc)) from exc
            yield

    def _load_universe(self):
        # verify_dir_chain() only expects FileNotFoundError, so e.g. a
        # PermissionError escapes load_work_items(); translate it here, the
        # one place every provider method funnels through.
        try:
            result = schema_check.load_work_items(self._project_root)
        except OSError as exc:
            raise WorkItemError(str(exc)) from exc
        if result.issues:
            details = "; ".join(issue.format() for issue in result.issues)
            raise WorkItemValidationError(details)
        return _Universe(items=result.items, bodies=result.bodies, milestones=result.milestones, sprints=result.sprints)

    def _check_cross_references(self, item, universe):
        if item.parent is not None:
            parent = universe.items.get(item.parent)
            if parent is None:
                raise WorkItemValidationError(f"parent: unknown work item {item.parent!r}")
            if parent.type != "epic":
                raise WorkItemValidationError(f"parent: {item.parent!r} is not an epic (type={parent.type!r})")
        if item.milestone is not None and item.milestone not in universe.milestone_names:
            raise WorkItemValidationError(f"milestone: unknown milestone {item.milestone!r}")
        if item.sprint is not None and item.sprint not in universe.sprint_names:
            raise WorkItemValidationError(f"sprint: unknown sprint {item.sprint!r}")
        others = {other.id: other.depends_on for other in universe.items.values() if other.id != item.id}
        check_dependency_graph(item.id, item.depends_on, others)

    def _check_retype_away_from_epic(self, current, candidate, universe):
        """Refuse `update_item(<epic>, type=<non-epic>)` while any item still has it
        as `parent`; those parents would otherwise silently point at a non-epic.
        """
        if current.type != "epic" or candidate.type == "epic":
            return
        dependents = sorted(item.id for item in universe.items.values() if item.parent == current.id)
        if dependents:
            raise WorkItemValidationError(
                f"type: cannot change {current.id!r} away from epic while "
                f"{', '.join(dependents)} still reference it as parent"
            )

    # -- items ------------------------------------------------------

    def get_item(self, item_id):
        universe = self._load_universe()
        item = universe.items.get(item_id)
        if item is None:
            raise WorkItemNotFoundError(f"no work item {item_id!r}")
        return Item(fields=item, body=universe.bodies[item_id])

    def list_items(self, *, epic=None, milestone=None, state=None, sprint=None):
        universe = self._load_universe()
        items = []
        for item_id in sorted(universe.items):
            item = universe.items[item_id]
            if epic is not None and item.parent != epic:
                continue
            if milestone is not None and item.milestone != milestone:
                continue
            if state is not None and item.state != state:
                continue
            if sprint is not None and item.sprint != sprint:
                continue
            items.append(Item(fields=item, body=universe.bodies[item_id]))
        return items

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
        with self._locked():
            universe = self._load_universe()
            # The real id up front: a stand-in id would take part in the
            # dependency check as the item itself.
            item_id = _allocate_item_id(universe.items)
            candidate = _build_and_validate(
                item_id,
                title=title,
                type=type,
                state=state,
                priority=priority,
                parent=parent,
                milestone=milestone,
                sprint=sprint,
                source=source,
                depends_on=depends_on or (),
            )
            self._check_cross_references(candidate, universe)
            if state == "ready":
                check_ready_has_no_open_questions(body)

            # _load_universe() only detects a *pre-existing* unsafe workitems/;
            # on the first item this call creates it, so use the safe
            # create-then-verify path, not a plain mkdir.
            try:
                ccpr_paths.verify_state_dir(self._project_root, schema_check.WORKITEMS_DIRNAME, create=True)
            except ccpr_paths.UnsafeStatePathError as exc:
                raise WorkItemValidationError(str(exc)) from exc

            self._write(_item_path(self._project_root, item_id), _render_item(candidate, body), f"item {item_id} add")
            return Item(fields=candidate, body=body)

    def update_item(self, item_id, **fields):
        unknown = set(fields) - _UPDATABLE_FIELDS
        if unknown:
            raise WorkItemValidationError(f"unknown field(s): {', '.join(sorted(unknown))}")

        with self._locked():
            universe = self._load_universe()
            current = universe.items.get(item_id)
            if current is None:
                raise WorkItemNotFoundError(f"no work item {item_id!r}")

            body = fields.pop("body", universe.bodies[item_id])
            candidate = _build_and_validate(
                item_id,
                title=fields.get("title", current.title),
                type=fields.get("type", current.type),
                state=fields.get("state", current.state),
                priority=fields.get("priority", current.priority),
                parent=fields["parent"] if "parent" in fields else current.parent,
                milestone=fields["milestone"] if "milestone" in fields else current.milestone,
                sprint=fields["sprint"] if "sprint" in fields else current.sprint,
                source=fields["source"] if "source" in fields else current.source,
                depends_on=(fields["depends_on"] or ()) if "depends_on" in fields else current.depends_on,
            )
            self._check_cross_references(candidate, universe)
            self._check_retype_away_from_epic(current, candidate, universe)
            if candidate.state == "ready" and current.state != "ready":
                check_ready_has_no_open_questions(body)

            self._write(_item_path(self._project_root, item_id), _render_item(candidate, body), f"item {item_id} set")
            return Item(fields=candidate, body=body)

    def set_state(self, item_id, state):
        return self.update_item(item_id, state=state)

    # -- milestones ---------------------------------------------------

    def list_milestones(self):
        return list(self._load_universe().milestones)

    def create_milestone(self, name, *, target=None, description=None):
        with self._locked():
            universe = self._load_universe()
            if name in universe.milestone_names:
                raise WorkItemValidationError(f"milestone {name!r} already exists")

            data = {"name": name}
            if target is not None:
                data["target"] = target
            if description is not None:
                data["description"] = description
            instance, issues = load_dataclass(data, Milestone)
            if issues:
                raise WorkItemValidationError("; ".join(f"{i.field_path}: {i.reason}" for i in issues))

            updated = MilestonesFile(milestones=[*universe.milestones, instance])
            self._write(
                schema_check.milestones_file_path(self._project_root),
                _render_milestones(updated),
                f"milestone {_one_line(name)} add",
            )
            return instance

    def release_milestone(self, name):
        with self._locked():
            universe = self._load_universe()
            current = next((m for m in universe.milestones if m.name == name), None)
            if current is None:
                raise WorkItemValidationError(f"milestone: unknown milestone {name!r}")
            if current.released:
                raise WorkItemValidationError(f"milestone {name!r} is already released")

            released = replace(current, released=True)
            updated = MilestonesFile(milestones=[released if m.name == name else m for m in universe.milestones])
            self._write(
                schema_check.milestones_file_path(self._project_root),
                _render_milestones(updated),
                f"milestone {_one_line(name)} release",
            )
            return released

    # -- sprints ------------------------------------------------------

    def sprint_key(self):
        return self._project_key or self._project_root.resolve().name

    def list_sprints(self):
        return list(self._load_universe().sprints)

    def create_sprint(self, name):
        if not name.strip():
            raise WorkItemValidationError("sprint name must not be empty")
        with self._locked():
            universe = self._load_universe()
            if name in universe.sprint_names:
                raise WorkItemValidationError(f"sprint {name!r} already exists")
            return self._write_new_sprint(universe, name)

    def create_next_sprint(self):
        # Read, number and write under one lock hold: `_locked()` is not reentrant,
        # so this must not go through `list_sprints()`/`create_sprint()`.
        with self._locked():
            universe = self._load_universe()
            name = next_sprint_name(self.sprint_key(), [s.name for s in universe.sprints])
            return self._write_new_sprint(universe, name)

    def _write_new_sprint(self, universe, name):
        sprint = Sprint(name=name)
        updated = SprintsFile(sprints=[*universe.sprints, sprint])
        self._write(
            schema_check.sprints_file_path(self._project_root),
            _render_sprints(updated),
            f"sprint {_one_line(name)} create",
        )
        return sprint

    # -- health ---------------------------------------------------------

    def health_check(self):
        try:
            universe = self._load_universe()
        except WorkItemError as exc:
            # Base class: an unreadable store is a routine problem that must
            # report ok=False, not raise.
            return HealthStatus(ok=False, detail=str(exc))
        return HealthStatus(ok=True, detail=f"{len(universe.items)} item(s), {len(universe.milestones)} milestone(s)")
