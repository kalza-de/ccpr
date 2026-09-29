"""Guard: production code carries no ticket ids.

History (ticket ids, fix passes, review rounds) belongs in commit
messages; long rationale belongs in docs/adr/. See CONTRIBUTING.md.
"""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# `\bIC-\d+\b` is the tracker key. `\bT\d{2}\b` is the older task numbering;
# the leading word boundary keeps it from matching ISO timestamps
# ("...01T00") and hex/identifier fragments, and the trailing one from
# matching longer tokens such as "T0000".
TICKET_ID_RE = re.compile(r"\bIC-\d+\b|\bT\d{2}\b")


def _production_files():
    files = list((REPO_ROOT / "scripts" / "ccpr").rglob("*.py"))
    files += (REPO_ROOT / "hooks").rglob("*.py")
    vendor = REPO_ROOT / "scripts" / "ccpr" / "_vendor"
    return sorted(p for p in files if vendor not in p.parents)


def test_production_code_contains_no_ticket_ids():
    hits = [
        f"{path.relative_to(REPO_ROOT)}:{lineno}: {line.strip()}"
        for path in _production_files()
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if TICKET_ID_RE.search(line)
    ]

    assert not hits, "ticket ids found in production code:\n" + "\n".join(hits)
