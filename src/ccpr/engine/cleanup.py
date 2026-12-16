"""Which files of closed runs and closed inbox entries `ccpr cleanup` removes, and the removal.

The candidates come from the `HEAD` tree, never from the disk: a file that is not committed is
never listed, and a file that differs from `HEAD` stays. A file goes only when it is clearly
one ccpr wrote for a closed run or a closed entry; anything else in these directories stays and
is named with the reason.

Scanned: `.ccpr-state/runs/`, `.ccpr-state/inbox/entries/` and the report directories
`.ccpr-docs/{reviews,retros,bugfix,releases,publications,test-env}`, direct children only.
`.ccpr-state/inbox/rejected/` is never touched (its `.md` files are only counted), and nothing
else under `.ccpr-docs/` or `.ccpr-state/` is read.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

from .. import paths as ccpr_paths
from ..schema import document
from ..schema.inbox import InboxEntry
from ..schema.recipe import ID_PATTERN as RUN_ID_PATTERN
from ..schema.run import RunState
from . import gitops

RUNS_DIR = ".ccpr-state/runs"
ENTRIES_DIR = ".ccpr-state/inbox/entries"
REJECTED_DIR = ".ccpr-state/inbox/rejected"
REPORT_DIRS = tuple(
    f".ccpr-docs/{name}" for name in ("reviews", "retros", "bugfix", "releases", "publications", "test-env")
)
_SCANNED_DIRS = (RUNS_DIR, ENTRIES_DIR, *REPORT_DIRS)
_RELEASE_NOTES_SUFFIX = "-release-notes.md"
_GITKEEP = ".gitkeep"
_REMOVABLE_STATUS = (" D", "D ")  # deleted on disk, or deleted in the index
_INDEX_DELETED = "D "
_STILL_ON_DISK_REASON = "removed from git's index but still on disk; commit that removal or `git add` it back"
_SYMLINK_MODE = "120000"
_GITLINK_MODE = "160000"
_ENTRY_SUFFIX = ".md"
_ABANDON_HINT = "`ccpr runs abandon` removes it"
ASSUME_UNCHANGED_REASON = (
    "marked assume-unchanged, so git hides edits to it; clear the flag with "
    "`git update-index --no-assume-unchanged` on it"
)
SKIP_WORKTREE_REASON = (
    "marked skip-worktree (or outside a sparse checkout), so git hides it; clear the flag with "
    "`git update-index --no-skip-worktree` on it, or `git sparse-checkout disable`"
)
_HIDDEN_REASONS = {"h": ASSUME_UNCHANGED_REASON, "S": SKIP_WORKTREE_REASON, "s": SKIP_WORKTREE_REASON}
_HIDDEN_RUN = "is hidden from `git status`"

REMOVAL_SUBJECT = "chore(ccpr): cleanup closed runs and inbox entries"


class CleanupError(gitops.GitError):
    """The removal commit failed; nothing was removed."""


@dataclass(frozen=True)
class Kept:
    """A file (or directory) that stays. `expected` is a stay nobody needs to be told about: an open run,
    an open entry, release notes."""

    path: str
    reason: str
    expected: bool = False


@dataclass
class Plan:
    """What `plan()` found. `runs`, `reports` and `entries` are the paths to remove, by kind."""

    runs: list = field(default_factory=list)
    reports: list = field(default_factory=list)
    entries: list = field(default_factory=list)
    run_ids: list = field(default_factory=list)  # the closed runs whose file is in `runs`
    kept: list = field(default_factory=list)  # Kept
    open_runs: list = field(default_factory=list)
    rejected_count: int = 0

    @property
    def removable(self):
        return sorted([*self.runs, *self.reports, *self.entries])


def plan(project_root):
    """The `Plan` for the project at `project_root`; a repository without commits has nothing to remove."""
    root = Path(project_root)
    result = Plan()
    try:
        gitops.rev_parse_head(root)
    except gitops.GitError:
        return result
    tracked = _tracked(root)
    result.rejected_count = sum(
        1 for mode, path in tracked if _parent(path) == REJECTED_DIR and path.endswith(_ENTRY_SUFFIX)
    )
    dirty = _dirty(root)
    hidden = _hidden(root)
    unsafe = _unsafe_directories(root)
    for directory, reason in unsafe.items():
        result.kept.append(Kept(directory, reason))
    scanned = [(mode, path) for mode, path in tracked if _scan_dir(path) not in (None, *unsafe)]
    context = _Context(root, dirty, unsafe, hidden)
    runs = _read_runs(context, scanned, result)
    for mode, path in scanned:
        directory = _scan_dir(path)
        if directory == RUNS_DIR:
            _classify_run_file(context, runs, mode, path, result)
        elif directory == ENTRIES_DIR:
            _classify_entry(context, mode, path, result)
        else:
            _classify_report(context, runs, mode, path, result)
    return result


def remove(project_root, plan_):
    """Delete the files of `plan_` and commit them in one commit; returns the commit's SHA.
    Raises `CleanupError` (nothing was removed) when the commit fails, and lets a `GitCleanupError`
    through: the files could not be put back, so its message names the way on."""
    try:
        gitops.commit_removals(project_root, plan_.removable, _message(plan_))
    except gitops.GitCleanupError:
        raise
    except gitops.GitError as exc:
        reason = gitops.first_stderr_line(exc.stderr or str(exc))
        raise CleanupError(f"{reason} -- nothing was removed", stderr=exc.stderr) from exc
    return gitops.rev_parse_head(project_root)


def _message(plan_):
    lines = [
        REMOVAL_SUBJECT,
        "",
        f"runs: {len(plan_.runs)}, report files: {len(plan_.reports)}, inbox entries: {len(plan_.entries)}",
    ]
    if plan_.run_ids:
        lines += ["", "run files removed:", *_wrapped(plan_.run_ids)]
    return "\n".join(lines)


def _wrapped(names, width=100):
    lines, line = [], ""
    for name in names:
        if line and len(line) + len(name) + 1 > width:
            lines.append(line)
            line = ""
        line = f"{line} {name}" if line else name
    return [*lines, line]


@dataclass
class _Context:
    root: Path
    dirty: dict  # path -> two-letter status code
    unsafe: dict  # directory -> reason
    hidden: dict  # path -> why `git status` cannot show a change of it (assume-unchanged, skip-worktree)


def _parent(path):
    return path.rpartition("/")[0]


def _scan_dir(path):
    """The scanned directory `path` lies under (at any depth), or `None`."""
    for directory in _SCANNED_DIRS:
        if path.startswith(directory + "/"):
            return directory
    return None


def _tracked(root):
    fields = gitops.run_nul(root, ["ls-tree", "-r", "-z", "HEAD", "--", REJECTED_DIR, *_SCANNED_DIRS], literal=True)
    listing = []
    for entry in fields:
        meta, _tab, path = entry.partition("\t")
        listing.append((meta.split(" ", 1)[0], path))
    return listing


def _dirty(root):
    """Path -> status code of every tracked file under the scanned directories that is not clean."""
    entries = gitops.run_nul(
        root,
        ["status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=no", "--", *_SCANNED_DIRS],
        literal=True,
    )
    return {entry[3:]: entry[:2] for entry in entries}


def _hidden(root):
    """Path -> reason, for every tracked file under the scanned directories that git hides from `git status`:
    one `ls-files -v` for all of them (its tag is lowercase for assume-unchanged, `S` for skip-worktree)."""
    entries = gitops.run_nul(root, ["ls-files", "-v", "-z", "--", *_SCANNED_DIRS], literal=True)
    return {entry[2:]: _HIDDEN_REASONS[entry[0]] for entry in entries if entry[0] in _HIDDEN_REASONS}


def _unsafe_directories(root):
    unsafe = {}
    for directory in _SCANNED_DIRS:
        try:
            ccpr_paths.verify_dir_chain(root, *directory.split("/"))
        except ccpr_paths.UnsafeStatePathError as exc:
            unsafe[directory] = (
                f"{exc.path.relative_to(root).as_posix()} is a symlink or not a directory, not followed; "
                "restore the committed directory"
            )
    return unsafe


def _link_or_changed(context, mode, path):
    """The reason a file stays whatever kind it is (a link, a change not committed), or `None`."""
    if mode in (_SYMLINK_MODE, _GITLINK_MODE):
        return "a symlink or submodule, not touched"
    if (hidden := context.hidden.get(path)) is not None:
        return hidden
    code = context.dirty.get(path)
    if code == _INDEX_DELETED and os.path.lexists(context.root / path):
        return _STILL_ON_DISK_REASON
    if code is not None and code not in _REMOVABLE_STATUS:
        return "changed since the last commit; commit or restore it first"
    return None


def _load(context, path, cls, *, entry=False):
    """The loaded document of a tracked file, or `None` when it does not load. Read from the disk, or
    from `HEAD` when the file is gone from the disk."""
    full = context.root / path
    if os.path.lexists(full):
        if entry:
            result = document.load_inbox_entry_document(full)
        else:
            result = document.load_markdown_document(full, cls, no_follow_symlink=True)
    else:
        try:
            raw = gitops.show_head_content(context.root, path)
        except UnicodeDecodeError:
            return None
        result = document.load_markdown_text(raw or "", cls, file=path)
    return result.document if result.ok else None


@dataclass
class _Runs:
    blocking: dict  # run id -> what keeps its files ("is open", "does not load", ...)
    known: set  # every run id with a file in `HEAD` or on the disk


def _read_runs(context, scanned, result):
    """The `_Runs` of every run file in the `HEAD` tree and on the disk: which ones are not closed."""
    names = {}  # run id -> (mode, path) or None for a file not in HEAD
    for mode, path in scanned:
        if _scan_dir(path) == RUNS_DIR and _run_id_of(path):
            names[_run_id_of(path)] = (mode, path)
    runs_dir = context.root / RUNS_DIR
    if RUNS_DIR not in context.unsafe and runs_dir.is_dir():
        for file in runs_dir.glob("*.md"):
            if RUN_ID_PATTERN.fullmatch(file.stem):
                names.setdefault(file.stem, (None, f"{RUNS_DIR}/{file.name}"))
    blocking, open_ids = {}, []
    for run_id, (mode, path) in names.items():
        if mode in (_SYMLINK_MODE, _GITLINK_MODE):
            blocking[run_id] = "is a symlink or submodule"
        elif (state := _load(context, path, RunState)) is None:
            blocking[run_id] = "does not load"
        elif state.status == "open":
            blocking[run_id] = "is open"
            open_ids.append(run_id)
        elif path in context.hidden:
            blocking[run_id] = _HIDDEN_RUN
        elif _link_or_changed(context, mode, path):
            blocking[run_id] = "has uncommitted changes"
    result.open_runs = sorted(open_ids)
    return _Runs(blocking, set(names))


def _run_id_of(path):
    stem = path.rpartition("/")[2].removesuffix(_ENTRY_SUFFIX)
    return stem if path.endswith(_ENTRY_SUFFIX) and RUN_ID_PATTERN.fullmatch(stem) else None


def _classify_run_file(context, runs, mode, path, result):
    name = path.rpartition("/")[2]
    if name == _GITKEEP:
        return
    run_id = _run_id_of(path)
    if run_id is None or _parent(path) != RUNS_DIR:
        result.kept.append(Kept(path, "not a run file"))
    elif (why := runs.blocking.get(run_id)) is not None:
        if why == "is open":
            result.kept.append(Kept(path, "run is open", expected=True))
        elif why == "does not load":
            result.kept.append(Kept(path, f"does not load; {_ABANDON_HINT}"))
        else:
            result.kept.append(Kept(path, _link_or_changed(context, mode, path)))
    else:
        result.runs.append(path)
        result.run_ids.append(run_id)


def _classify_entry(context, mode, path, result):
    name = path.rpartition("/")[2]
    if name == _GITKEEP:
        return
    if _parent(path) != ENTRIES_DIR or not name.endswith(_ENTRY_SUFFIX):
        result.kept.append(Kept(path, "not an inbox entry"))
    elif (reason := _link_or_changed(context, mode, path)) is not None:
        result.kept.append(Kept(path, reason))
    elif (entry := _load(context, path, InboxEntry, entry=True)) is None:
        result.kept.append(Kept(path, "does not load; `ccpr inbox` names the problem"))
    elif entry.status == "open":
        result.kept.append(Kept(path, "entry is open", expected=True))
    else:
        result.entries.append(path)


def _classify_report(context, runs, mode, path, result):
    name = path.rpartition("/")[2]
    if name == _GITKEEP:
        return
    if name.endswith(_RELEASE_NOTES_SUFFIX):
        result.kept.append(Kept(path, "release notes stay", expected=True))
    elif (reason := _link_or_changed(context, mode, path)) is not None:
        result.kept.append(Kept(path, reason))
    elif _scan_dir(path) != _parent(path):
        result.kept.append(Kept(path, "in a subdirectory, not written by ccpr"))
    else:
        _classify_by_run(runs, path, name, result)


def _classify_by_run(runs, path, name, result):
    owners = [name[:i] for i, char in enumerate(name) if char == "-" and name[:i] in runs.known]
    if not owners:
        result.kept.append(Kept(path, "no run file for it; `git rm` removes it if you do not need it"))
        return
    blocked = [(owner, runs.blocking[owner]) for owner in owners if owner in runs.blocking]
    if not blocked:
        result.reports.append(path)
        return
    owner, why = blocked[0]
    result.kept.append(Kept(path, f"run {owner} {why}", expected=all(w == "is open" for _o, w in blocked)))
