"""Guards `src/ccpr/data/baseline/findings.md`'s own example content against schema
drift (IC-81): the text every subagent gets at start documents the
`.ccpr-state/inbox/incoming/<uuid>.md` entry format with one worked
example. That example is extracted straight out of the file here and
run through the real `ccpr.engine.inbox.ingest()` pipeline, so a
future change to `ccpr.schema.inbox.InboxEntry` that the doc doesn't
follow fails this test instead of silently rotting the doc.
"""

from ccpr.paths import data_root
import re
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _engine_test_helpers import init_repo  # noqa: E402

from ccpr.engine import inbox  # noqa: E402

FINDINGS_PATH = data_root() / "baseline" / "findings.md"

_FENCE_RE = re.compile(r"```\n(.*?)```", re.S)


def _extract_example():
    """The fenced frontmatter example in findings.md, exactly as written there."""
    findings = FINDINGS_PATH.read_text(encoding="utf-8")
    fence_match = _FENCE_RE.search(findings)
    assert fence_match, "findings.md has no fenced example"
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
