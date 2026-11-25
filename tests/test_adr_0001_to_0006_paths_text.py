"""ADRs 0001 to 0006 name current source paths; removed files are marked."""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ADR_DIR = REPO_ROOT / "docs" / "adr"
ADRS = sorted(ADR_DIR.glob("000[1-6]-*.md"))


def _flat(path):
    return " ".join(path.read_text(encoding="utf-8").split())


def test_every_source_path_the_adrs_name_exists():
    missing = []
    for adr in ADRS:
        for p in re.findall(r"src/ccpr/[\w/]+\.py", _flat(adr)):
            if not (REPO_ROOT / p).is_file():
                missing.append((adr.name, p))
    assert missing == []
