"""The step texts, the orchestrator brief and the handbook say what the commands do
when an inbox directory cannot be read. Each pin checks one claim inside the
paragraph that makes it.
"""

import re

from _cli_engine_test_helpers import SHIPPED_DATA_ROOT, make_project, run_ccpr

from ccpr.paths import data_root

REPO_ROOT = data_root().parent.parent.parent
BACKLOG_HANDBOOK = REPO_ROOT / "docs" / "handbook" / "recipes" / "backlog-review.md"

BRIEF = data_root() / "orchestrator" / "BRIEF.md"


# (path, start marker, end marker, claim) -- the claim must be inside the slice.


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
