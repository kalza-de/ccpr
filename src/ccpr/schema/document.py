"""Per-file loading pipeline: invisible-char guard -> frontmatter
extraction -> YAML parse -> generic dataclass loader, with file/line
context attached to every issue found along the way.
"""

import re
from dataclasses import dataclass

from .. import saferead
import yaml
from .agent import AUTO_COMPACT_WINDOW_MINIMUM, Agent
from .frontmatter import FrontmatterError, extract_frontmatter
from .inbox import ENTRY_ID_RE, FINGERPRINT_LENGTH, InboxEntry, invalid_timestamp_reason
from .invisible import find_invisible_characters
from .loader import FieldIssue, load_dataclass
from .step import Step
from .workitem import WorkItem


@dataclass
class Issue:
    """One validation problem, with enough context to act on it."""

    file: str
    field: str
    reason: str
    line: int | None = None

    def format(self):
        location = f"{self.file}:{self.line}" if self.line is not None else self.file
        return f"{location}: {self.field}: {self.reason}"


@dataclass
class LoadResult:
    document: object | None
    body: str | None
    issues: list

    @property
    def ok(self):
        return not self.issues


class YamlParseError(Exception):
    """YAML text could not be turned into a value: a syntax error, a scalar
    that is not a valid date, or nesting deeper than the recursion limit.
    `str()` is the message of the underlying error.
    """


def safe_load_yaml(text):
    """`yaml.safe_load(text)`, raising `YamlParseError` for every way parsing
    can fail on bad input. PyYAML spreads these over three exception types:
    `yaml.YAMLError` (syntax), any `ValueError` it raises while constructing
    a value (an invalid date is one example) and `RecursionError` (nesting
    deeper than the recursion limit).
    """
    try:
        return yaml.safe_load(text)
    except (yaml.YAMLError, ValueError, RecursionError) as exc:
        raise YamlParseError(str(exc)) from exc


class DocumentReadError(Exception):
    """A file can't be read at all (missing, permissions, invalid UTF-8).
    Callers turn it into an Issue so one bad file doesn't crash a
    `ccpr check` run.
    """


def read_text_no_follow(path):
    """Read `path`, CRLF-normalized, refusing to follow a symlink.

    Public wrapper around the `O_NOFOLLOW` read behind
    `no_follow_symlink=True`, for callers that need the raw text before
    the loader pipeline (e.g. `ccpr.engine.runs._read()`). Raises
    `DocumentReadError` for a symlink, unreadable file or invalid UTF-8.
    """
    return _read_text(path, no_follow_symlink=True)


def _read_text(path, *, no_follow_symlink=False):
    # Normalise line endings up front: the invisible-character scan runs
    # first and must use the same line/column numbering as later stages.
    try:
        if no_follow_symlink:
            # git can deliver a symlink in place of a real file via a merge: refuse, don't dereference.
            raw = saferead.read_text(path)
        else:
            raw = path.read_text(encoding="utf-8")
    except (saferead.UnsafeFileReadError, OSError, UnicodeDecodeError) as exc:
        raise DocumentReadError(f"could not read file: {exc}") from exc
    return raw.replace("\r\n", "\n").replace("\r", "\n")


def _invisible_char_issues(file, text):
    return [
        Issue(
            file,
            "<content>",
            f"disallowed invisible character U+{codepoint:04X} at column {column}",
            line=line,
        )
        for line, column, codepoint in find_invisible_characters(text)
    ]


def _locate_line(yaml_lines, field_path, start_line):
    root_key = re.split(r"[.\[]", field_path, maxsplit=1)[0]
    pattern = re.compile(rf"^{re.escape(root_key)}\s*:")
    for offset, line in enumerate(yaml_lines):
        if pattern.match(line):
            return start_line + offset
    return None


def _field_issues_to_issues(file, field_issues, yaml_lines, start_line):
    return [
        Issue(file, fi.field_path, fi.reason, line=_locate_line(yaml_lines, fi.field_path, start_line))
        for fi in field_issues
    ]


def load_markdown_document(path, cls, *, require_nonempty_body=False, no_follow_symlink=False):
    """Load a Markdown file's frontmatter into `cls`, collecting issues.

    `no_follow_symlink=True` refuses a symlinked `path` instead of
    dereferencing it; opt-in because recipes, agents etc. live in a
    trusted repo tree.
    """
    file = str(path)
    try:
        raw = _read_text(path, no_follow_symlink=no_follow_symlink)
    except DocumentReadError as exc:
        return LoadResult(None, None, [Issue(file, "<file>", str(exc))])

    return load_markdown_text(raw, cls, file=file, require_nonempty_body=require_nonempty_body)


def load_markdown_text(raw, cls, *, file="<text>", require_nonempty_body=False):
    """Load already-read Markdown `raw` text's frontmatter into `cls`.

    Split out so a caller that must read the file itself (e.g.
    `ccpr.engine.inbox`, with `O_NOFOLLOW` against symlink-swap races)
    still uses the same invisible-char/frontmatter/YAML/dataclass
    pipeline.
    """
    invisible_issues = _invisible_char_issues(file, raw)
    if invisible_issues:
        return LoadResult(None, None, invisible_issues)

    try:
        fm = extract_frontmatter(raw)
    except FrontmatterError as exc:
        return LoadResult(None, None, [Issue(file, "<frontmatter>", str(exc), line=1)])

    try:
        data = safe_load_yaml(fm.text) or {}
    except YamlParseError as exc:
        return LoadResult(None, None, [Issue(file, "<frontmatter>", f"invalid YAML: {exc}", line=fm.start_line)])

    instance, field_issues = load_dataclass(data, cls)
    yaml_lines = fm.text.split("\n")
    issues = _field_issues_to_issues(file, field_issues, yaml_lines, fm.start_line)

    if not issues and require_nonempty_body and not fm.body.strip():
        issues.append(Issue(file, "<body>", "body must not be empty"))

    return LoadResult(instance if not issues else None, fm.body, issues)


def load_yaml_document(path, cls, *, no_follow_symlink=False, precheck=None):
    """Load a plain YAML file (no frontmatter fences) into `cls`.

    `no_follow_symlink`: see `load_markdown_document()`. `precheck`, when
    given, gets the parsed YAML and returns `(field_path, reason)` pairs;
    if there are any, they are the only issues reported and `cls` is not loaded.
    """
    file = str(path)
    try:
        raw = _read_text(path, no_follow_symlink=no_follow_symlink)
    except DocumentReadError as exc:
        return LoadResult(None, None, [Issue(file, "<file>", str(exc))])

    invisible_issues = _invisible_char_issues(file, raw)
    if invisible_issues:
        return LoadResult(None, None, invisible_issues)

    try:
        data = safe_load_yaml(raw) or {}
    except YamlParseError as exc:
        return LoadResult(None, None, [Issue(file, "<document>", f"invalid YAML: {exc}")])

    yaml_lines = raw.split("\n")
    precheck_issues = [FieldIssue(field, reason) for field, reason in (precheck(data) if precheck else [])]
    if precheck_issues:
        return LoadResult(None, None, _field_issues_to_issues(file, precheck_issues, yaml_lines, 1))

    instance, field_issues = load_dataclass(data, cls)
    issues = _field_issues_to_issues(file, field_issues, yaml_lines, 1)

    return LoadResult(instance if not issues else None, None, issues)


def _agent_post_issues(path, agent):
    """Checks on a loaded agent that the generic loader cannot make: it checks
    types only, and `name` needs the file path."""
    issues = []
    if agent.name != path.stem:
        issues.append(Issue(str(path), "name", f"must equal the filename stem {path.stem!r}, got {agent.name!r}"))
    window = agent.autoCompactWindow
    if window is not None and window < AUTO_COMPACT_WINDOW_MINIMUM:
        reason = f"must be at least {AUTO_COMPACT_WINDOW_MINIMUM}, got {window}"
        issues.append(Issue(str(path), "autoCompactWindow", reason))
    return issues


def load_agent_document(path, *, no_follow_symlink=False):
    """Load an agent definition, also enforcing name == filename stem and
    autoCompactWindow >= `AUTO_COMPACT_WINDOW_MINIMUM`.
    `no_follow_symlink`: see `load_markdown_document()`."""
    result = load_markdown_document(path, Agent, no_follow_symlink=no_follow_symlink)
    if not result.ok:
        return result
    issues = _agent_post_issues(path, result.document)
    return LoadResult(None, result.body, issues) if issues else result


def load_step_document(path):
    """Load a step file, requiring a non-empty prompt-template body and
    id == filename stem (a `<phase-id>/<step-id>` reference finds the file by
    its stem, a local `steps` entry by its id; they must be the same thing)."""
    result = load_markdown_document(path, Step, require_nonempty_body=True)
    if result.ok and result.document.id != path.stem:
        issue = Issue(
            str(path),
            "id",
            f"must equal the filename stem {path.stem!r}, got {result.document.id!r}",
        )
        return LoadResult(None, result.body, [issue])
    return result


def load_inbox_entry_document(path):
    """Load a file of `.ccpr-state/inbox/entries/`, also enforcing that the
    filename stem is an entry id, that `fingerprint` equals it and that
    `timestamp` is present, ISO 8601 and has a UTC offset.

    This is the one definition of an invalid entry file: `ccpr.engine.inbox`
    lists only files that pass it and `ccpr check` reports the rest. The id an
    entry is shown and resolved by is the file name, so a missing or different
    `fingerprint` would make the inbox name an entry `resolve` cannot find.
    Always refuses a symlinked `path`.
    """
    if not ENTRY_ID_RE.fullmatch(path.stem):
        reason = f"file name {path.stem!r} is not an entry id ({FINGERPRINT_LENGTH} lowercase hex characters)"
        return LoadResult(None, None, [Issue(str(path), "fingerprint", reason)])
    result = load_markdown_document(path, InboxEntry, no_follow_symlink=True)
    if not result.ok:
        return result
    timestamp = result.document.timestamp
    reason = "timestamp: required in an entry file" if timestamp is None else invalid_timestamp_reason(timestamp)
    if reason:
        return LoadResult(None, result.body, [Issue(str(path), "timestamp", reason.removeprefix("timestamp: "))])
    fingerprint = result.document.fingerprint
    if fingerprint == path.stem:
        return result
    reason = (
        f"required in an entry file, must equal the file name {path.stem!r}"
        if fingerprint is None
        else f"must equal the file name {path.stem!r}, got {fingerprint!r}"
    )
    return LoadResult(None, result.body, [Issue(str(path), "fingerprint", reason)])


def load_work_item_document(path):
    """Load a work-item file, also enforcing id == filename stem.

    A hand-edited id/filename mismatch would silently break every
    `parent` reference to the item. Always refuses a symlinked `path`:
    these files are the authoritative backlog and git can deliver a
    symlink via a merge.
    """
    result = load_markdown_document(path, WorkItem, no_follow_symlink=True)
    if result.ok and result.document.id != path.stem:
        issue = Issue(
            str(path),
            "id",
            f"must equal the filename stem {path.stem!r}, got {result.document.id!r}",
        )
        return LoadResult(None, result.body, [issue])
    return result
