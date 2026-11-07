"""The inbox: a drop zone for findings an agent makes outside its own assignment
(filing side: `src/ccpr/data/agents/code-reviewer.md`).

Agents only create one file per finding in `.ccpr-state/inbox/incoming/<name>.md`
(frontmatter per `ccpr.schema.inbox.InboxEntry`). `ingest()` is the only reader
of `incoming/`: it promotes a file to a validated, deduplicated
`.ccpr-state/inbox/entries/<fingerprint>.md`, or moves it to
`rejected/<name>.md` with a `<name>.md.reason` file, so nothing is silently
lost. The inbox only collects and shows findings; it blocks a gate only when
a recipe declares the `inbox` criterion (`ccpr.engine.gate`), which fails while
an entry is open or a finding waits in `incoming/`
(see docs/adr/0004-run-state-flow-and-gate-engine.md).

Fingerprint: sha256 of `f"{kind}\\n{location}\\n{summary}"` after `_normalize()`
(whitespace collapsed) and after an over-long summary was truncated to
`SUMMARY_MAX_LENGTH` characters including a trailing `…` (the full text is kept
at the start of the entry body), first 16 hex chars. The entry id is the
fingerprint, so "does it exist" is one stat(); an agent-supplied `fingerprint` field is ignored.

Crash safety: the target write always happens before the incoming file is
removed, so a crash leaves it for the next `ingest()` and re-running converges
to one entry per fingerprint. In the crash window between the two, `occurrences`
can overcount by one; the entry is never duplicated or lost.

Hostile input: `incoming/` is untrusted. Symlinks are never followed and
FIFOs/devices are refused (one pinned descriptor in `saferead`, no
check-then-open window). An unexpected error on one file rejects that file and
continues with the batch. A new entry is written to a temp file and hard-linked
into place (`os.link`), so an entry path never holds a partial file; racing
`ingest()` calls: the loser's link fails and it counts as a duplicate.

Commits: `ingest()` commits everything uncommitted under `entries/` and
`rejected/` in one commit, leftovers of an earlier failed commit included, plus
the tracked `incoming/` files it removed (`incoming/` itself holds agent-written,
git-ignored files, see `install.layout`); `set_status()` commits its entry. `mark_seen()` is local (git common
dir) and never committed.
"""

from ..errors import EngineError
import dataclasses
import hashlib
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from .. import paths as ccpr_paths
from .. import saferead
import yaml
from ..schema import document
from ..schema.inbox import SUMMARY_MAX_LENGTH, InboxEntry
from ..schema.loader import dump_dataclass
from .. import atomic
from ..text_safety import sanitize_for_terminal
from . import gitops

INBOX_SUBDIR = Path(".ccpr-state") / "inbox"
INCOMING_SUBDIR = INBOX_SUBDIR / "incoming"
ENTRIES_SUBDIR = INBOX_SUBDIR / "entries"
REJECTED_SUBDIR = INBOX_SUBDIR / "rejected"

MAX_INCOMING_SIZE = 64 * 1024  # 64 KiB
FINGERPRINT_LENGTH = 16
_ENTRY_ID_RE = re.compile(rf"^[0-9a-f]{{{FINGERPRINT_LENGTH}}}$")

CHECK_ENTRIES_COMMAND = f"`ccpr check {ENTRIES_SUBDIR.as_posix()}`"

_LAST_SEEN_SUBPATH = Path("ccpr") / "inbox-last-seen"  # under the git common dir, never committed


class EntryNotFoundError(EngineError):
    """No inbox entry exists for a given id."""


class InboxEntryError(EngineError):
    """An entry mutation would produce a schema-invalid entry."""


@dataclass
class IngestOutcome:
    """What happened to one file found in `incoming/`."""

    name: str  # the incoming file's original name
    status: Literal["created", "duplicate", "rejected", "skipped"]
    entry_id: str | None = None  # entries/<entry_id>.md, set for created/duplicate
    reason: str | None = None  # why, set for rejected/skipped


@dataclass
class IngestResult:
    outcomes: list[IngestOutcome]

    @property
    def created(self):
        return [o for o in self.outcomes if o.status == "created"]

    @property
    def duplicates(self):
        return [o for o in self.outcomes if o.status == "duplicate"]

    @property
    def rejected(self):
        return [o for o in self.outcomes if o.status == "rejected"]

    @property
    def skipped(self):
        return [o for o in self.outcomes if o.status == "skipped"]


class InboxCommitError(EngineError):
    """The inbox files an `ingest()` wrote could not be committed."""


class InboxUnreadableError(EngineError):
    """`incoming/` exists but cannot be read, so `ingest()` cannot tell what is pending."""


def ingest(project_root):
    """Process every file currently in `incoming/` (rules in the module docstring),
    then commit whatever is uncommitted under `entries/` and `rejected/` (leftovers
    of an earlier failed commit included, also when `incoming/` is empty) together
    with the tracked `incoming/` files it removed.

    Per-file problems never raise: they are outcomes. A missing `incoming/` has
    no outcomes; an unreadable one (`unreadable_paths()`) raises
    `InboxUnreadableError` before anything is done. A symlinked
    `entries`/`rejected` can't be written to safely, so every pending file is
    reported `skipped` and left untouched. Raises `InboxCommitError` (naming the
    stranded files and the fix) if the commit fails.
    """
    project_root = Path(project_root)
    if INCOMING_SUBDIR.as_posix() in unreadable_paths(project_root):
        raise InboxUnreadableError(
            f"cannot read {INCOMING_SUBDIR.as_posix()} -- repair it; nothing was ingested"
        )
    result = _ingest_incoming(project_root)
    _commit_inbox(project_root, result)
    return result


def _commit_inbox(project_root, result):
    """Commit everything uncommitted under `entries/` and `rejected/` and the
    deletions of tracked `incoming/` files (this call's and any earlier one's).
    """
    try:
        for part in ("entries", "rejected"):
            ccpr_paths.verify_state_dir(project_root, "inbox", part)
    except ccpr_paths.UnsafeStatePathError:
        return
    message = (
        f"chore(ccpr): inbox ingest\n\ncreated: {len(result.created)}\n"
        f"duplicates: {len(result.duplicates)}\nrejected: {len(result.rejected)}"
    )
    try:
        # A deleted path is one that is gone from disk; an untracked incoming file (a skipped one) is not ours to commit.
        deleted_incoming = [
            path
            for path in gitops.uncommitted_paths(project_root, [INCOMING_SUBDIR])
            if not (project_root / path).exists()
        ]
        gitops.commit_changes(project_root, [ENTRIES_SUBDIR, REJECTED_SUBDIR, *deleted_incoming], message)
    except gitops.GitError as exc:
        stranded = ", ".join(getattr(exc, "paths", None) or ["the files it wrote"])
        raise InboxCommitError(
            f"the inbox files {stranded} could not be committed: {exc} -- "
            "run `ccpr inbox ingest` again once git works"
        ) from exc


def _ingest_incoming(project_root):
    """The `IngestResult` of everything currently in `incoming/`."""
    try:
        incoming_dir = ccpr_paths.verify_state_dir(project_root, "inbox", "incoming")
    except ccpr_paths.UnsafeStatePathError:
        return IngestResult(outcomes=[])
    if not incoming_dir.is_dir():
        return IngestResult(outcomes=[])

    incoming_paths = sorted(incoming_dir.iterdir())
    if not incoming_paths:
        return IngestResult(outcomes=[])

    try:
        entries_dir = ccpr_paths.verify_state_dir(project_root, "inbox", "entries", create=True)
        rejected_dir = ccpr_paths.verify_state_dir(project_root, "inbox", "rejected", create=True)
    except ccpr_paths.UnsafeStatePathError as exc:
        return IngestResult(outcomes=[IngestOutcome(p.name, "skipped", reason=str(exc)) for p in incoming_paths])

    outcomes = [_ingest_one(path, entries_dir, rejected_dir) for path in incoming_paths]
    return IngestResult(outcomes=outcomes)


def _ingest_one(path, entries_dir, rejected_dir):
    if path.suffix != ".md":
        return IngestOutcome(path.name, "skipped", reason="only *.md files are ingested")

    try:
        raw = saferead.read_text(path, MAX_INCOMING_SIZE)
    except saferead.UnsafeFileReadError as exc:
        if exc.size is not None:
            reason = f"exceeds the {MAX_INCOMING_SIZE}-byte incoming size cap (got {exc.size} bytes)"
            return _reject(path, rejected_dir, reason)
        if isinstance(exc.__cause__, UnicodeDecodeError):
            return _reject(path, rejected_dir, f"could not read file: {exc}")
        return IngestOutcome(path.name, "skipped", reason=f"could not open: {exc}")
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")

    # Isolated so an unexpected error rejects this file, not the whole batch.
    try:
        result = document.load_markdown_text(raw, InboxEntry, file=str(path))
    except Exception as exc:  # deliberately broad: per-file isolation
        return _reject(path, rejected_dir, f"unexpected error while parsing: {exc}")

    if not result.ok:
        reason = "; ".join(issue.format() for issue in result.issues)
        return _reject(path, rejected_dir, reason)

    entry = result.document
    timestamp_issue = _invalid_timestamp_reason(entry.timestamp)
    if timestamp_issue:
        return _reject(path, rejected_dir, timestamp_issue)

    return _accept(path, entry, result.body or "", entries_dir, rejected_dir)


def _reject(path, rejected_dir, reason):
    """Move `path` into `rejected/` unchanged, with a sibling `<name>.reason` file.

    The reason is written first, then the atomic rename, so a crash in between
    leaves the incoming file for a retry to redo both.
    """
    rejected_dir.mkdir(parents=True, exist_ok=True)
    reason_path = rejected_dir / f"{path.name}.reason"
    atomic.write_atomic(reason_path, reason + "\n")
    path.rename(rejected_dir / path.name)
    return IngestOutcome(path.name, "rejected", reason=reason)


def _accept(path, entry, body, entries_dir, rejected_dir):
    normalized, body = _truncate_summary(_normalize(entry), body)
    fingerprint = _fingerprint(normalized)
    entries_dir.mkdir(parents=True, exist_ok=True)
    entry_path = entries_dir / f"{fingerprint}.md"

    final = dataclasses.replace(normalized, fingerprint=fingerprint, occurrences=1)
    try:
        created = atomic.create_exclusive(entry_path, _render(final, body))
    except OSError as exc:
        # E.g. a filesystem without hard links: nothing is consumed, the file stays for a later ingest.
        return IngestOutcome(
            path.name, "skipped", reason=f"could not create entries/{fingerprint}.md (hard link failed?): {exc}"
        )
    if not created:
        # Existing entry, or another ingest() just won the race: a duplicate either way.
        if not _bump_occurrence(entry_path):
            return _reject(
                path,
                rejected_dir,
                f"existing entry entries/{fingerprint}.md is invalid on disk and could not be updated",
            )
        _remove_incoming(path)
        return IngestOutcome(path.name, "duplicate", entry_id=fingerprint)

    _remove_incoming(path)
    return IngestOutcome(path.name, "created", entry_id=fingerprint)


def _remove_incoming(path):
    path.unlink()


def _normalize(entry):
    """Trim whitespace, collapse the summary to one line, and force the fields a
    new entry always starts with, whatever the incoming file carried.
    """
    return dataclasses.replace(
        entry,
        location=entry.location.strip(),
        summary=" ".join(entry.summary.split()),
        status="open",
        occurrences=1,
        reference=None,
        reason=None,
        fingerprint=None,
    )


def _truncate_summary(entry, body):
    """Cut a summary over `SUMMARY_MAX_LENGTH` to the limit (the last character
    being `…`) and put the full text at the start of the body, so a filing that is
    too wordy loses no information and is not rejected.
    """
    if len(entry.summary) <= SUMMARY_MAX_LENGTH:
        return entry, body
    truncated = dataclasses.replace(entry, summary=entry.summary[: SUMMARY_MAX_LENGTH - 1] + "…")
    return truncated, f"{entry.summary}\n\n{body}" if body else f"{entry.summary}\n"


def _fingerprint(normalized):
    payload = f"{normalized.kind}\n{normalized.location}\n{normalized.summary}"
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return digest[:FINGERPRINT_LENGTH]


def _parse_iso8601(timestamp):
    """`datetime.fromisoformat()` accepting the `Z` UTC shorthand: native support
    only arrived in 3.11 and this project targets >=3.10. A quoted `timestamp`
    reaches here as text (unquoted ones are coerced by `ccpr.schema.loader`), so
    both forms must parse alike.
    """
    return datetime.fromisoformat(timestamp.replace("Z", "+00:00"))


def _invalid_timestamp_reason(timestamp):
    try:
        parsed = _parse_iso8601(timestamp)
    except (TypeError, ValueError):
        return f"timestamp: {timestamp!r} is not a valid ISO 8601 timestamp"
    if parsed.tzinfo is None:
        return f"timestamp: {timestamp!r} must include a UTC offset"
    return None


def _render(entry, body):
    yaml_text = yaml.safe_dump(dump_dataclass(entry), sort_keys=False, default_flow_style=False)
    return f"---\n{yaml_text}---\n{body}"


def _bump_occurrence(entry_path):
    """Increment `occurrences` on an existing entry.

    Returns `False`, writing nothing, if the entry on disk fails validation (a
    hand-edit or corruption must not take down the batch).

    Leaf symlinks are refused (`no_follow_symlink=True`): otherwise a bump would
    read the symlink target and `atomic.write_atomic()` would replace the symlink
    with a real file carrying outside content.
    """
    result = document.load_markdown_document(entry_path, InboxEntry, no_follow_symlink=True)
    if not result.ok:
        return False
    entry = result.document
    updated = dataclasses.replace(entry, occurrences=entry.occurrences + 1)
    atomic.write_atomic(entry_path, _render(updated, result.body or ""))
    return True


def unreadable_paths(project_root):
    """The repo-relative paths of the inbox directories that cannot be read, in the
    order entries, incoming. A directory is unreadable when something exists at its
    path and it is a symlink (or behind one), not a directory, cannot be listed, or
    lacks read or search permission (a directory that lists fine can still hold
    files that cannot be opened). A path that does not exist at all is not
    unreadable: it means empty.
    """
    return [subdir.as_posix() for subdir in (ENTRIES_SUBDIR, INCOMING_SUBDIR) if _is_unreadable(project_root, subdir.name)]


def _is_unreadable(project_root, name):
    try:
        directory = ccpr_paths.verify_state_dir(project_root, "inbox", name)
    except (ccpr_paths.UnsafeStatePathError, OSError):
        return True
    try:
        # Not `Path.glob`: it swallows a PermissionError and would read as empty.
        # `_scan_entries` still globs, so this check is what catches that case.
        with os.scandir(directory):
            pass
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return not os.access(directory, os.R_OK | os.X_OK)


def _scan_entries(project_root):
    """`(entries, invalid)` from one pass over `entries/`: the entries that load, and
    the repo-relative paths of the files that do not, both in file-name order.

    A name matching `*.md` is invalid when `document.load_inbox_entry_document`
    refuses it (unreadable, not UTF-8, bad frontmatter, bad YAML, schema, a
    `fingerprint` that is missing or differs from the file name, a symlink, a
    FIFO, a directory) and is never read through a symlink. Other names are not
    entries and are ignored. A missing directory is empty; an unreadable one
    (`unreadable_paths()` names it) yields nothing, as its files would all fail
    to open for that one cause.
    """
    try:
        entries_dir = ccpr_paths.verify_state_dir(project_root, "inbox", "entries")
    except (ccpr_paths.UnsafeStatePathError, OSError):
        # Nothing to read here, not raised: callers have no try/except. That the
        # directory is unreadable is reported by `unreadable_paths()`.
        return [], []
    if not entries_dir.is_dir() or _is_unreadable(project_root, ENTRIES_SUBDIR.name):
        return [], []
    entries = []
    invalid = []
    for path in sorted(entries_dir.glob("*.md")):
        result = document.load_inbox_entry_document(path)
        if result.ok:
            entries.append(result.document)
        else:
            invalid.append((ENTRIES_SUBDIR / path.name).as_posix())
    return entries, invalid


def list_entries(project_root, status=None):
    """Every valid entry under `entries/`, optionally filtered by `status`."""
    entries, _ = _scan_entries(project_root)
    if status is not None:
        entries = [e for e in entries if e.status == status]
    return entries


def counts(project_root):
    """`{'open': n, 'high': n, 'new': n, 'incoming': n}`. The first three are over
    the valid `entries/*.md`; 'incoming' counts the `.md` files still waiting in
    `incoming/` (read-only: names only, nothing is opened or moved).

    'open'/'high' count open entries only. 'new' counts open entries filed after
    the last-seen marker (`mark_seen()`); with no marker, every open entry is
    new. Raises `InboxEntryError` for an unparseable or offset-less marker.

    A directory that cannot be read counts as empty here; `unreadable_paths()`
    names it, and the key 'unreadable' (that list) is added only when it is not
    empty. The key 'invalid' lists the files in `entries/` that are not valid
    entries (`_scan_entries()`), also only when not empty. A healthy inbox keeps
    its four keys.
    """
    return _counts(project_root, *_scan_entries(project_root))


def _counts(project_root, entries, invalid):
    open_entries = [e for e in entries if e.status == "open"]
    marker = _read_last_seen(project_root)

    if marker is None:
        new_count = len(open_entries)
    else:
        issue = _invalid_timestamp_reason(marker)
        if issue:
            raise InboxEntryError(f"last-seen marker: {issue}")
        marker_ts = _parse_iso8601(marker)
        new_count = sum(1 for e in open_entries if _parse_iso8601(e.timestamp) > marker_ts)

    result = {
        "open": len(open_entries),
        "high": sum(1 for e in open_entries if e.severity == "high"),
        "new": new_count,
        "incoming": _count_incoming(project_root),
    }
    if unreadable := unreadable_paths(project_root):
        result["unreadable"] = unreadable
    if invalid:
        result["invalid"] = invalid
    return result


def open_backlog(project_root):
    """`(open_ids, waiting, unreadable, invalid)`: the fingerprints of the open
    entries, the number of files waiting in `incoming/`, the paths
    `unreadable_paths()` names and the invalid files in `entries/`, all from one
    scan. The inbox is empty exactly when there are no open entries, nothing
    waiting, nothing unreadable and nothing invalid; the `inbox` gate criterion and
    the `requires: [inbox-empty]` start condition both read it here, so neither
    reads a broken inbox as empty. Raises like `counts()`.
    """
    entries, invalid = _scan_entries(project_root)
    current = _counts(project_root, entries, invalid)
    open_ids = [e.fingerprint for e in entries if e.status == "open"]
    return open_ids, current["incoming"], current.get("unreadable", []), invalid


def _count_incoming(project_root):
    """Names ending in `.md` in `incoming/`, the filter `ingest` applies; 0 if the
    directory is missing, unsafe or unreadable (the last two are named by
    `unreadable_paths()`).
    """
    try:
        incoming_dir = ccpr_paths.verify_state_dir(project_root, "inbox", "incoming")
        return sum(1 for path in incoming_dir.iterdir() if path.suffix == ".md")
    except (ccpr_paths.UnsafeStatePathError, OSError):
        return 0


def unreadable_notice(counts):
    """The line telling that an inbox directory cannot be read, or `None` when all can."""
    if not counts.get("unreadable"):
        return None
    return f"inbox: cannot read {', '.join(counts['unreadable'])} -- repair it; the counts above may be too low"


def shown_paths(paths):
    """`paths` joined by `, ` for a plain-text message; file names are free text,
    so control characters are escaped.
    """
    return sanitize_for_terminal(", ".join(paths))


def invalid_problem(paths):
    """`invalid entry <paths> -- see why with <check>`: the start of the messages
    that name invalid entry files, so each points to the command that says why.
    """
    return f"invalid entry {shown_paths(paths)} -- see why with {CHECK_ENTRIES_COMMAND}"


def invalid_notice(counts):
    """The line telling that files in `entries/` are not valid entries, or `None`."""
    if not counts.get("invalid"):
        return None
    return f"inbox: {invalid_problem(counts['invalid'])}, then repair or delete it; the counts above may be too low"


def incoming_notice(counts):
    """The line telling that findings wait for `ingest`, or `None` when none do."""
    if not counts["incoming"]:
        return None
    return f"{counts['incoming']} incoming, not yet ingested -- run `ccpr inbox ingest`"


def _last_seen_path(project_root):
    return gitops.common_dir(project_root) / _LAST_SEEN_SUBPATH


def _read_last_seen(project_root):
    path = _last_seen_path(project_root)
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8").strip()


def mark_seen(project_root):
    """Record 'now' as the last time inbox counts were shown (local, never committed)."""
    atomic.write_atomic(_last_seen_path(project_root), datetime.now(timezone.utc).isoformat())


def _entry_path(project_root, entry_id):
    if not _ENTRY_ID_RE.fullmatch(entry_id):
        raise InboxEntryError(f"entry id must be {FINGERPRINT_LENGTH} lowercase hex characters, got {entry_id!r}")
    return Path(project_root) / ENTRIES_SUBDIR / f"{entry_id}.md"


def set_status(project_root, entry_id, status, *, reference=None, reason=None):
    """Move the open entry `entry_id` to a new `status` for later triage; a
    resolved entry is final (`InboxEntryError`, nothing written).

    `converted` requires `reference` (e.g. the resulting work-item id),
    `rejected` requires `reason`. Raises `EntryNotFoundError`, or
    `InboxEntryError` if the result fails `InboxEntry.validate()` (checked before
    writing), the entry is invalid on disk (including a symlinked entry file), or
    `.ccpr-state`/`inbox`/`entries` is a symlink -- a targeted mutation fails
    loudly instead of reading as "no such entry".
    """
    try:
        ccpr_paths.verify_state_dir(project_root, "inbox", "entries")
    except ccpr_paths.UnsafeStatePathError as exc:
        raise InboxEntryError(str(exc)) from exc

    path = _entry_path(project_root, entry_id)
    if not path.is_file():
        raise EntryNotFoundError(f"no inbox entry {entry_id!r}")

    result = document.load_markdown_document(path, InboxEntry, no_follow_symlink=True)
    if not result.ok:
        details = "; ".join(issue.format() for issue in result.issues)
        raise InboxEntryError(f"entry {entry_id!r} is invalid on disk: {details}")

    if result.document.status != "open":
        raise InboxEntryError(f"entry {entry_id!r} is already {result.document.status}; only an open entry can change status")

    updated = dataclasses.replace(result.document, status=status, reference=reference, reason=reason)
    _, issues = document.load_dataclass(dump_dataclass(updated), InboxEntry)
    if issues:
        details = "; ".join(f"{i.field_path}: {i.reason}" for i in issues)
        raise InboxEntryError(f"invalid status change for entry {entry_id!r}: {details}")

    relative = path.relative_to(project_root).as_posix()
    atomic.write_atomic_then(
        path,
        _render(updated, result.body or ""),
        lambda: gitops.commit_changes(project_root, [relative], f"chore(ccpr): inbox {entry_id} {status}"),
    )
    return updated
