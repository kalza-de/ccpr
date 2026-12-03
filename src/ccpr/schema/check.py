"""File-kind derivation and validation, backing `ccpr check`.

File-kind derivation rule (location/name based):

- `ccpr.config.yml` (by filename, anywhere) -> project config.
- `<...>/recipes/<name>.md` (direct child of a `recipes/` dir) -> recipe.
- `<...>/agents/<name>.md` (direct child of an `agents/` dir) -> agent.
- `<...>/regulatory/<name>.md` (direct child of a `regulatory/` dir) -> regulatory pack
  (schema only; the cross-file rules run in `ccpr check` without a path).
- `<...>/phases/<phase-id>/manifest.md` -> phase manifest.
- `<...>/phases/<phase-id>/<anything-else>.md` -> step file.
- `<...>/.ccpr-state/runs/<run-id>.md` -> run state.
- `<...>/.ccpr-state/inbox/entries/<id>.md` -> inbox entry.
- `<...>/.ccpr-state/inbox/incoming/<name>.md` -> inbox entry.
- Anything else -> unknown kind (reported as a check issue, not a crash).

Run files, inbox entries and work items live under `.ccpr-state/`, so
`discover_default_files()` does not scan them; an explicit
`ccpr check <path>` still validates them via the rule above.
"""

from dataclasses import dataclass, field
from pathlib import Path

from .. import paths as ccpr_paths
from . import document
from .config import ProjectConfig
from .inbox import InboxEntry
from .phase import PhaseManifest
from .recipe import Recipe
from .regulatory import RegulatoryPack
from .run import RunState
from .sections import QUESTIONS_HEADING, section_entries
from .workitem import MilestonesFile, SprintsFile, dependency_problems

CONFIG_FILENAME = "ccpr.config.yml"
DEFAULT_SCAN_DIRS = ("recipes", "phases", "agents")

STATE_DIRNAME = ccpr_paths.STATE_DIRNAME
WORKITEMS_DIRNAME = "workitems"
MILESTONES_FILENAME = "milestones.yml"
SPRINTS_FILENAME = "sprints.yml"


class UnknownKindError(Exception):
    """Raised when a file's kind can't be derived from its location/name."""


def derive_kind(path):
    """Return the file-kind slug for `path`. Raises UnknownKindError."""
    if path.name == CONFIG_FILENAME:
        return "config"
    if path.name == MILESTONES_FILENAME and path.parent.name == STATE_DIRNAME:
        return "milestones-file"
    if path.name == SPRINTS_FILENAME and path.parent.name == STATE_DIRNAME:
        return "sprints-file"

    if path.suffix != ".md":
        raise UnknownKindError(f"cannot determine file kind for {path}")

    if path.parent.name == "recipes":
        return "recipe"
    if path.parent.name == "agents":
        return "agent"
    if path.parent.name == "regulatory":
        return "regulatory-pack"
    if path.parent.parent.name == "phases":
        return "phase-manifest" if path.name == "manifest.md" else "step"
    if path.parent.name == "runs" and path.parent.parent.name == ".ccpr-state":
        return "run"
    if (
        path.parent.name in ("entries", "incoming")
        and path.parent.parent.name == "inbox"
        and path.parent.parent.parent.name == ".ccpr-state"
    ):
        return "inbox-entry"
    if path.parent.name == WORKITEMS_DIRNAME and path.parent.parent.name == STATE_DIRNAME:
        return "work-item"

    raise UnknownKindError(f"cannot determine file kind for {path}")


_LOADERS = {
    "recipe": lambda path: document.load_markdown_document(path, Recipe),
    "phase-manifest": lambda path: document.load_markdown_document(path, PhaseManifest),
    "step": document.load_step_document,
    "agent": document.load_agent_document,
    # no_follow_symlink: a project pack is read by the gate the same way.
    "regulatory-pack": lambda path: document.load_markdown_document(path, RegulatoryPack, no_follow_symlink=True),
    "config": lambda path: document.load_yaml_document(path, ProjectConfig),
    # no_follow_symlink: a run/inbox file can be a leaf symlink delivered by a hostile merge.
    "run": lambda path: document.load_markdown_document(path, RunState, no_follow_symlink=True),
    "inbox-entry": lambda path: document.load_markdown_document(path, InboxEntry, no_follow_symlink=True),
    "work-item": document.load_work_item_document,
    "milestones-file": lambda path: document.load_yaml_document(path, MilestonesFile, no_follow_symlink=True),
    "sprints-file": lambda path: document.load_yaml_document(path, SprintsFile, no_follow_symlink=True),
}


def check_file(path):
    """Validate one file. Returns a list of `Issue`s (empty = valid)."""
    try:
        kind = derive_kind(path)
    except UnknownKindError as exc:
        return [document.Issue(str(path), "<kind>", str(exc))]

    if kind == "inbox-entry" and path.parent.name == "entries":
        return document.load_inbox_entry_document(path).issues
    return _LOADERS[kind](path).issues


def discover_default_files(data_root):
    """All Markdown files under the data root's recipes/, phases/ and agents/."""
    data_root = Path(data_root)
    files = []
    for sub in DEFAULT_SCAN_DIRS:
        base = data_root / sub
        if base.is_dir():
            files.extend(sorted(base.rglob("*.md")))
    return files


def workitems_dir(project_root):
    return Path(project_root) / STATE_DIRNAME / WORKITEMS_DIRNAME


def discover_work_item_files(project_root):
    """Every `.ccpr-state/workitems/*.md` file, sorted.

    Never traverses a symlinked `.ccpr-state` or `workitems/`
    (`verify_state_dir()` checks the whole ancestor chain): a symlink
    would otherwise make `glob()` list whatever directory it points at
    as the project's backlog. `load_work_items()` reports that as an
    issue; this function only refuses to walk into it.
    """
    try:
        directory = ccpr_paths.verify_state_dir(project_root, WORKITEMS_DIRNAME)
    except ccpr_paths.UnsafeStatePathError:
        return []
    if not directory.is_dir():
        return []
    return sorted(directory.glob("*.md"))


def milestones_file_path(project_root):
    return Path(project_root) / STATE_DIRNAME / MILESTONES_FILENAME


def sprints_file_path(project_root):
    return Path(project_root) / STATE_DIRNAME / SPRINTS_FILENAME


@dataclass
class WorkItemsLoadResult:
    """Result of `load_work_items()`: only cleanly parsed entries end up in
    `items`/`bodies`/`milestones`; `issues` lists every problem, per-file
    or cross-file.
    """

    items: dict  # id -> WorkItem
    bodies: dict  # id -> Markdown body
    milestones: list  # Milestone
    issues: list  # document.Issue
    sprints: list = field(default_factory=list)  # Sprint


def load_work_items(project_root):
    """Load every work-item file plus the milestones file under
    `project_root/.ccpr-state` and check the cross-file rules a single
    schema can't see: dangling `parent`/`milestone` references, unknown or cyclic `depends_on`, a
    `parent` that isn't an epic, duplicate milestone names.

    Used by `ccpr check` (reports every issue) and by the `files`
    work-item provider (raises on any issue), since humans hand-edit
    these files and no caller may silently tolerate a mistake.
    """
    issues = []
    items = {}
    bodies = {}
    paths_by_id = {}

    try:
        ccpr_paths.verify_state_dir(project_root)
    except ccpr_paths.UnsafeStatePathError as exc:
        # Nothing under .ccpr-state can be trusted if it isn't a real
        # directory: report once and stop.
        issues.append(document.Issue(str(exc.path), "<kind>", exc.reason))
        return WorkItemsLoadResult(items=items, bodies=bodies, milestones=[], issues=issues)

    try:
        ccpr_paths.verify_state_dir(project_root, WORKITEMS_DIRNAME)
    except ccpr_paths.UnsafeStatePathError as exc:
        # Never traversed (see discover_work_item_files()); reported
        # here so callers see it instead of a silent empty store.
        issues.append(document.Issue(str(exc.path), "<kind>", exc.reason))
    else:
        for path in discover_work_item_files(project_root):
            result = document.load_work_item_document(path)
            issues.extend(result.issues)
            if result.ok:
                items[result.document.id] = result.document
                bodies[result.document.id] = result.body or ""
                paths_by_id[result.document.id] = path

    milestones_path = milestones_file_path(project_root)
    milestones = []
    if milestones_path.is_file():
        milestones_result = document.load_yaml_document(milestones_path, MilestonesFile, no_follow_symlink=True)
        issues.extend(milestones_result.issues)
        if milestones_result.ok:
            milestones = milestones_result.document.milestones

    seen_milestone_names = set()
    for i, milestone in enumerate(milestones):
        if milestone.name in seen_milestone_names:
            issues.append(
                document.Issue(
                    str(milestones_path), f"milestones[{i}].name", f"duplicate milestone name {milestone.name!r}"
                )
            )
        seen_milestone_names.add(milestone.name)
    milestone_names = {m.name for m in milestones}

    sprints_path = sprints_file_path(project_root)
    sprints = []
    if sprints_path.is_file():
        sprints_result = document.load_yaml_document(sprints_path, SprintsFile, no_follow_symlink=True)
        issues.extend(sprints_result.issues)
        if sprints_result.ok:
            sprints = sprints_result.document.sprints

    seen_sprint_names = set()
    for i, sprint in enumerate(sprints):
        if sprint.name in seen_sprint_names:
            issues.append(
                document.Issue(str(sprints_path), f"sprints[{i}].name", f"duplicate sprint name {sprint.name!r}")
            )
        seen_sprint_names.add(sprint.name)

    for item_id, item in items.items():
        file = str(paths_by_id[item_id])
        if item.parent is not None:
            parent = items.get(item.parent)
            if parent is None:
                issues.append(
                    document.Issue(file, "parent", f"parent {item.parent!r} does not exist or is invalid on disk")
                )
            elif parent.type != "epic":
                issues.append(document.Issue(file, "parent", f"{item.parent!r} is not an epic (type={parent.type!r})"))
        if item.milestone is not None and item.milestone not in milestone_names:
            issues.append(document.Issue(file, "milestone", f"references unknown milestone {item.milestone!r}"))
        if item.sprint is not None and item.sprint not in seen_sprint_names:
            issues.append(document.Issue(file, "sprint", f"references unknown sprint {item.sprint!r}"))

    for item_id, item in items.items():
        open_questions = section_entries(bodies[item_id], QUESTIONS_HEADING)
        if item.state == "ready" and open_questions:
            issues.append(
                document.Issue(
                    str(paths_by_id[item_id]),
                    "state",
                    f"is 'ready' but has {len(open_questions)} open question(s) under `{QUESTIONS_HEADING}` -- "
                    "answer them (move to `## Answered Questions`) or set the item back to 'open'",
                )
            )
    for problem in dependency_problems({item_id: item.depends_on for item_id, item in items.items()}):
        issues.append(document.Issue(str(paths_by_id[problem.item_id]), "depends_on", problem.reason))

    return WorkItemsLoadResult(items=items, bodies=bodies, milestones=milestones, issues=issues, sprints=sprints)
