"""The shipped `change` recipe and its `change-build` phase (plan, then build), and the texts that say
what they do: step texts, manifests, the shared review step, the triage step and the handbook.
"""

import re
from pathlib import Path

import pytest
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
CHANGE_BUILD_MANIFEST = CHANGE_BUILD / "manifest.md"
RECIPE = DATA / "recipes" / "change.md"
REVIEW = PHASES / "review" / "review.md"
REPRODUCE = PHASES / "triage" / "reproduce.md"
TRIAGE_MANIFEST = PHASES / "triage" / "manifest.md"
HANDBOOK = ROOT / "docs" / "handbook" / "recipes" / "change.md"
HANDBOOK_BUGFIX = ROOT / "docs" / "handbook" / "recipes" / "bugfix.md"
HANDBOOK_INDEX = ROOT / "docs" / "handbook" / "README.md"
HANDBOOK_STORAGE = ROOT / "docs" / "handbook" / "storage.md"
README = ROOT / "README.md"
CONCEPT = ROOT / "docs" / "concept.md"


def _flat(path):
    return " ".join(path.read_text(encoding="utf-8").split())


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


def test_the_shipped_change_files_do_not_call_themselves_project_local():
    for path in (RECIPE, CHANGE_BUILD_MANIFEST, PLAN, BUILD):
        assert "project-local" not in _flat(path)


PINS = [
    # plan step text
    (PLAN, "You write no file and make no commit, by instruction: return the plan as your result."),
    (PLAN, "Do not decide what the item leaves open"),
    (PLAN, "The criteria you will meet in this run."),
    (PLAN, "If one cannot be met within the item's scope, say so now rather than at the end."),
    (PLAN, "**What changes.**"),
    (PLAN, "**What stays.** What you deliberately leave as it is, although it lies near the change."),
    (PLAN, "each with the options, what each means and your recommendation."),
    (PLAN, "1. Show the plan to the human. It is not committed and no file is written for it."),
    (PLAN, "Stop for the human as the project's `companion_level` says"),
    (PLAN, "this step has no stop rule of its own."),
    (PLAN, "With no open decision and companion level `exceptions` the run continues without a prompt."),
    (PLAN, "An open decision is always put to the human before `build`, whatever the companion level,"),
    (PLAN, "and the answers go into the briefing of `build`."),
    (PLAN, "In a session without a human (unattended), an open decision is not guessed:"),
    (PLAN, 'run `ccpr item ask <id> "<question>"` with the question and its recommendation,'),
    (PLAN, "do not mark this step done and stop."),
    (PLAN, "The item goes back to `open` with the question in its ticket."),
    (PLAN, "Mark the step done with `ccpr step done plan`."),
    (PLAN, "Read the code the item touches, so the plan rests on what is there."),
    (PLAN, "**Acceptance criteria.**"),
    (PLAN, "The files, behaviours and tests this run changes, and how you will build it test-first."),
    (PLAN, "**Open decisions.** Every decision the item does not make and the build needs,"),
    (PLAN, 'Write "none" if there is no open decision.'),
    (PLAN, "(`ccpr.config.yml`);"),
    # build step text
    (BUILD, "Build what the agreed plan says."),
    (BUILD, "the `plan` step's result with the human's answers to its open decisions"),
    (BUILD, "stop and say so; file what you found outside the item as an inbox entry."),
    (BUILD, "For each acceptance criterion of the plan:"),
    # manifest and recipe
    (CHANGE_BUILD_MANIFEST, "`senior-developer` first plans the run's work item (step `plan`), then implements it"),
    (RECIPE, "`senior-developer` first plans the item (`plan`: what changes, what stays, every open decision with a"),
    (RECIPE, "shown to the human, nothing committed), then implements it test-first (`build`)."),
    # shared review step
    (REVIEW, "Do the texts that describe the changed behaviour (the orchestrator brief, the handbook, step texts)"),
    (REVIEW, "The reviewer checks whether the run updated them;"),
    (REVIEW, "a text left describing the old behaviour is a finding."),
    # bugfix triage
    (REPRODUCE, "**List the open decisions** the fix needs and nobody made, next to the root cause."),
    (REPRODUCE, "Each has its options and your recommendation."),
    (REPRODUCE, "## Open Decisions"),
    (REPRODUCE, "a task can be built with the `change` recipe."),
    (TRIAGE_MANIFEST, "The note also lists, next to the root cause, the open decisions the fix needs,"),
    (TRIAGE_MANIFEST, "each with a recommendation; `bugfix` has no `plan` step, so triage is where they are reported."),
    # handbook page
    (HANDBOOK, "| `change-build` | `senior-developer`: step `plan`, then step `build` | `qa-tester` |"),
    (HANDBOOK, "The `senior-developer` reads the work item and the code it touches and returns a plan."),
    (
        HANDBOOK,
        "The plan says which acceptance criteria the run meets, what changes, what deliberately stays as it is,",
    ),
    (HANDBOOK, "and every open decision, each with your options and a recommendation."),
    (HANDBOOK, "Whether it then stops for you follows the project's `companion_level`;"),
    (HANDBOOK, "and your answers go into the briefing of `build`."),
    (HANDBOOK, "The `senior-developer` builds what the agreed plan says, test-first:"),
    (HANDBOOK, "If the item turns out to need more than the plan or a decision nobody made, it stops and says so."),
    (HANDBOOK, "These phases are shared with [bugfix](bugfix.md#review);"),
    (HANDBOOK, "The resolver keeps the first definition it loads,"),
    (HANDBOOK, "the engine takes the steps of a phase from the installed recipe,"),
    (HANDBOOK, "After the upgrade such a project has every id twice,"),
    (HANDBOOK, "The first step of `change-build` is `plan`."),
    (HANDBOOK, "It writes no file and makes no commit."),
    (HANDBOOK, "The orchestrator shows you the plan. Nothing is committed for it."),
    (HANDBOOK, "the step has no stop rule of its own."),
    (HANDBOOK, "With no open decision and the level `exceptions`, the run continues without a prompt."),
    (HANDBOOK, "An open decision is always put to you before `build` starts,"),
    (HANDBOOK, "the orchestrator parks the item with `ccpr item ask` and stops."),
    (HANDBOOK, "In a `change` run the reviewer also checks whether the texts that describe the changed behaviour"),
    (HANDBOOK, "were updated in the run."),
    (HANDBOOK, "The work item is required and must be a story or a task."),
    (HANDBOOK, "`ccpr check` reports `duplicate recipe id 'change', also defined at` the shipped path."),
    (
        HANDBOOK,
        "the shipped data is loaded before `.ccpr-local/` (`resolve()` and `_dedupe()` in `src/ccpr/resolver.py`)",
    ),
    (HANDBOOK, "so a run uses the shipped copy and the local one is ignored."),
    (HANDBOOK, "Remove the local `change` recipe and `change-build` phase after upgrading."),
    (HANDBOOK, "Finish or abandon an open `change` run that is still in `change-build` before you upgrade:"),
    (HANDBOOK, "such a run is asked for `plan` again even when its `build` is done."),
    (HANDBOOK, "A run that has already passed `change-build` is not affected."),
    (HANDBOOK_BUGFIX, "a task you can build with [change](change.md);"),
    (
        HANDBOOK_BUGFIX,
        "Next to the root cause it reports the open decisions the fix needs, each with a recommendation,",
    ),
    (
        HANDBOOK_BUGFIX,
        "in a section `Open Decisions` (the gate does not check that section); `bugfix` has no plan step.",
    ),
    # lists of shipped recipes
    (HANDBOOK_INDEX, "[change](recipes/change.md)"),
    (HANDBOOK_STORAGE, "`tutor`, `bugfix`, `change`, `inbox-triage`,"),
    (README, "- **`change`**: build one planned story or task test-first: plan, build, review, retro."),
    (README, "Used by `bugfix`, `change`, `inbox-triage`, `backlog-review` and `release`"),
    (CONCEPT, "Eight recipes (`tutor`, `bugfix`, `change`, `inbox-triage`,"),
]


@pytest.mark.parametrize(("path", "sentence"), PINS, ids=[f"{p.name}-{i}" for i, (p, _s) in enumerate(PINS)])
def test_the_text_says(path, sentence):
    assert sentence in _flat(path)


def test_the_unattended_stop_is_in_the_orchestrator_part_not_the_agent_constraints():
    constraints = " ".join(_frontmatter(PLAN)["constraints"])

    assert "ccpr item ask" not in constraints
    assert re.search(r"Orchestrator, once the plan comes back", PLAN.read_text(encoding="utf-8"))
