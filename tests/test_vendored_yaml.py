"""Tests for the vendored pure-Python PyYAML copy.

ccpr ships its own copy of PyYAML's pure-Python `yaml` package under
scripts/ccpr/_vendor/yaml so the engine has no third-party runtime
dependency. These tests confirm the vendored copy is actually the one
being used -- even on a machine where a system-wide PyYAML is also
installed -- and that the safe (de)serialization round-trips.
"""

from pathlib import Path

from ccpr._vendor import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_safe_load_and_safe_dump_round_trip():
    document = {"name": "ccpr", "phases": ["p0", "p1"], "count": 2}

    dumped = yaml.safe_dump(document)
    loaded = yaml.safe_load(dumped)

    assert loaded == document


def test_vendored_module_is_loaded_from_inside_the_repo():
    module_path = Path(yaml.__file__).resolve()

    assert REPO_ROOT in module_path.parents
    assert "_vendor" in module_path.parts
