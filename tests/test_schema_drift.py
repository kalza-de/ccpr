"""Drift guard: the committed schemas/*.schema.json files must match
what the dataclasses currently generate.

Run `PYTHONPATH=src .venv/bin/python -m ccpr.schema --write` from the repo
root and commit the result whenever a schema dataclass changes.
"""

import json
from pathlib import Path

from ccpr.schema.jsonschema_gen import SCHEMA_REGISTRY, generate_schema

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMAS_DIR = REPO_ROOT / "schemas"
REGENERATE_COMMAND = "PYTHONPATH=src .venv/bin/python -m ccpr.schema --write"


def test_every_registered_kind_has_a_committed_schema_file():
    committed = {p.stem for p in SCHEMAS_DIR.glob("*.schema.json")}

    assert committed == {f"{slug}.schema" for slug in SCHEMA_REGISTRY}


def test_committed_schemas_match_freshly_generated_ones():
    mismatches = []

    for slug, cls in SCHEMA_REGISTRY.items():
        path = SCHEMAS_DIR / f"{slug}.schema.json"
        committed = json.loads(path.read_text(encoding="utf-8"))
        fresh = generate_schema(cls)
        if committed != fresh:
            mismatches.append(slug)

    assert mismatches == [], (
        f"schemas/*.schema.json out of date for: {mismatches}. Regenerate with: {REGENERATE_COMMAND}"
    )


def test_drift_message_command_is_the_one_the_readme_documents():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")

    assert REGENERATE_COMMAND in readme
    assert "python3" not in REGENERATE_COMMAND


def test_contributing_points_to_the_readme_section_on_regenerating_schemas():
    contributing = (REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")

    assert "[README.md](README.md)" in contributing
    assert "regenerat" in contributing
    assert REGENERATE_COMMAND not in contributing


def test_contributing_names_a_readme_paragraph_that_exists():
    paragraph_name = "The JSON Schemas under `schemas/`"
    contributing = " ".join((REPO_ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8").split())
    readme_paragraphs = (REPO_ROOT / "README.md").read_text(encoding="utf-8").split("\n\n")

    assert f'the paragraph "{paragraph_name}"' in contributing
    assert any(p.startswith(paragraph_name) for p in readme_paragraphs)
