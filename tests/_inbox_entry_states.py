"""The files that make an inbox entry invalid, for the tests that run through the
command entry points (not collected by pytest itself -- imported explicitly).

Each state is a way to damage the one file `entries/<NAME>.md`. `reason` is a text
`ccpr check .ccpr-state/inbox/entries` prints for it.
"""

import os
from dataclasses import dataclass

import pytest

NAME = "badbadbadbadbad0"
ENTRIES = ".ccpr-state/inbox/entries"
RELATIVE_PATH = f"{ENTRIES}/{NAME}.md"

NEEDS_ROOT_SKIP = pytest.mark.skipif(os.geteuid() == 0, reason="root can read a file without permission")

VALID = """\
---
timestamp: "2026-01-01T00:00:00+00:00"
source:
  agent: dev
kind: bug
severity: low
location: some/file.py:10
summary: a damaged finding
fingerprint: {fingerprint}
---
Details go here.
"""


def valid_text(fingerprint=NAME):
    return VALID.format(fingerprint=fingerprint)


def _write(text):
    def build(path, scratch):
        path.write_text(text, encoding="utf-8")

    return build


def _without_line(text, prefix):
    return "".join(line for line in text.splitlines(keepends=True) if not line.startswith(prefix))


def _not_utf8(path, scratch):
    path.write_bytes(b"---\n\xff\xfe\n---\n")


def _mode(mode):
    def build(path, scratch):
        path.write_text(valid_text(), encoding="utf-8")
        path.chmod(mode)

    return build


def _symlink_to_valid_file_outside(path, scratch):
    target = scratch / "outside.md"
    target.write_text(valid_text(), encoding="utf-8")
    path.symlink_to(target)


def _symlink_to_a_sibling_that_sorts_after_it(path, scratch):
    target = path.parent / "ffffffffffffffff.md"
    target.write_text(valid_text("ffffffffffffffff"), encoding="utf-8")
    path.symlink_to(target.name)


def _dangling_symlink(path, scratch):
    path.symlink_to(scratch / "nowhere.md")


def _fifo(path, scratch):
    os.mkfifo(path)


@dataclass(frozen=True)
class State:
    id: str
    build: object
    reason: str
    file_name: str = f"{NAME}.md"  # the damaged file's name in entries/
    skip: object = None  # a pytest mark
    opens: int = 0  # open entries the state itself leaves behind (the valid target of a symlink)


STATES = [
    State("invalid-yaml", _write(valid_text().replace("kind: bug", "kind: [unclosed")), "invalid YAML"),
    State("no-frontmatter", _write("just text\n"), "no opening '---' frontmatter fence"),
    State("empty-file", _write(""), "no opening '---' frontmatter fence"),
    State("missing-field", _write(_without_line(valid_text(), "summary:")), "summary: missing required field"),
    State("unknown-field", _write(valid_text().replace("---\nDetails", "foo: 1\n---\nDetails")), "foo: unknown field"),
    State(
        "unknown-status",
        _write(valid_text().replace("fingerprint:", "status: bogus\nfingerprint:")),
        "status: expected one of",
    ),
    State(
        "conflict-markers",
        _write(valid_text().replace("kind: bug", "<<<<<<< HEAD\nkind: bug\n=======\nkind: docs\n>>>>>>> side")),
        "invalid YAML",
    ),
    State("not-utf8", _not_utf8, "could not read file"),
    State("mode-000", _mode(0), "Permission denied", skip=NEEDS_ROOT_SKIP),
    State("mode-200", _mode(0o200), "Permission denied", skip=NEEDS_ROOT_SKIP),
    State("symlink-to-a-valid-file", _symlink_to_valid_file_outside, "refusing to follow a symlink"),
    State(
        "symlink-before-its-valid-target",
        _symlink_to_a_sibling_that_sorts_after_it,
        "refusing to follow a symlink",
        file_name="0000000000000000.md",
        opens=1,
    ),
    State("dangling-symlink", _dangling_symlink, "refusing to follow a symlink"),
    State("directory", lambda path, scratch: path.mkdir(), "not a regular file"),
    State("fifo", _fifo, "not a regular file"),
    State("no-fingerprint", _write(_without_line(valid_text(), "fingerprint:")), "fingerprint: required"),
    State(
        "missing-timestamp", _write(_without_line(valid_text(), "timestamp:")), "timestamp: required in an entry file"
    ),
    State(
        "timestamp-without-offset",
        _write(valid_text().replace("2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00")),
        "timestamp: '2026-01-01T00:00:00' must include a UTC offset",
    ),
    State(
        "fingerprint-differs-from-the-name",
        _write(valid_text("aaaaaaaaaaaaaaaa")),
        "fingerprint: must equal the file name 'badbadbadbadbad0', got 'aaaaaaaaaaaaaaaa'",
    ),
    State(
        "name-is-not-an-entry-id",
        _write(valid_text("foo")),
        "fingerprint: file name 'foo' is not an entry id (16 lowercase hex characters)",
        file_name="foo.md",
    ),
]

STATE_PARAMS = [pytest.param(s, id=s.id, marks=[s.skip] if s.skip else []) for s in STATES]


def state_by_id(state_id):
    return next(s for s in STATES if s.id == state_id)


def damage(entries_dir, state, scratch):
    """Create the damaged file in `entries_dir`; returns its repo-relative path."""
    state.build(entries_dir / state.file_name, scratch)
    return f"{ENTRIES}/{state.file_name}"


def restore_permissions(entries_dir):
    if entries_dir.is_dir():
        entries_dir.chmod(0o755)
    for path in entries_dir.glob("*.md"):
        if not path.is_symlink():
            path.chmod(0o644)
