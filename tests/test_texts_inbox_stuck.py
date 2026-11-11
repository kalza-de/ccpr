"""The step texts, the orchestrator brief and the handbook say what the commands do
when a `*.md` in `incoming/` is one `ingest` can never consume. Each pin checks one
claim inside the paragraph that makes it.
"""

import pytest

from ccpr.paths import data_root

REPO_ROOT = data_root().parent.parent.parent
PHASES = data_root() / "phases"
COMMANDS = REPO_ROOT / "docs" / "handbook" / "commands.md"
BACKLOG_HANDBOOK = REPO_ROOT / "docs" / "handbook" / "recipes" / "backlog-review.md"
TRIAGE_HANDBOOK = REPO_ROOT / "docs" / "handbook" / "recipes" / "inbox-triage.md"

INGEST_STEP = PHASES / "inbox-sight" / "ingest.md"
TRANSFER_STEP = PHASES / "inbox-sight" / "transfer.md"
SIGHT_MANIFEST = PHASES / "inbox-sight" / "manifest.md"
BRIEF = data_root() / "orchestrator" / "BRIEF.md"


def _slice(path, start, end):
    text = path.read_text(encoding="utf-8")
    assert text.count(start) == 1, f"{path.name}: marker {start!r} must occur exactly once"
    begin = text.index(start)
    stop = len(text) if end is None else text.index(end, begin + len(start))
    return " ".join(text[begin:stop].split())


_INBOX = (
    "A `*.md` in `incoming/` that `ingest` can never consume",
    "A file in `entries/` that is not a valid entry is not listed",
)
_INGEST_1 = ("A file that `ingest` skips", "2. Run `ccpr inbox --json`")
_INGEST_2 = ("If `counts.stuck` is present", "If `counts.unreadable` is present")
_TRANSFER = ("If it prints `stuck in incoming/`", None)
_BRIEF = ("A file that `ingest` cannot open", "When `ingest` exits 1 and lists files")
_MANIFEST = (
    "It also fails while a file in `incoming/` is stuck",
    "A file in `entries/` that is not a valid entry fails it too",
)
_START = (
    "The start is refused as well while a file in `incoming/` is stuck",
    "The same refusal applies while an inbox directory",
)
_GATE = (
    "- The `inbox` criterion also fails while a file in `incoming/`",
    "- The `inbox` criterion also fails while a file in `entries/`",
)
_BACKLOG = (
    "The start is also refused while a file in `incoming/` is stuck",
    "The refusal also holds while an inbox directory",
)
_TRIAGE = ("- **`ingest` skips a file", "- **`ingest` exits `1` with `cannot read")
_STATUS = ("inbox counters (and a line when", "and for a run with an epic")
_INGEST_CMD = ("`rejected` or `skipped`", "- Validated first")


def _pins(path, markers, *claims):
    return [(path, markers[0], markers[1], claim) for claim in claims]


PINS = [
    *_pins(
        COMMANDS,
        _INBOX,
        "A `*.md` in `incoming/` that `ingest` can never consume is not counted as waiting",
        "a directory, a symlink, a FIFO or other special file, or a regular file that cannot be opened for reading",
        "It is named in the same line as the waiting files, joined to them by `; `",
        "`N stuck in incoming/: incoming/<name> (<reason>) -- repair or remove it by hand -- ingest cannot read it`",
        "The reason is `not a regular file`, `a symlink` or `cannot be read`",
        "Running `ccpr inbox ingest` again does not help, because it skips the file",
        "`counts` in `--json` then has a `stuck` list of `incoming/<name> (<reason>)`, only when there are some",
        "Nothing is moved or written",
        "A file that can be opened for reading, mode `444` included, counts as waiting",
    ),
    *_pins(
        COMMANDS,
        _STATUS,
        "files wait or are stuck in `incoming/`",
        "the stuck files as `inbox.stuck`",
    ),
    *_pins(
        COMMANDS,
        _INGEST_CMD,
        "A skipped `*.md` stays in `incoming/`",
        "`ccpr inbox` names it as stuck",
    ),
    *_pins(
        COMMANDS,
        _START,
        "The start is refused as well while a file in `incoming/` is stuck",
        "its message names the file with its reason, says to repair or remove it by hand, and does not name `inbox-triage`",
        "When files wait as well, the waiting part comes first and the stuck part follows after `; `",
    ),
    *_pins(
        COMMANDS,
        _GATE,
        "- The `inbox` criterion also fails while a file in `incoming/` is stuck",
        "the detail names it and says to repair or remove it by hand",
    ),
    *_pins(
        BACKLOG_HANDBOOK,
        _BACKLOG,
        "The start is also refused while a file in `incoming/` is stuck (a directory, a symlink, a FIFO, or a file that cannot be opened for reading)",
        "The message then ends `but 1 stuck in incoming/: incoming/<name> (<reason>) -- repair or remove it by hand -- ingest cannot read it`",
        "does not send you to inbox triage, because its ingest skips that file too",
        "When files wait as well, the waiting part comes first",
        "Repair or remove the file by hand, then start `backlog-review` again",
    ),
    *_pins(
        TRIAGE_HANDBOOK,
        _TRIAGE,
        "- **`ingest` skips a file and `ccpr inbox` says `stuck`.**",
        "A `*.md` in `incoming/` is a directory, a symlink, a FIFO or a file that cannot be opened for reading",
        "so `ingest` leaves it in place",
        "The notice names it as `incoming/<name> (<reason>)`",
        "Repair or remove it by hand, because running `ingest` again changes nothing",
        "The `inbox` check fails on it like on a waiting file",
    ),
    *_pins(
        BRIEF,
        _BRIEF,
        "A file that `ingest` cannot open (a directory, a symlink, a FIFO, no read permission) is skipped and stays in `incoming/`",
        "`ccpr inbox` names it as stuck",
        "running `ingest` again does not help",
        "so repair or remove it by hand with the human",
    ),
    *_pins(
        INGEST_STEP,
        _INGEST_1,
        "A file that `ingest` skips (a directory, a symlink, a FIFO or a file without read permission) stays in `incoming/`",
        "running it again does not help",
        "so repair or remove that file by hand with the human",
    ),
    *_pins(
        INGEST_STEP,
        _INGEST_2,
        "If `counts.stuck` is present, a file in `incoming/` cannot be ingested",
        "repair or remove it by hand with the human first",
        "because the gate fails on it too",
    ),
    *_pins(
        TRANSFER_STEP,
        _TRANSFER,
        "If it prints `stuck in incoming/`, a file there cannot be ingested",
        "repair or remove it by hand with the human first",
        "because the gate fails on it too",
    ),
    *_pins(
        SIGHT_MANIFEST,
        _MANIFEST,
        "It also fails while a file in `incoming/` is stuck",
        "(a directory, a symlink, a FIFO, no read permission)",
        "and then names it",
    ),
]


@pytest.mark.parametrize("path, start, end, claim", PINS, ids=[f"{p[0].name}-{i}" for i, p in enumerate(PINS)])
def test_the_text_makes_the_claim(path, start, end, claim):
    assert claim in _slice(path, start, end)
