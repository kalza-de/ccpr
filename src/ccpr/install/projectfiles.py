"""The two plain-text project files `ccpr init` keeps in line with ADR 0006.

- `.gitignore`: a blanket ignore of `.claude` hides the committed project
  content under it (agent memory, rules, `settings.json`), and a negation cannot
  re-include a path whose parent directory is excluded. The blanket line is
  replaced by the one targeted entry that stays ignored, `settings.local.json`;
  the agent copies are ignored one by one by the managed block of
  `ccpr.install.agents`. `settings.local.json` holds an absolute path, so it is
  ignored by a line appended to `.gitignore` where no rule ignores it yet.
- `.gitattributes`: agents append to `MEMORY.md` on parallel branches, so the
  file merges as a union of both sides.

All three functions are idempotent and write only when the text changes.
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


def split_keeping_endings(text):
    """The lines of `text`, each with its own ending (`\\n` or `\\r\\n`; the last
    one has none if the text does not end in a newline). Splits on `\\n` only,
    like git, not on the other characters `str.splitlines()` knows.
    """
    lines = text.split("\n")
    return [f"{line}\n" for line in lines[:-1]] + ([lines[-1]] if lines[-1] else [])


def line_content(line):
    """`line` without its ending."""
    return line.removesuffix("\n").removesuffix("\r")


def _gitignore_pattern(line):
    """The pattern git reads from one `.gitignore` line (its ending included):
    no line ending (`\\n` or `\\r\\n`), no trailing spaces, leading whitespace kept.
    A trailing space escaped by a backslash is part of the pattern, so the
    result then ends in the backslash and is no blanket pattern either way.
    """
    return line_content(line).rstrip(" ")


def _line_ending(line):
    return line[len(line_content(line)) :]


def replace_blanket_claude_ignore(project_root):
    """Replace each blanket `.claude` ignore line of `<project_root>/.gitignore`
    by `TARGETED_IGNORE` in place (not again if the file already has it). Lines
    are matched as git reads them (`_gitignore_pattern`) and every line keeps
    its own ending. Returns the patterns that were replaced.
    """
    path = Path(project_root) / GITIGNORE_FILE
    text = _read_text_or_empty(path)
    lines = split_keeping_endings(text)
    replaced = [_gitignore_pattern(line) for line in lines if _gitignore_pattern(line) in BLANKET_CLAUDE_IGNORES]
    if not replaced:
        return []

    already_ignored = any(_gitignore_pattern(line) == TARGETED_IGNORE for line in lines)
    new_lines = []
    for line in lines:
        if _gitignore_pattern(line) not in BLANKET_CLAUDE_IGNORES:
            new_lines.append(line)
        elif not already_ignored:
            new_lines.append(TARGETED_IGNORE + _line_ending(line))
            already_ignored = True
    write_atomic(path, "".join(new_lines))
    return replaced


def ensure_union_merge_attribute(project_root):
    """Make sure `<project_root>/.gitattributes` holds `UNION_MERGE_LINE`.
    A line counts as the existing one as git reads it: split on `\\n` only, with
    only spaces and tabs removed at both ends. The appended line (and the
    separator, if the file does not end in a newline) uses the ending of the last
    line that ends in `\\n` (`\\n` or `\\r\\n`), `\\n` if there is none; a lone
    `\\r` is never an ending. Returns True if the file was written.
    """
    path = Path(project_root) / GITATTRIBUTES_FILE
    text = _read_text_or_empty(path)
    lines = split_keeping_endings(text)
    if any(line_content(line).strip(" \t") == UNION_MERGE_LINE for line in lines):
        return False
    _append_line(path, text, lines, UNION_MERGE_LINE)
    return True


def ensure_targeted_ignore(project_root, is_ignored):
    """Append `TARGETED_IGNORE` to `<project_root>/.gitignore` unless `is_ignored(TARGETED_IGNORE)` says
    git already ignores that file by any rule. Returns True if the file was written.
    """
    if is_ignored(TARGETED_IGNORE):
        return False
    path = Path(project_root) / GITIGNORE_FILE
    text = _read_text_or_empty(path)
    _append_line(path, text, split_keeping_endings(text), TARGETED_IGNORE)
    return True


def _append_line(path, text, lines, new_line):
    """Write `text` plus `new_line` to `path`. The appended line (and the separator, if the text does not end
    in a newline) uses the ending of the last line that ends in `\\n` (`\\n` or `\\r\\n`), `\\n` if there is none.
    """
    ending = next((_line_ending(line) for line in reversed(lines) if line.endswith("\n")), "\n")
    separator = "" if not text or text.endswith("\n") else ending
    write_atomic(path, f"{text}{separator}{new_line}{ending}")


def _read_text_or_empty(path):
    try:
        return saferead.read_text(path)
    except saferead.UnsafeFileReadError as exc:
        if exc.missing:
            return ""
        raise
