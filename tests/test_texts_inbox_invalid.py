"""The step texts, the orchestrator brief and the handbook say what the commands do
when a file in `entries/` is not a valid entry. Each pin checks one claim inside
the paragraph that makes it. The messages are quoted from the commands, so a test
at the end runs them and compares.
"""

import re

import pytest
from _cli_engine_test_helpers import SHIPPED_DATA_ROOT, make_project, run_ccpr

from ccpr.engine import inbox
from ccpr.paths import data_root

REPO_ROOT = data_root().parent.parent.parent
PHASES = data_root() / "phases"
HANDBOOK = REPO_ROOT / "docs" / "handbook"
COMMANDS = HANDBOOK / "commands.md"
STORAGE = HANDBOOK / "storage.md"
BACKLOG_HANDBOOK = HANDBOOK / "recipes" / "backlog-review.md"
TRIAGE_HANDBOOK = HANDBOOK / "recipes" / "inbox-triage.md"

INGEST_STEP = PHASES / "inbox-sight" / "ingest.md"
TRANSFER_STEP = PHASES / "inbox-sight" / "transfer.md"
SIGHT_MANIFEST = PHASES / "inbox-sight" / "manifest.md"
CLOSE_CLEAR = PHASES / "backlog-apply" / "close-clear.md"
BACKLOG_RECIPE = data_root() / "recipes" / "backlog-review.md"
BRIEF = data_root() / "orchestrator" / "BRIEF.md"

CHECK = "`ccpr check .ccpr-state/inbox/entries`"


def _slice(path, start, end):
    text = path.read_text(encoding="utf-8")
    assert text.count(start) == 1, f"{path.name}: marker {start!r} must occur exactly once"
    begin = text.index(start)
    stop = text.index(end, begin + len(start))
    return " ".join(text[begin:stop].split())


def _pins(path, start, end, *claims):
    return [(path, start, end, claim) for claim in claims]


# (path, start marker, end marker, claim) -- the claim must be inside the slice.
PINS = [
    *_pins(
        INGEST_STEP,
        "If `counts.invalid` is present",
        "Only then, if nothing is open",
        "If `counts.invalid` is present",
        "a file in `entries/` is not a valid entry",
        "the counts may be too low as well",
        f"run {CHECK} for the reason",
        "then repair or delete that file with the human first",
    ),
    *_pins(
        TRANSFER_STEP,
        "If it prints `inbox: invalid entry",
        "Only then run `ccpr gate`",
        "If it prints `inbox: invalid entry <paths> -- see why with ...`",
        "a file in `entries/` is not a valid entry",
        f"run {CHECK} for the reason",
        "repair or delete that file with the human first",
        "because the gate fails on it too",
    ),
    *_pins(
        SIGHT_MANIFEST,
        "A file in `entries/` that is not a valid entry",
        "The `manual` criterion",
        "A file in `entries/` that is not a valid entry fails it too",
        "the detail then names it",
        f"`` invalid entry <paths> -- see why with {CHECK}, then repair or delete it ``",
    ),
    *_pins(
        CLOSE_CLEAR,
        "A start refused with `found an invalid entry",
        "Do not guess the verdicts",
        "A start refused with `found an invalid entry <paths> -- see why with ...` needs the same",
        "run the `ccpr check` command it names for the reason",
        "then repair or delete that file with the human first",
        "because inbox triage does not list an invalid file",
    ),
    *_pins(
        BACKLOG_RECIPE,
        "The start is also refused while a file in `entries/`",
        "\n- **Findings filed",
        "The start is also refused while a file in `entries/` is not a valid entry",
        "the message then says it found an invalid entry",
        "names the file",
        f"points to {CHECK} for the reason",
        "says to repair or delete the file and start again",
        "it does not name inbox triage either",
        "When a directory cannot be read as well, the `cannot read` message comes first",
    ),
    *_pins(
        BRIEF,
        "Never edit anything under",
        "Step documents",
        "an exception is an invalid inbox entry file, with the human, see the inbox paragraph below",
    ),
    *_pins(
        BRIEF,
        "When `ccpr inbox`, `ccpr status`, a gate, the `runs start` refusal",
        "Each entry is a new",
        "When `ccpr inbox`, `ccpr status`, a gate, the `runs start` refusal or the session-start hook names an invalid entry file",
        "(`invalid entry <paths> -- see why with ...`)",
        "a file in `entries/` is not a valid entry and the counts may be too low",
        "Run the `ccpr check` command it prints for the reason",
        "then repair or delete that file with the human",
        "Repair means restore the file's valid form, or delete it",
        "a decision on an entry (`status`, `reference`, `reason`) is made only through `ccpr inbox resolve`",
        "During a merge in progress, finish the merge as `docs/handbook/storage.md` says",
        "(`--ours` or `--theirs`, `git add`, commit)",
        "since `git rm` loses the entry's decision",
        "This is an exception to editing nothing under `.ccpr-state/`",
        "the engine has no command for it",
        "`ccpr inbox ingest` commits a deletion or a repair",
    ),
    # handbook: commands.md
    *_pins(
        COMMANDS,
        "- **Inbox entries:**",
        "- **Malformed constitution lines:**",
        "- **Inbox entries:**",
        f"{CHECK} is the command the inbox messages name for an invalid entry file",
        "It reports every `*.md` directly in `entries/` that the inbox does not list",
        "It also reports a `*.md` in a subdirectory of `entries/`, which the inbox never lists, as `cannot determine file kind`",
        "each with the file and the reason",
        "and exits `1`",
        "A file directly in `entries/` is invalid when it cannot be loaded as an entry",
        "(bad YAML, a schema problem, conflict markers, not UTF-8, no permission to read it, a symlink, a directory, a FIFO)",
        "a file name that is not 16 lowercase hex characters",
        "has no `fingerprint`",
        "has a `fingerprint` that differs from its file name",
        "It never waits on a FIFO",
    ),
    *_pins(
        COMMANDS,
        "An invalid file in `inbox/entries/` (see",
        "### `ccpr next`",
        "An invalid file in `inbox/entries/`",
        "is named on a line after the inbox counters",
        f"`` inbox: invalid entry <paths> -- see why with {CHECK}, then repair or delete it; the counts above may be too low ``",
        "The exit code stays `0`",
        "`--json` carries the paths as `inbox.invalid`",
        "only when there are some",
    ),
    *_pins(
        COMMANDS,
        "It applies as well while a file in `inbox/entries/` is invalid",
        "- After the commit the item is set",
        "It applies as well while a file in `inbox/entries/` is invalid",
        "the message then reads",
        f"`` ... but found an invalid entry <paths> -- see why with {CHECK}, repair or delete it, then start again ``",
        "does not name `inbox-triage` either",
        "When an inbox directory cannot be read too, the `cannot read` message comes first",
    ),
    *_pins(
        COMMANDS,
        "- The `inbox` criterion also fails while a file in `entries/` is invalid",
        "- No `--judge` and something pending",
        "- The `inbox` criterion also fails while a file in `entries/` is invalid",
        "The detail then contains",
        f"`` invalid entry <paths> -- see why with {CHECK}, then repair or delete it ``",
        "after any `cannot read` part",
        "before the open and waiting counts",
        "it counts as a failed attempt like an open entry",
    ),
    *_pins(
        COMMANDS,
        "A file in `entries/` that is not a valid entry is not listed",
        "### `ccpr inbox ingest`",
        "A file in `entries/` that is not a valid entry is not listed and not counted",
        "It is named on a line after the counts and after any `cannot read` line",
        f"`` inbox: invalid entry <paths> -- see why with {CHECK}, then repair or delete it; the counts above may be too low ``",
        "The exit code stays `0`",
        "`counts` in `--json` then has an `invalid` list of the paths",
        "only when there are some",
        "A name matching `*.md` is invalid when it cannot be loaded as an entry",
        "(a symlink, a directory and a FIFO included)",
        "or its name is not 16 lowercase hex characters, or its `fingerprint` is missing or differs from the file name",
        "Other names such as `.gitkeep` are ignored",
        "Repairing or deleting the file is an exception to editing nothing under `.ccpr-state/` by hand",
        f"{CHECK} says why it is invalid",
        "there is no command for the repair",
    ),
    *_pins(
        COMMANDS,
        "The commit also takes a deletion or a repair under `entries/`",
        "### `ccpr inbox mark-seen`",
        "The commit also takes a deletion or a repair under `entries/`",
        "so deleting or repairing an invalid entry file is committed by the next `ingest`",
    ),
    # handbook: backlog-review
    *_pins(
        BACKLOG_HANDBOOK,
        "The refusal holds as well while a file in `inbox/entries/`",
        "## What happens",
        "The refusal holds as well while a file in `inbox/entries/` is not a valid entry",
        f"The message then reads `` but found an invalid entry <paths> -- see why with {CHECK}, repair or delete it, then start again ``",
        "does not send you to inbox triage, because triage does not list an invalid file",
        "When a directory cannot be read as well, the `cannot read` message comes first",
        "Run the `ccpr check` command for the reason, repair or delete the file, then start `backlog-review` again",
    ),
    # handbook: inbox-triage pitfalls
    *_pins(
        TRIAGE_HANDBOOK,
        "- **The `inbox` check fails with `invalid entry <path>`.**",
        "- **A fix does not belong here.**",
        "- **The `inbox` check fails with `invalid entry <path>`.**",
        "A file in `entries/` is not a valid entry, so it is not listed",
        "`ccpr inbox` names the same path",
        f"Run {CHECK} for the reason",
        "repair or delete the file",
        "run `ccpr inbox ingest` to commit a deletion or a repair",
        "and gate again",
        "the failure counts as an attempt like an open entry",
    ),
    # handbook: storage
    *_pins(
        STORAGE,
        "- An inbox entry changed differently on both branches",
        "- A run file edited on both branches",
        "An inbox entry changed differently on both branches",
        "git leaves conflict markers in the file",
        "the engine refuses to write until the merge is finished",
        "Finish it per file (`git checkout --ours -- <file>` or `--theirs`, then `git add` and `git commit`)",
        "A file committed with its markers still in it is an invalid entry",
        "the `inbox` gate and the start of `backlog-review` refuse until you repair or delete it",
    ),
    *_pins(
        STORAGE,
        "**Invalid entry files.**",
        "A closed run stays in",
        "**Invalid entry files.**",
        "An `entries/*.md` that cannot be loaded as an entry, or whose `fingerprint` is missing or differs from its file name, is not an entry",
        "`ccpr inbox` names it",
        "the `inbox` gate fails",
        "`backlog-review` does not start",
        f"{CHECK} says why",
        "This is an exception to the rule that nothing under `.ccpr-state/` is edited by hand: repair or delete the file",
        "A deletion or a repair stays uncommitted until the next `ccpr inbox ingest`",
        "which commits it in its `chore(ccpr): inbox ingest` commit",
    ),
]


@pytest.mark.parametrize("path, start, end, claim", PINS, ids=[f"{p[0].name}-{i}" for i, p in enumerate(PINS)])
def test_the_paragraph_makes_the_claim(path, start, end, claim):
    assert claim in _slice(path, start, end)


# --- the quoted messages are the ones the commands print ---------------------------


@pytest.fixture
def project_with_an_invalid_entry(tmp_path):
    project_root = make_project(tmp_path, source_root=SHIPPED_DATA_ROOT)
    entries = project_root / ".ccpr-state" / "inbox" / "entries"
    entries.mkdir(parents=True)
    (entries / "badbadbadbadbad0.md").write_text("", encoding="utf-8")
    return project_root


def _quoted(path, pattern):
    match = re.search(pattern, " ".join(path.read_text(encoding="utf-8").split()))
    assert match is not None, pattern
    return match.group(1)


PATH_IN_MESSAGES = ".ccpr-state/inbox/entries/badbadbadbadbad0.md"


def test_the_handbook_notice_is_what_inbox_prints(project_with_an_invalid_entry):
    quoted = _quoted(
        COMMANDS, r"`` (inbox: invalid entry <paths> [^`]*`[^`]*`[^`]*) ``\. The exit code stays `0`, and `counts`"
    )

    printed = run_ccpr(project_with_an_invalid_entry, "inbox")

    assert printed.stdout.splitlines()[1] == quoted.replace("<paths>", PATH_IN_MESSAGES)


def test_the_handbook_refusal_ending_is_what_runs_start_prints(project_with_an_invalid_entry):
    quoted = _quoted(BACKLOG_HANDBOOK, r"reads `` (but found an invalid entry <paths>[^`]*`[^`]*`[^`]*) ``")

    printed = run_ccpr(project_with_an_invalid_entry, "runs", "start", "backlog-review")

    assert printed.stderr.strip().endswith(quoted.replace("<paths>", PATH_IN_MESSAGES))


def test_the_handbook_gate_detail_is_the_text_the_gate_criterion_builds():
    quoted = _quoted(
        COMMANDS, r"`` (invalid entry <paths> -- see why with `[^`]*`, then repair or delete it) ``\s+after any"
    )

    built = inbox.invalid_problem([PATH_IN_MESSAGES]) + ", then repair or delete it"

    assert built == quoted.replace("<paths>", PATH_IN_MESSAGES)
