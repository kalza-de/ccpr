"""Guards `orchestrator/BRIEF.md`'s own example content against schema
drift (IC-81): the "Out-of-scope findings" section documents the
`.ccpr-state/inbox/incoming/<uuid>.md` entry format with one worked
example. That example is extracted straight out of BRIEF.md here and
run through the real `ccpr.engine.inbox.ingest()` pipeline, so a
future change to `ccpr.schema.inbox.InboxEntry` that the doc doesn't
follow fails this test instead of silently rotting the doc.
"""

import re
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _engine_test_helpers import init_repo  # noqa: E402

from ccpr.engine import inbox  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
BRIEF_PATH = REPO_ROOT / "orchestrator" / "BRIEF.md"

_SECTION_RE = re.compile(r"## Out-of-scope findings\n(.*?)(?=\n## |\Z)", re.S)
_FENCE_RE = re.compile(r"```\n(.*?)```", re.S)


def _extract_example():
    """The fenced frontmatter example inside BRIEF.md's "Out-of-scope
    findings" section, exactly as written there.
    """
    brief = BRIEF_PATH.read_text(encoding="utf-8")
    section_match = _SECTION_RE.search(brief)
    assert section_match, "BRIEF.md has no 'Out-of-scope findings' section"
    fence_match = _FENCE_RE.search(section_match.group(1))
    assert fence_match, "BRIEF.md's 'Out-of-scope findings' section has no fenced example"
    return fence_match.group(1)


def test_out_of_scope_findings_example_ingests_cleanly(tmp_path):
    project = tmp_path / "project"
    init_repo(project)
    incoming = project / ".ccpr-state" / "inbox" / "incoming"
    incoming.mkdir(parents=True)
    (incoming / "example.md").write_text(_extract_example(), encoding="utf-8")

    result = inbox.ingest(project)

    assert len(result.outcomes) == 1
    outcome = result.outcomes[0]
    assert outcome.status == "created", outcome.reason


def test_brief_tells_the_orchestrator_to_ask_the_human_before_a_take_over():
    brief = BRIEF_PATH.read_text(encoding="utf-8")

    assert "--take-over" in brief
    assert "only after asking" in brief


def test_brief_promises_the_orchestrator_only_reads_it_can_do_in_the_main_session():
    brief = " ".join(BRIEF_PATH.read_text(encoding="utf-8").split())

    assert "read with Read by their known path" in brief
    assert "ccpr next --json" in brief
    assert "read with Read/Grep" not in brief
