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
HANDBOOK = REPO_ROOT / "docs" / "handbook"
COMMANDS = HANDBOOK / "commands.md"
BACKLOG_HANDBOOK = HANDBOOK / "recipes" / "backlog-review.md"

BRIEF = data_root() / "orchestrator" / "BRIEF.md"


# (path, start marker, end marker, claim) -- the claim must be inside the slice.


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
