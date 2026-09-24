"""Drift guard: the committed schemas/*.schema.json files must match
what the dataclasses currently generate.

Run `PYTHONPATH=scripts python3 -m ccpr.schema --write` from the repo
root and commit the result whenever a schema dataclass changes.
"""

import json
from pathlib import Path

from ccpr.schema.jsonschema_gen import SCHEMA_REGISTRY, generate_schema

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMAS_DIR = REPO_ROOT / "schemas"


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
        f"schemas/*.schema.json out of date for: {mismatches}. "
        "Regenerate with: PYTHONPATH=scripts python3 -m ccpr.schema --write"
    )
