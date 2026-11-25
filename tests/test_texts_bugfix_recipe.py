"""The `bugfix` recipe text says what the engine does."""

from ccpr.paths import data_root
from ccpr.resolver import resolve


# -- bugfix recipe -------------------------------------------------------------


def test_no_phase_of_the_bugfix_recipe_repeats_per_sprint_which_is_what_creates_and_merges_branches(tmp_path):
    resolved = resolve(data_root(), project_root=tmp_path).recipe("bugfix")

    assert [entry.use for entry in resolved.phases] == ["triage", "fix", "review", "retro", "landing"]
    assert [entry.repeat for entry in resolved.phases] == [None, None, None, None, None]
