"""The step text, the handbook and the storage page say what `ccpr inbox note` does.
Each pin checks one claim inside the paragraph that makes it.
"""

import pytest

from ccpr.paths import data_root

REPO_ROOT = data_root().parent.parent.parent
HANDBOOK = REPO_ROOT / "docs" / "handbook"
DECIDE_STEP = data_root() / "phases" / "inbox-sight" / "decide.md"
COMMANDS = HANDBOOK / "commands.md"
TRIAGE_HANDBOOK = HANDBOOK / "recipes" / "inbox-triage.md"
STORAGE = HANDBOOK / "storage.md"

_DECIDE = ("1. Show the proposal entry by entry", "2. Ask for the decision on each one")
_LISTING = ("### `ccpr inbox`", "### `ccpr inbox ingest`")
_NOTE = ("### `ccpr inbox note`", "### `ccpr inbox resolve`")
_TRIAGE_DECIDE = ("| `decide` |", "| `transfer` |")
_WHO = ("| `gate`, `step done`", "| `sprint run` |")
_STORAGE_ENTRY = ("| `.ccpr-state/inbox/entries/<fingerprint>.md`", "| `.ccpr-state/inbox/rejected/")


def _slice(path, start, end):
    text = path.read_text(encoding="utf-8")
    assert text.count(start) == 1, f"{path.name}: marker {start!r} must occur exactly once"
    begin = text.index(start)
    return " ".join(text[begin : text.index(end, begin + len(start))].split())


def _pins(path, markers, *claims):
    return [(path, markers[0], markers[1], claim) for claim in claims]


PINS = [
    *_pins(
        DECIDE_STEP,
        _DECIDE,
        "An entry with notes is shown with them",
        "as `ccpr inbox` prints them under the entry",
    ),
    *_pins(
        COMMANDS,
        _LISTING,
        "An entry with notes is listed with them",
        "one indented line per note under the entry",
        "and a `notes` list in `--json`",
        "(see [`ccpr inbox note`](#ccpr-inbox-note))",
        "An entry without notes prints as before",
    ),
    *_pins(
        COMMANDS,
        _NOTE,
        "ccpr inbox note <entry-id> <text>",
        "Appends a dated note to an open entry, for a correction such as a wrong location",
        "`<entry-id>` is the entry's `fingerprint` from `ccpr inbox --json`",
        "`- <date>: <text>`, folded to one line, at most 2000 characters",
        "under a `## Notes` heading at the end of the body",
        "created by the first note; later notes go under it",
        "The frontmatter and the earlier body stay byte for byte",
        "so the fingerprint, the validity and the status do not change",
        "Commits `chore(ccpr): inbox <id> note`",
        "An empty text is a usage error (exit `2`)",
        "An unknown id is refused (exit `1`), naming `ccpr inbox` to list the open ids",
        "A resolved entry is refused (exit `1`) because resolved entries are final; file a new entry in `incoming/` instead",
        "Nothing is written when it refuses",
    ),
    *_pins(
        COMMANDS,
        _WHO,
        "`inbox ingest\\|mark-seen\\|note\\|resolve`",
    ),
    *_pins(TRIAGE_HANDBOOK, _TRIAGE_DECIDE, "its notes, if it has any"),
    *_pins(STORAGE, _STORAGE_ENTRY, "`ccpr inbox note`"),
]


@pytest.mark.parametrize(("path", "start", "end", "claim"), PINS, ids=[f"{p[0].name}::{p[3][:50]}" for p in PINS])
def test_the_text_states_the_claim(path, start, end, claim):
    assert claim in _slice(path, start, end)
