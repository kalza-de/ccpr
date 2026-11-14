"""ADRs 0001 to 0006 name current source paths; removed files are marked."""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ADR_DIR = REPO_ROOT / "docs" / "adr"
ADRS = sorted(ADR_DIR.glob("000[1-6]-*.md"))


def _flat(path):
    return " ".join(path.read_text(encoding="utf-8").split())


def test_old_scripts_ccpr_path_appears_only_as_removed_since():
    for adr in ADRS:
        old = re.findall(r"scripts/ccpr/[\w/]+\.py`[^)]*\)", _flat(adr))
        assert all("removed since" in hit for hit in old), adr.name


def test_every_source_path_the_adrs_name_exists():
    missing = []
    for adr in ADRS:
        for p in re.findall(r"src/ccpr/[\w/]+\.py", _flat(adr)):
            if not (REPO_ROOT / p).is_file():
                missing.append((adr.name, p))
    assert missing == []


def test_removed_files_are_marked_removed_since():
    assert "`scripts/ccpr/hooks/state.py`, removed since)" in _flat(ADR_DIR / "0001-write-protection-layers.md")
    assert "`scripts/ccpr/hooks/mcp.py`, removed since)" in _flat(ADR_DIR / "0005-team-mcp-guards-and-context-hooks.md")
    assert "`scripts/ccpr/paths.py`, removed since)" in _flat(ADR_DIR / "0006-installation-model.md")
