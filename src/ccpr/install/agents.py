"""Agent copy sync for `ccpr init`.

Copies every `<data_root>/agents/*.md` and every valid own agent
`<project_root>/.ccpr-custom/agents/*.md` into `<project_root>/.claude/agents/` as a
plain file (never a symlink) and maintains a managed block in the project's
`.gitignore` listing each copy individually, never the whole directory: a
project may keep its own agents there too. The same block lists the worktrees
directory (`.ccpr-worktrees/`), also when the project has no agent copy.

A destination counts as a previous ccpr copy only if it is a regular file and
is either byte-identical or listed in the managed block. A symlink or directory
is never ours and is always reported as a conflict. A `.claude` or `.claude/agents` that is a symlink (outside
the project, into it or dangling) or not a directory is refused before anything is created, written or removed:
`sync_agents` raises `UnsafeStatePathError`.

Managed-block trust boundary: every path read from the block is validated
against `MANAGED_ENTRY_PATTERN` before it is trusted, including for stale-copy
removal. A `.gitignore` is ordinary, often hand-edited content; without the
check a stray line inside the markers would be an arbitrary-file-deletion
primitive on the next `ccpr init`.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

from ccpr.atomic import write_atomic
from ccpr.engine.worktrees import WORKTREES_DIRNAME
from ccpr.install import projectfiles
from ccpr.install.claudedir import verify_claude_dir
from ccpr.resolver import agent_source_files

GITIGNORE_MANAGED_START = "# >>> ccpr managed >>>"
GITIGNORE_MANAGED_END = "# <<< ccpr managed <<<"

DEST_SUBDIR = Path(".claude") / "agents"

# Written into the managed block next to the agent copies, so git ignores the worktrees ccpr builds in. It is
# not an agent copy: `MANAGED_ENTRY_PATTERN` does not match it, so reading the block never returns it.
WORKTREES_IGNORE_ENTRY = f"{WORKTREES_DIRNAME}/"

# A flat filename directly under .claude/agents/. `[^/]+` rules out `..` and
# nested paths; the literal prefix rules out absolute paths.
MANAGED_ENTRY_PATTERN = re.compile(r"^\.claude/agents/[^/]+\.md$")


@dataclass
class AgentSyncResult:
    """What happened to each agent copy on this run."""

    created: list = field(default_factory=list)
    updated: list = field(default_factory=list)
    unchanged: list = field(default_factory=list)
    removed: list = field(default_factory=list)
    conflicts: list = field(default_factory=list)

    @property
    def ok(self):
        return not self.conflicts


def sync_agents(data_root, project_root):
    """Sync agent copies and the managed `.gitignore` block. Idempotent."""
    dest_dir = verify_claude_dir(project_root, DEST_SUBDIR.name)
    dest_dir.mkdir(parents=True, exist_ok=True)

    gitignore_path = Path(project_root) / ".gitignore"
    previously_managed = read_managed_block(gitignore_path)

    result = AgentSyncResult()
    managed_now = set()

    source_files, _refused = agent_source_files(data_root, project_root)
    current_rel_paths = set()

    for src in source_files:
        rel = str(DEST_SUBDIR / src.name)
        current_rel_paths.add(rel)
        dest = dest_dir / src.name
        src_bytes = src.read_bytes()

        if not dest.exists() and not dest.is_symlink():
            write_atomic(dest, src_bytes)
            result.created.append(rel)
            managed_now.add(rel)
            continue

        if dest.is_symlink() or not dest.is_file():
            # Never ours, whatever the managed block or content says: ccpr only
            # creates plain files, so this is foreign or planted. Never read or
            # write through it.
            result.conflicts.append(rel)
            continue

        dest_bytes = dest.read_bytes()
        if dest_bytes == src_bytes:
            result.unchanged.append(rel)
            managed_now.add(rel)
            continue

        if rel in previously_managed:
            write_atomic(dest, src_bytes)
            result.updated.append(rel)
            managed_now.add(rel)
        else:
            result.conflicts.append(rel)

    for rel in sorted(previously_managed - current_rel_paths):
        # `rel` matches MANAGED_ENTRY_PATTERN (checked when the block is read),
        # so this join cannot escape `dest_dir`.
        path = Path(project_root) / rel
        if path.is_file() and not path.is_symlink():
            path.unlink()
        result.removed.append(rel)

    _write_managed_block(gitignore_path, [WORKTREES_IGNORE_ENTRY, *sorted(managed_now)])

    return result


def _find_marker_pair(lines):
    """`(start_index, end_index)` of the managed block, or `None` unless the
    markers are present as exactly one well-formed pair. Guessing which START
    pairs with which END could swallow a user's own rules into "ccpr's block".
    """
    if lines.count(GITIGNORE_MANAGED_START) != 1 or lines.count(GITIGNORE_MANAGED_END) != 1:
        return None

    start = lines.index(GITIGNORE_MANAGED_START)
    end = lines.index(GITIGNORE_MANAGED_END)
    if end <= start:
        return None
    return start, end


def read_managed_block(gitignore_path):
    """The `.claude/agents/<name>.md` entries in `gitignore_path`'s managed
    block (empty if the file or a well-formed block is missing). Public:
    `ccpr.install.self_test` uses it to tell a ccpr copy from a project's own
    agent of the same name.
    """
    if not gitignore_path.is_file():
        return set()

    lines = gitignore_path.read_text(encoding="utf-8").splitlines()
    pair = _find_marker_pair(lines)
    if pair is None:
        return set()
    start, end = pair

    return {
        line.strip() for line in lines[start + 1 : end] if line.strip() and MANAGED_ENTRY_PATTERN.match(line.strip())
    }


def _write_managed_block(gitignore_path, entries):
    existing_text = gitignore_path.read_bytes().decode("utf-8") if gitignore_path.is_file() else ""
    lines = projectfiles.split_keeping_endings(existing_text)
    ending = "\r\n" if "\r\n" in existing_text else "\n"
    block = [f"{line}{ending}" for line in (GITIGNORE_MANAGED_START, *entries, GITIGNORE_MANAGED_END)]

    pair = _find_marker_pair([projectfiles.line_content(line) for line in lines])
    if pair is not None:
        start, end = pair
        new_lines = lines[:start] + block + lines[end + 1 :]
    else:
        # No block, or a malformed one: never guess. Append a fresh block and
        # leave every existing line untouched.
        if lines and not lines[-1].endswith("\n"):
            lines[-1] += ending
        separator = [ending] if lines and projectfiles.line_content(lines[-1]) != "" else []
        new_lines = lines + separator + block

    new_text = "".join(new_lines)
    if new_text != existing_text:
        write_atomic(gitignore_path, new_text)
