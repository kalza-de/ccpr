"""ADR 0007 names current source paths and lists every recipe frontmatter field."""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ADR_0007 = REPO_ROOT / "docs" / "adr" / "0007-recipe-and-phase-model.md"


def _flat():
    return " ".join(ADR_0007.read_text(encoding="utf-8").split())


def test_adr_0007_names_no_scripts_ccpr_path():
    assert "scripts/ccpr" not in _flat()


def test_every_source_path_adr_0007_names_exists():
    paths = re.findall(r"src/ccpr/[\w/]+\.py", _flat())
    assert paths
    missing = [p for p in paths if not (REPO_ROOT / p).is_file()]
    assert missing == []


def test_adr_0007_recipe_field_list_names_requires():
    assert "an optional `requires` list of preconditions `ccpr runs start` checks" in _flat()
