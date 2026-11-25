"""Phases, steps and recipes are named in the shipped texts, never by their data-relative path."""

import re
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parent.parent / "src/ccpr/data"


DATA_RELATIVE_PATH = re.compile(r"(?<![\w./-])(?:phases/[\w{}<>-]+/[\w{}<>-]+\.md|recipes/[\w{}<>-]+\.md)")

REPO_ROOT = DATA.parent.parent.parent


def test_no_shipped_text_names_a_phase_step_or_recipe_by_its_data_path():
    found = [
        f"{path.relative_to(REPO_ROOT)}: {match.group(0)}"
        for path in sorted(DATA.rglob("*.md"))
        for match in DATA_RELATIVE_PATH.finditer(path.read_text(encoding="utf-8"))
    ]

    assert found == []


@pytest.mark.parametrize(
    "text",
    [
        "phases/fix/implement.md",
        "`phases/<p>/<s>.md`",
        "recipes/bugfix.md",
        "(see phases/fix/implement.md)",
        "See recipes/bugfix.md.",
    ],
)
def test_the_data_path_pattern_matches_a_data_relative_path(text):
    assert DATA_RELATIVE_PATH.search(text)


@pytest.mark.parametrize(
    "text",
    [
        ".ccpr-custom/recipes/change.md",
        ".ccpr-custom/phases/change-build/build.md",
        "src/ccpr/data/phases/fix/implement.md",
    ],
)
def test_the_data_path_pattern_ignores_a_path_that_continues_a_longer_one(text):
    assert DATA_RELATIVE_PATH.search(text) is None
