"""The step texts, the orchestrator brief and the handbook say what the commands do
when an inbox directory cannot be read. Each pin checks one claim inside the
paragraph that makes it.
"""

import re

import pytest
from _cli_engine_test_helpers import SHIPPED_DATA_ROOT, make_project, run_ccpr

from ccpr.paths import data_root

REPO_ROOT = data_root().parent.parent.parent
PHASES = data_root() / "phases"
COMMANDS = REPO_ROOT / "docs" / "handbook" / "commands.md"
BACKLOG_HANDBOOK = REPO_ROOT / "docs" / "handbook" / "recipes" / "backlog-review.md"
TRIAGE_HANDBOOK = REPO_ROOT / "docs" / "handbook" / "recipes" / "inbox-triage.md"

INGEST_STEP = PHASES / "inbox-sight" / "ingest.md"
TRANSFER_STEP = PHASES / "inbox-sight" / "transfer.md"
SIGHT_MANIFEST = PHASES / "inbox-sight" / "manifest.md"
CLOSE_CLEAR = PHASES / "backlog-apply" / "close-clear.md"
BACKLOG_RECIPE = data_root() / "recipes" / "backlog-review.md"
BRIEF = data_root() / "orchestrator" / "BRIEF.md"


def _slice(path, start, end):
    text = path.read_text(encoding="utf-8")
    assert text.count(start) == 1, f"{path.name}: marker {start!r} must occur exactly once"
    begin = text.index(start)
    stop = text.index(end, begin + len(start))
    return " ".join(text[begin:stop].split())


# (path, start marker, end marker, claim) -- the claim must be inside the slice.
PINS = [
    # ingest step 1: who acts (the orchestrator), what, when
    (
        INGEST_STEP,
        "Exit 1 with a list of files",
        "2. Run `ccpr inbox --json`",
        "Exit 1 with a list of files means it rejected them",
    ),
    (
        INGEST_STEP,
        "Exit 1 with a list of files",
        "2. Run `ccpr inbox --json`",
        "fix each one per the reason it printed",
    ),
    (
        INGEST_STEP,
        "Exit 1 with a list of files",
        "2. Run `ccpr inbox --json`",
        "file it again as a new file in `incoming/`, then run it again",
    ),
    (
        INGEST_STEP,
        "Exit 1 with a list of files",
        "2. Run `ccpr inbox --json`",
        "Exit 1 with an error naming an inbox path",
    ),
    (
        INGEST_STEP,
        "Exit 1 with a list of files",
        "2. Run `ccpr inbox --json`",
        "(`cannot read <path> -- repair it; nothing was ingested`)",
    ),
    (INGEST_STEP, "Exit 1 with a list of files", "2. Run `ccpr inbox --json`", "means nothing was ingested"),
    (
        INGEST_STEP,
        "Exit 1 with a list of files",
        "2. Run `ccpr inbox --json`",
        "repair that path with the human, then run it again",
    ),
    # ingest step 2: who acts (the orchestrator, with the human), what, when
    (INGEST_STEP, "If `counts.unreadable` is present", "say so; only the human", "If `counts.unreadable` is present"),
    (
        INGEST_STEP,
        "If `counts.unreadable` is present",
        "say so; only the human",
        "repair that path with the human first",
    ),
    (INGEST_STEP, "If `counts.unreadable` is present", "say so; only the human", "the counts may be too low"),
    (
        INGEST_STEP,
        "If `counts.unreadable` is present",
        "say so; only the human",
        "Only then, if nothing is open, there is nothing to triage",
    ),
    (
        INGEST_STEP,
        "If `counts.unreadable` is present",
        "remains at the gate.",
        "only the human's manual confirmation then",
    ),
    # orchestrator brief
    (
        BRIEF,
        "When `ingest` exits 1 and lists files",
        "Run it whenever",
        "When `ingest` exits 1 and lists files, it rejected at least one file and names each with its reason",
    ),
    (
        BRIEF,
        "When `ingest` exits 1 and lists files",
        "Run it whenever",
        "fix each rejected file per its reason and file it again as a new file in `incoming/`",
    ),
    (
        BRIEF,
        "When `ingest` exits 1 and lists files",
        "Run it whenever",
        "When `ingest` exits 1 with an error naming an inbox path",
    ),
    (
        BRIEF,
        "When `ingest` exits 1 and lists files",
        "Run it whenever",
        "(`cannot read <path> -- repair it; nothing was ingested`)",
    ),
    (BRIEF, "When `ingest` exits 1 and lists files", "Run it whenever", "nothing was ingested"),
    (
        BRIEF,
        "When `ingest` exits 1 and lists files",
        "Run it whenever",
        "repair that path with the human and run it again",
    ),
    # transfer step 5
    (
        TRANSFER_STEP,
        "If it prints `inbox: cannot read",
        "Only then run `ccpr gate`",
        "If it prints `inbox: cannot read <path> -- repair it`",
    ),
    (TRANSFER_STEP, "If it prints `inbox: cannot read", "Only then run `ccpr gate`", "an inbox path cannot be read"),
    (TRANSFER_STEP, "If it prints `inbox: cannot read", "Only then run `ccpr gate`", "the counts may be too low"),
    (
        TRANSFER_STEP,
        "If it prints `inbox: cannot read",
        "Only then run `ccpr gate`",
        "repair that path with the human first",
    ),
    (
        TRANSFER_STEP,
        "If it prints `inbox: cannot read",
        "Only then run `ccpr gate`",
        "because the gate fails on it too",
    ),
    # inbox-sight exit
    (
        SIGHT_MANIFEST,
        "It also fails while an inbox",
        "The `manual` criterion",
        "It also fails while an inbox directory cannot be read",
    ),
    (
        SIGHT_MANIFEST,
        "It also fails while an inbox",
        "The `manual` criterion",
        "(a symlink, a file instead of a directory, no permission)",
    ),
    (
        SIGHT_MANIFEST,
        "It also fails while an inbox",
        "The `manual` criterion",
        "starts with `cannot read <path> -- repair it`",
    ),
    # backlog-apply close-clear step 1
    (
        CLOSE_CLEAR,
        "If that start is refused",
        "Do not guess the verdicts",
        "If that start is refused with `cannot read <path> -- repair it, then start again`",
    ),
    (CLOSE_CLEAR, "If that start is refused", "Do not guess the verdicts", "repair that path with the human first"),
    (
        CLOSE_CLEAR,
        "If that start is refused",
        "Do not guess the verdicts",
        "because inbox triage cannot read it either",
    ),
    # backlog-review recipe rule
    (
        BACKLOG_RECIPE,
        "The same start is refused while",
        "\n- **Findings filed",
        "The same start is refused while an inbox directory cannot be read",
    ),
    (BACKLOG_RECIPE, "The same start is refused while", "\n- **Findings filed", "the message then names the path"),
    (BACKLOG_RECIPE, "The same start is refused while", "\n- **Findings filed", "says to repair it and start again"),
    (BACKLOG_RECIPE, "The same start is refused while", "\n- **Findings filed", "not to run inbox triage"),
    # handbook: commands.md
    (
        COMMANDS,
        "`inbox ingest` with an unreadable",
        "With no open run",
        "`inbox ingest` with an unreadable `incoming/` or `entries/`",
    ),
    (COMMANDS, "`inbox ingest` with an unreadable", "With no open run", "or an unusable `rejected/`"),
    (COMMANDS, "`inbox ingest` with an unreadable", "With no open run", "ends with the `error:` form instead"),
    (COMMANDS, "`inbox ingest` with an unreadable", "With no open run", "naming the path"),
    (
        COMMANDS,
        "and a line naming an inbox directory",
        "and for a run with an epic",
        "and a line naming an inbox directory that cannot be read",
    ),
    (
        COMMANDS,
        "and a line naming an inbox directory",
        "and for a run with an epic",
        "`--json` carries those paths as `inbox.unreadable`",
    ),
    (
        COMMANDS,
        "The same refusal applies while",
        "- After the commit the item is set",
        "The same refusal applies while an inbox directory cannot be read",
    ),
    (
        COMMANDS,
        "The same refusal applies while",
        "- After the commit the item is set",
        "its message names the path, says to repair it and start again, and does not name `inbox-triage`",
    ),
    (
        COMMANDS,
        "- The `inbox` criterion fails while",
        "- No `--judge` and something pending",
        "- The `inbox` criterion fails while an entry is open, a finding waits in `incoming/`, or an inbox directory cannot be read",
    ),
    (
        COMMANDS,
        "- The `inbox` criterion fails while",
        "- No `--judge` and something pending",
        "(a symlink, a file instead of a directory, no permission)",
    ),
    (
        COMMANDS,
        "- The `inbox` criterion fails while",
        "- No `--judge` and something pending",
        "the detail starts with `cannot read <paths> -- repair it`",
    ),
    (
        COMMANDS,
        "- The `inbox` criterion fails while",
        "- No `--judge` and something pending",
        "it counts as a failed attempt like an open entry",
    ),
    (
        COMMANDS,
        "- The `inbox` criterion fails while",
        "- No `--judge` and something pending",
        "A directory that does not exist counts as empty.",
    ),
    (
        COMMANDS,
        "An inbox directory that cannot be read (`entries/`",
        "### `ccpr inbox ingest`",
        "An inbox directory that cannot be read (`entries/` or `incoming/` is a symlink or a file, or lacks read or search permission",
    ),
    (
        COMMANDS,
        "An inbox directory that cannot be read (`entries/`",
        "### `ccpr inbox ingest`",
        "even when it can still be listed; so is a symlinked `inbox/`)",
    ),
    (
        COMMANDS,
        "An inbox directory that cannot be read (`entries/`",
        "### `ccpr inbox ingest`",
        "is named on a line after the counts",
    ),
    (
        COMMANDS,
        "An inbox directory that cannot be read (`entries/`",
        "### `ccpr inbox ingest`",
        "`inbox: cannot read <paths> -- repair it; the counts above may be too low`",
    ),
    (
        COMMANDS,
        "An inbox directory that cannot be read (`entries/`",
        "### `ccpr inbox ingest`",
        "The exit code stays `0`",
    ),
    (
        COMMANDS,
        "An inbox directory that cannot be read (`entries/`",
        "### `ccpr inbox ingest`",
        "`counts` in `--json` then has an `unreadable` list of the paths",
    ),
    (
        COMMANDS,
        "An inbox directory that cannot be read (`entries/`",
        "### `ccpr inbox ingest`",
        "A healthy inbox has no such key",
    ),
    (
        COMMANDS,
        "An inbox directory that cannot be read (`entries/`",
        "### `ccpr inbox ingest`",
        "A directory that does not exist counts as empty",
    ),
    (
        COMMANDS,
        "If `incoming/` or `entries/` cannot be read",
        "### `ccpr inbox mark-seen`",
        "If `incoming/` or `entries/` cannot be read (a symlink, a file, or no permission)",
    ),
    (
        COMMANDS,
        "If `incoming/` or `entries/` cannot be read",
        "### `ccpr inbox mark-seen`",
        "it exits `1` with `error: cannot read <paths> -- repair it; nothing was ingested`",
    ),
    (COMMANDS, "If `incoming/` or `entries/` cannot be read", "### `ccpr inbox mark-seen`", "and touches nothing"),
    (
        COMMANDS,
        "If `incoming/` or `entries/` cannot be read",
        "### `ccpr inbox mark-seen`",
        "It does the same when `rejected/` is a symlink, a file or has no write permission, and names `rejected/` too",
    ),
    (
        COMMANDS,
        "If `incoming/` or `entries/` cannot be read",
        "### `ccpr inbox mark-seen`",
        "it exits `1` with `error: cannot write <path> (<reason>) -- repair it, then run ingest again; files processed before the failure are already in entries/ and are committed by the next successful ingest`",
    ),
    (
        COMMANDS,
        "If `incoming/` or `entries/` cannot be read",
        "### `ccpr inbox mark-seen`",
        "If a write into `rejected/` or the move out of `incoming/` still fails while files are processed",
    ),
    (
        COMMANDS,
        "If `incoming/` or `entries/` cannot be read",
        "### `ccpr inbox mark-seen`",
        "files processed before the failure are already in entries/",
    ),
    (
        COMMANDS,
        "If `incoming/` or `entries/` cannot be read",
        "### `ccpr inbox mark-seen`",
        "are committed by the next successful ingest",
    ),
    (
        COMMANDS,
        "If `incoming/` or `entries/` cannot be read",
        "### `ccpr inbox mark-seen`",
        "A missing `incoming/` is `ingest: nothing incoming` with exit `0`",
    ),
    # handbook: backlog-review
    (
        BACKLOG_HANDBOOK,
        "The refusal also holds while",
        "## What happens",
        "The refusal also holds while an inbox directory cannot be read",
    ),
    (
        BACKLOG_HANDBOOK,
        "The refusal also holds while",
        "## What happens",
        "(a symlink, a file instead of a directory, no permission)",
    ),
    (
        BACKLOG_HANDBOOK,
        "The refusal also holds while",
        "## What happens",
        "The message then ends `but cannot read <paths> -- repair it, then start again`",
    ),
    (
        BACKLOG_HANDBOOK,
        "The refusal also holds while",
        "## What happens",
        "does not send you to inbox triage, because that run could not read the inbox either",
    ),
    (
        BACKLOG_HANDBOOK,
        "The refusal also holds while",
        "## What happens",
        "Repair the path, then start `backlog-review` again",
    ),
    # handbook: inbox-triage pitfalls
    (
        TRIAGE_HANDBOOK,
        "- **`ingest` exits `1` with `cannot read",
        "- **The `inbox` check fails with `cannot read",
        "- **`ingest` exits `1` with `cannot read <path>`.**",
    ),
    (
        TRIAGE_HANDBOOK,
        "- **`ingest` exits `1` with `cannot read",
        "- **The `inbox` check fails with `cannot read",
        "`incoming/` or `entries/` is a symlink, a file or has no permission",
    ),
    (
        TRIAGE_HANDBOOK,
        "- **`ingest` exits `1` with `cannot read",
        "- **The `inbox` check fails with `cannot read",
        "or `rejected/` is a symlink, a file or cannot be written to",
    ),
    (
        TRIAGE_HANDBOOK,
        "- **`ingest` exits `1` with `cannot read",
        "- **The `inbox` check fails with `cannot read",
        "and nothing was ingested",
    ),
    (
        TRIAGE_HANDBOOK,
        "- **`ingest` exits `1` with `cannot read",
        "- **The `inbox` check fails with `cannot read",
        "Repair that path, then ingest again",
    ),
    (
        TRIAGE_HANDBOOK,
        "- **`ingest` exits `1` with `cannot read",
        "- **The `inbox` check fails with `cannot read",
        "If the message is `cannot write <path>`, a write into `rejected/` or the move out of `incoming/` failed during the run",
    ),
    (
        TRIAGE_HANDBOOK,
        "- **`ingest` exits `1` with `cannot read",
        "- **The `inbox` check fails with `cannot read",
        "repair it and ingest again",
    ),
    (
        TRIAGE_HANDBOOK,
        "- **`ingest` exits `1` with `cannot read",
        "- **The `inbox` check fails with `cannot read",
        "Files processed before the failure are already in `entries/`",
    ),
    (
        TRIAGE_HANDBOOK,
        "- **`ingest` exits `1` with `cannot read",
        "- **The `inbox` check fails with `cannot read",
        "are committed by the next successful ingest",
    ),
    (
        TRIAGE_HANDBOOK,
        "- **The `inbox` check fails with `cannot read",
        "- **A fix does not belong here.**",
        "- **The `inbox` check fails with `cannot read <path>`.**",
    ),
    (
        TRIAGE_HANDBOOK,
        "- **The `inbox` check fails with `cannot read",
        "- **A fix does not belong here.**",
        "An inbox directory is a symlink, a file or has no permission",
    ),
    (
        TRIAGE_HANDBOOK,
        "- **The `inbox` check fails with `cannot read",
        "- **A fix does not belong here.**",
        "`ccpr inbox` names the same path",
    ),
    (
        TRIAGE_HANDBOOK,
        "- **The `inbox` check fails with `cannot read",
        "- **A fix does not belong here.**",
        "Repair it and gate again",
    ),
    (
        TRIAGE_HANDBOOK,
        "- **The `inbox` check fails with `cannot read",
        "- **A fix does not belong here.**",
        "the failure counts as an attempt like an open entry",
    ),
]


@pytest.mark.parametrize("path, start, end, claim", PINS, ids=[f"{p[0].name}-{i}" for i, p in enumerate(PINS)])
def test_the_paragraph_makes_the_claim(path, start, end, claim):
    assert claim in _slice(path, start, end)


def test_ingest_step_no_longer_says_exit_1_always_means_a_rejected_file():
    assert "Exit 1 means it rejected a file" not in INGEST_STEP.read_text(encoding="utf-8")


def test_brief_no_longer_says_a_non_zero_ingest_always_rejected_a_file():
    assert "exits non-zero it" not in " ".join(BRIEF.read_text(encoding="utf-8").split())


def test_the_handbook_message_ending_is_what_runs_start_prints(tmp_path):
    project_root = make_project(tmp_path, source_root=SHIPPED_DATA_ROOT)
    entries = project_root / ".ccpr-state" / "inbox" / "entries"
    entries.parent.mkdir(parents=True)
    entries.write_text("not a directory", encoding="utf-8")
    quoted = re.search(
        r"ends `but (cannot read <paths> -- repair it, then start again)`",
        " ".join(BACKLOG_HANDBOOK.read_text(encoding="utf-8").split()),
    )

    printed = run_ccpr(project_root, "runs", "start", "backlog-review")

    assert quoted is not None
    assert printed.stderr.strip().endswith(quoted.group(1).replace("<paths>", ".ccpr-state/inbox/entries"))
