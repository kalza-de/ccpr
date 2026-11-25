"""The shipped `change` recipe and its `change-build` phase (plan, then build), and the texts that say
what they do: step texts, manifests, the shared review step, the triage step and the handbook.
"""

from pathlib import Path

import yaml

from ccpr.paths import data_root
from ccpr.resolver import resolve
from ccpr.schema.frontmatter import extract_frontmatter

ROOT = Path(__file__).resolve().parent.parent
DATA = data_root()
PHASES = DATA / "phases"
CHANGE_BUILD = PHASES / "change-build"
PLAN = CHANGE_BUILD / "plan.md"
BUILD = CHANGE_BUILD / "build.md"
BRIEF = DATA / "orchestrator" / "BRIEF.md"
README = ROOT / "README.md"


def _frontmatter(path):
    return yaml.safe_load(extract_frontmatter(path.read_text(encoding="utf-8")).text)


def _shipped():
    resolution = resolve(DATA)
    assert not resolution.errors
    return resolution.recipes


def test_the_shipped_change_recipe_resolves_with_its_four_phases():
    resolved = _shipped()["change"]

    assert [entry.use for entry in resolved.phases] == ["change-build", "review", "retro", "landing"]


def test_the_change_build_phase_has_the_steps_plan_then_build():
    entry = _shipped()["change"].entry("change-build")

    assert [step.id for step in entry.steps] == ["plan", "build"]
    assert entry.step_groups == [["plan"], ["build"]]


def test_plan_and_build_are_steps_of_the_senior_developer():
    assert _frontmatter(PLAN)["agent"] == "senior-developer"
    assert _frontmatter(BUILD)["agent"] == "senior-developer"


def test_the_change_recipe_needs_a_story_or_task_and_a_worktree():
    recipe = _shipped()["change"].recipe

    assert recipe.work_item.mode == "required"
    assert recipe.work_item.types == ["story", "task"]
    assert recipe.worktree is True
