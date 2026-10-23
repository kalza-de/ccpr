"""The two plain-text project files `ccpr init` keeps in line with ADR 0006.

- `.gitignore`: a blanket ignore of `.claude` hides the committed project
  content under it (agent memory, rules, `settings.json`), and a negation cannot
  re-include a path whose parent directory is excluded. The blanket line is
  replaced by the one targeted entry that stays ignored, `settings.local.json`;
  the agent copies are ignored one by one by the managed block of
  `ccpr.install.agents`.
- `.gitattributes`: agents append to `MEMORY.md` on parallel branches, so the
  file merges as a union of both sides.

Both functions are idempotent and write only when the text changes.
"""

from pathlib import Path

from ccpr import saferead
from ccpr.atomic import write_atomic

GITIGNORE_FILE = ".gitignore"
GITATTRIBUTES_FILE = ".gitattributes"
TARGETED_IGNORE = ".claude/settings.local.json"
UNION_MERGE_LINE = ".claude/agent-memory/**/MEMORY.md merge=union"

_BLANKET_SUFFIXES = ("", "/", "/*", "/**")
BLANKET_CLAUDE_IGNORES = frozenset(f"{prefix}.claude{suffix}" for prefix in ("", "/") for suffix in _BLANKET_SUFFIXES)


def replace_blanket_claude_ignore(project_root):
    """Replace each blanket `.claude` ignore line of `<project_root>/.gitignore`
    by `TARGETED_IGNORE` in place (not again if the file already has it).
    Returns the lines that were replaced, stripped.
    """
    path = Path(project_root) / GITIGNORE_FILE
    text = _read_text_or_empty(path)
    lines = text.splitlines()
    replaced = [line.strip() for line in lines if line.strip() in BLANKET_CLAUDE_IGNORES]
    if not replaced:
        return []

    already_ignored = any(line.strip() == TARGETED_IGNORE for line in lines)
    new_lines = []
    for line in lines:
        if line.strip() not in BLANKET_CLAUDE_IGNORES:
            new_lines.append(line)
        elif not already_ignored:
            new_lines.append(TARGETED_IGNORE)
            already_ignored = True
    write_atomic(path, "\n".join(new_lines) + "\n")
    return replaced


def ensure_union_merge_attribute(project_root):
    """Make sure `<project_root>/.gitattributes` holds `UNION_MERGE_LINE`.
    Returns True if the file was written.
    """
    path = Path(project_root) / GITATTRIBUTES_FILE
    text = _read_text_or_empty(path)
    if any(line.strip() == UNION_MERGE_LINE for line in text.splitlines()):
        return False
    separator = "" if not text or text.endswith("\n") else "\n"
    write_atomic(path, f"{text}{separator}{UNION_MERGE_LINE}\n")
    return True


def _read_text_or_empty(path):
    try:
        return saferead.read_text(path)
    except saferead.UnsafeFileReadError as exc:
        if exc.missing:
            return ""
        raise
