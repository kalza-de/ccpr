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
FIX_IMPLEMENT = PHASES / "fix" / "implement.md"
FIX_MANIFEST = PHASES / "fix" / "manifest.md"
HANDBOOK = ROOT / "docs" / "handbook" / "recipes" / "change.md"
HANDBOOK_BUGFIX = ROOT / "docs" / "handbook" / "recipes" / "bugfix.md"
BRIEF = DATA / "orchestrator" / "BRIEF.md"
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
    (
        PLAN,
        "End this part with an **Unmet criteria:** entry, a list of each criterion that cannot be met within the item's"
        " scope with the reason, or `all met`.",
    ),
    (
        PLAN,
        "Read the **Unmet criteria:** entry at the end of part 1 of the plan; anything but `all met` counts as a"
        " criterion that cannot be met.",
    ),
    (PLAN, "**What changes.**"),
    (PLAN, "**What stays.** What you deliberately leave as it is, although it lies near the change."),
    (PLAN, "each with the options, what each means and your recommendation."),
    (PLAN, "1. Show the plan to the human. It is not committed and no file is written for it."),
    (PLAN, "The step always stops for the human, whatever the companion level, in two cases:"),
    (
        PLAN,
        "the plan lists an open decision, or the plan says an acceptance criterion cannot be met within the item's scope.",
    ),
    (PLAN, "Otherwise stop for the human as the project's `companion_level` says (`ccpr.config.yml`)."),
    (
        PLAN,
        "A criterion that cannot be met within the item's scope is shown to the human with the criterion and the reason,",
    ),
    (PLAN, "and the human is asked whether the run continues without it."),
    (PLAN, "The human's answer goes into the `build` briefing like the answers to open decisions."),
    (PLAN, "With no open decision and companion level `exceptions` the run continues without a prompt."),
    (PLAN, "An open decision is always put to the human before `build`, whatever the companion level."),
    (PLAN, "The orchestrator hands the plan,"),
    (PLAN, "with any change the human made to it and the answers to its open decisions,"),
    (PLAN, "to `build` in its briefing."),
    (PLAN, "A session in which no human can answer a question, such as a headless `claude -p` session, is unattended."),
    (PLAN, "In it an open decision is not guessed:"),
    (
        PLAN,
        'record each open decision and each criterion that cannot be met as its own `ccpr item note <id> "<question>"`,',
    ),
    (PLAN, "one note per decision, with that decision's options and recommendation,"),
    (PLAN, "each kept short (an item note is limited to 2000 characters);"),
    (PLAN, "do not mark this step done and stop."),
    (PLAN, "The run stays open at `plan` until a human answers."),
    (PLAN, "Mark the step done with `ccpr step done plan`."),
    (PLAN, "Read the code the item touches, so the plan rests on what is there."),
    (PLAN, "**Acceptance criteria.**"),
    (PLAN, "The files, behaviours and tests this run changes, and how you will build it test-first."),
    (PLAN, "**Open decisions.** Every decision the item does not make and the build needs,"),
    (PLAN, 'Write "none" if there is no open decision.'),
    # build step text
    (BUILD, "Build what the agreed plan says."),
    (BUILD, "the `plan` step's result with"),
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
    # bugfix triage: open decisions are put to the human
    (REPRODUCE, "Orchestrator, before this step is marked done:"),
    (
        REPRODUCE,
        "when the note's Classification is `bug` and its `Open Decisions` section lists at least one decision,",
    ),
    (
        REPRODUCE,
        "put every listed decision to the human, whatever the project's `companion_level` (`ccpr.config.yml`).",
    ),
    (REPRODUCE, "Write the answers into the note under a section `## Human Decisions` after `## Open Decisions`:"),
    (REPRODUCE, "per decision the question, the human's answer and the date."),
    (REPRODUCE, "Then mark the step done; `ccpr step done` commits the note with the answers,"),
    (REPRODUCE, "so the triage gate's judge and the fix step see them."),
    (REPRODUCE, "With `none` there is nothing to ask and no `Human Decisions` section is written."),
    (
        REPRODUCE,
        "A session in which no human can answer a question, such as a headless `claude -p` session, is unattended.",
    ),
    (REPRODUCE, "In it an open decision is not guessed:"),
    (REPRODUCE, "if the run has a work item, record each open decision as its own"),
    (REPRODUCE, '`ccpr item note <id> "<question>"`, one note per decision,'),
    (REPRODUCE, "with that decision's options and recommendation,"),
    (REPRODUCE, "each kept short (an item note is limited to 2000 characters);"),
    (REPRODUCE, "with or without a work item, do not mark this step done and stop."),
    (REPRODUCE, "The run stays open at `triage` until a human answers."),
    (
        REPRODUCE,
        "- **`bug`**: the run continues to `fix` once every open decision the note lists is answered in `Human Decisions`.",
    ),
    (REPRODUCE, "The template has no `Human Decisions` section; the orchestrator adds it."),
    (
        REPRODUCE,
        "If the triage gate fails and the note is rewritten, ask the human again for every decision whose options or recommendation changed or that is new,",
    ),
    (REPRODUCE, "and replace its answer under `Human Decisions`;"),
    (REPRODUCE, "an answer to a decision that is unchanged stays."),
    (REPRODUCE, "The answer to a decision the rewritten note no longer lists is removed."),
    (REPRODUCE, "Orchestrator: once this step is marked done, record the classification"),
    (
        TRIAGE_MANIFEST,
        "The orchestrator puts them to the human before the step is done and records the answers in the note's `Human Decisions` section.",
    ),
    # bugfix fix: the developer builds on the human's answers
    (
        FIX_IMPLEMENT,
        "for the root cause and reproduction steps triage already established, and for its `Open Decisions` and `Human Decisions` sections.",
    ),
    (FIX_IMPLEMENT, "Build what the human's answers in `Human Decisions` say."),
    (FIX_IMPLEMENT, "Do not settle a listed open decision alone:"),
    (FIX_IMPLEMENT, "if a decision listed under `Open Decisions` has no answer in `Human Decisions`,"),
    (FIX_IMPLEMENT, "or the fix needs a decision the note does not list, stop and say so."),
    (FIX_MANIFEST, "The fix builds on the human's answers in the triage note's `Human Decisions` section."),
    # bugfix handbook: open decisions
    (
        HANDBOOK_BUGFIX,
        "The orchestrator always puts these open decisions to you before `fix`, whatever the companion level.",
    ),
    (HANDBOOK_BUGFIX, "It writes your answers into the note under `Human Decisions`."),
    (HANDBOOK_BUGFIX, "If the triage gate fails and the note is rewritten,"),
    (
        HANDBOOK_BUGFIX,
        "the orchestrator asks you again for every decision whose options or recommendation changed",
    ),
    (HANDBOOK_BUGFIX, "and for every new one, and replaces your answer under `Human Decisions`."),
    (HANDBOOK_BUGFIX, "Your answer to a decision that is unchanged stays,"),
    (HANDBOOK_BUGFIX, "and the answer to a decision the rewritten note no longer lists is removed."),
    (
        HANDBOOK_BUGFIX,
        "In a session without a human the run waits at `triage`, and the orchestrator notes each open decision on the work item, if there is one, one note per decision.",
    ),
    (
        HANDBOOK_BUGFIX,
        "| `bug` | Reproducible, a real defect | the run continues with `fix` once every open decision the note lists is answered |",
    ),
    (HANDBOOK_BUGFIX, "The fix builds on your answers in `Human Decisions`."),
    (HANDBOOK_BUGFIX, "The developer does not decide a listed open decision alone:"),
    (
        HANDBOOK_BUGFIX,
        "it stops and says so when a listed decision has no answer or the fix needs a decision the note does not list.",
    ),
    # handbook page
    (HANDBOOK, "| `change-build` | `senior-developer`: step `plan`, then step `build` | `qa-tester` |"),
    (HANDBOOK, "The `senior-developer` reads the work item and the code it touches and returns a plan."),
    (
        HANDBOOK,
        "The plan says which acceptance criteria the run meets, what changes, what deliberately stays as it is,",
    ),
    (HANDBOOK, "and every open decision, each with your options and a recommendation."),
    (HANDBOOK, "The orchestrator hands the plan,"),
    (HANDBOOK, "with any change you made to it and your answers to its open decisions,"),
    (HANDBOOK, "to `build` in its briefing."),
    (HANDBOOK, "The `senior-developer` builds what the agreed plan says, test-first:"),
    (HANDBOOK, "If the item turns out to need more than the plan or a decision nobody made, it stops and says so."),
    (HANDBOOK, "These phases are shared with [bugfix](bugfix.md#review);"),
    (HANDBOOK, "The resolver keeps the first definition it loads,"),
    (HANDBOOK, "the engine takes the steps of a phase from the installed recipe,"),
    (HANDBOOK, "After the upgrade such a project has every id twice,"),
    (HANDBOOK, "The first step of `change-build` is `plan`."),
    (HANDBOOK, "It writes no file and makes no commit."),
    (HANDBOOK, "The orchestrator shows you the plan. Nothing is committed for it."),
    (HANDBOOK, "It always stops for you, whatever the companion level, on an open decision"),
    (HANDBOOK, "or on an acceptance criterion that cannot be met within the item's scope."),
    (HANDBOOK, "Otherwise the project's `companion_level` decides whether it stops."),
    (HANDBOOK, "With no open decision and the level `exceptions`, the run continues without a prompt."),
    (HANDBOOK, "An open decision is always put to you before `build` starts."),
    (
        HANDBOOK,
        "the orchestrator records each such decision and each criterion that cannot be met as its own note on the item",
    ),
    (HANDBOOK, "with `ccpr item note` and stops."),
    (HANDBOOK, "Each note is kept short, since an item note is limited to 2000 characters."),
    (
        HANDBOOK,
        "Part 1 of the plan, the acceptance criteria, ends with an `Unmet criteria` entry,"
        " a list of each criterion that cannot be met, or `all met`; parts 2 to 4 follow it.",
    ),
    (
        HANDBOOK,
        "For a criterion that cannot be met, the orchestrator shows you which one and why"
        " and asks whether the run continues without it.",
    ),
    (HANDBOOK, "Your answer goes into the `build` briefing like your answers to open decisions."),
    (
        HANDBOOK,
        "A session in which no human can answer a question, such as a headless `claude -p` session, counts as unattended.",
    ),
    (HANDBOOK, "The run waits at `plan`."),
    (
        HANDBOOK,
        "The reviewer also checks, in `change` as in `bugfix`, whether the texts that describe the changed behaviour",
    ),
    (HANDBOOK, "(orchestrator brief, handbook, step texts) were updated in the run;"),
    (HANDBOOK, "a text left describing the old behaviour is a finding."),
    (HANDBOOK, "The work item is required and must be a story or a task."),
    (HANDBOOK, "`ccpr check` reports `duplicate recipe id 'change', also defined at` the shipped path."),
    (
        HANDBOOK,
        "the shipped data is loaded before `.ccpr-custom/` (`resolve()` and `_dedupe()` in `src/ccpr/resolver.py`)",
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
    # plan step text, the rest
    (PLAN, "Read the work item before anything else."),
    (PLAN, "Read the run's work item first (`ccpr runs --json` gives this run's work_item,"),
    (PLAN, "Its acceptance criteria are the specification; do not widen the scope."),
    (PLAN, "every decision nobody made is listed as an open decision with your recommendation,"),
    (PLAN, "and you build nothing on a guess."),
    (PLAN, "`ccpr runs --json` names the run's work item."),
    (PLAN, "Return a plan with these parts:"),
    (PLAN, "Orchestrator, once the plan comes back:"),
    # build step text, the rest
    (
        BUILD,
        "Build what the agreed plan says. If the item turns out to need more than the plan or a decision nobody made,",
    ),
    (BUILD, "Read the work item and the agreed plan"),
    (BUILD, "the human's changes and answers to its open decisions, handed to you in your briefing)"),
    (BUILD, "before anything else."),
    (BUILD, "**Red** (a failing test, or for a removal: identify the mechanism's code and tests),"),
    (BUILD, "**Green** (the change), **Refactor** only within what you just touched."),
    (BUILD, "is proven by temporarily breaking the code under test: each such test must fail for the right reason."),
    (BUILD, "Revert the break, never commit it, and report what failed."),
    (BUILD, "Run the full configured `tests` and `lint` commands. Everything green."),
    (BUILD, "Run them in the foreground with a tool timeout that covers the whole suite with headroom"),
    (BUILD, "(the maximum the tool allows); never start them in the background and wait for them."),
    (BUILD, "Commit per cycle as the constraints say."),
    (BUILD, "The run id is `ccpr status --json`'s `run` field;"),
    (BUILD, "A test that pins behaviour already built in this run, and so is green at once,"),
    (PLAN, "The run id is `ccpr status --json`'s `run` field;"),
    # manifest and recipe, the rest
    (
        CHANGE_BUILD_MANIFEST,
        "The work item is the specification: its description and acceptance criteria say what to do,",
    ),
    (CHANGE_BUILD_MANIFEST, "and its scope is the limit."),
    (
        RECIPE,
        "Its gate re-runs tests and lint, and `qa-tester` checks the diff against the item's acceptance criteria and scope.",
    ),
    (RECIPE, "every open decision with a recommendation, shown to the human, nothing committed),"),
    # shared review step, the rest
    (REVIEW, "say what the code now does?"),
    # bugfix triage, the rest
    (REPRODUCE, "5. **Classify** into exactly one of:"),
    (REPRODUCE, "6. Write `.ccpr-docs/bugfix/<run>-triage.md`:"),
    (REPRODUCE, "[Each decision the fix needs and nobody made, with its options and your recommendation, or `none`.]"),
    (
        REPRODUCE,
        "no other agent writes items or milestones) and tell the user where it landed; a task can be built with the `change` recipe.",
    ),
    # bugfix handbook row
    (
        HANDBOOK_BUGFIX,
        "the orchestrator first proposes an epic and a milestone and asks you, and you may leave either empty;",
    ),
    (
        HANDBOOK_BUGFIX,
        "then creates a work item for it (`ccpr item add`, type `task`, with the epic and milestone you chose)",
    ),
    (
        HANDBOOK_BUGFIX,
        "and tells you where it landed, a task you can build with [change](change.md); the run ends with the result `change-request`",
    ),
    # handbook page, the rest
    (
        HANDBOOK,
        "Implements one already planned work item, a story or a task, test-first, outside the `software-project` flow.",
    ),
    (HANDBOOK, "A `senior-developer` plans the change, you agree the plan, the same agent builds it,"),
    (HANDBOOK, "a `code-reviewer` reviews the result, a short retro follows,"),
    (HANDBOOK, "and a landing step brings the integration branch into the run's branch before the run closes."),
    (HANDBOOK, "The work item is the specification; its acceptance criteria are what the run is judged against."),
    (HANDBOOK, "| `review` | `code-reviewer`, then `senior-developer` | a fresh `code-reviewer` (twice) |"),
    (HANDBOOK, "With a regulatory pack named under `regulatory:` in `ccpr.config.yml`,"),
    (HANDBOOK, "the pack's criteria tagged `implementation` also apply to the `change-build` gate,"),
    (HANDBOOK, "as in the sprint."),
    (HANDBOOK, "`.ccpr-docs/reviews/<run>-review.md`, fix commits for the findings |"),
    (HANDBOOK, "| `retro` | the orchestrator | none (the report is checked by the engine) |"),
    (HANDBOOK, "`.ccpr-docs/retros/<run>-retro-0.md`, 0 to 3 instincts |"),
    (HANDBOOK, "| `landing` | `senior-developer` | a fresh `code-reviewer` |"),
    (HANDBOOK, "the integration branch merged into the run's branch, in the worktree |"),
    (HANDBOOK, "| the plan shown to you, then the tested change, committed |"),
    (HANDBOOK, "After `landing`, the definition of done is checked once"),
    (
        HANDBOOK,
        "The orchestrator (your main Claude Code session) talks to you and runs every command that moves the run;",
    ),
    (HANDBOOK, "subagents only read run state and report back."),
    (HANDBOOK, "| A story or task is already in the tracker and ready | A bug: [bugfix](bugfix.md) |"),
    (HANDBOOK, "| You want a plan you agree before code exists, and a review afterwards |"),
    (HANDBOOK, "The item needs design decisions nobody has made: clarify it in the tracker first,"),
    (HANDBOOK, "or use [software-project](software-project.md) |"),
    (HANDBOOK, "| | An epic: pick its items one by one |"),
    (HANDBOOK, "ccpr runs start change --work-item <id>"),
    (HANDBOOK, "The run builds in its own git worktree, `<project>.worktrees/<run id>`, on the branch `run/<run id>`;"),
    (HANDBOOK, "your session stays in the main checkout."),
    (HANDBOOK, "Set `commands.tests` and `commands.lint` in `ccpr.config.yml` first:"),
    (HANDBOOK, "the `change-build` gate and the definition of done run both."),
    (HANDBOOK, "In an unattended session an open decision is not guessed:"),
    (BRIEF, "a manual exit criterion, the third consecutive gate-attempt failure"),
    (BRIEF, "any run handoff recommendation, and, in a `change` run,"),
    (BRIEF, "an open decision or an acceptance criterion that cannot be met in scope, returned by the `plan` step,"),
    (BRIEF, "and, in a `bugfix` run, an open decision listed in the triage note."),
    (BRIEF, "Those are never something to wave through on your own."),
    (HANDBOOK, "a failing test, then the change, then a refactoring inside what was just touched,"),
    (HANDBOOK, "one commit per cycle with the item id in the body."),
    (HANDBOOK, "The gate re-runs `commands.tests` and `commands.lint`."),
    (
        HANDBOOK,
        "A `qa-tester` judges the diff against the work item: every acceptance criterion the run took on is met,",
    ),
    (HANDBOOK, "new or changed behaviour has a test that fails without the change,"),
    (HANDBOOK, "and nothing outside the item's scope rides along."),
    (HANDBOOK, "read there how the review report, the gate and the overruling of a Critical finding work."),
    (HANDBOOK, "(orchestrator brief, handbook, step texts)"),
    (HANDBOOK, "After the last gate, the definition of done is checked: `commands.tests` and `commands.lint` pass,"),
    (HANDBOOK, "no unresolved Critical finding remains in the review report,"),
    (HANDBOOK, "and a `qa-tester` confirms that every acceptance criterion the run took on is met,"),
    (HANDBOOK, "or that the review report or a follow-up work item names the reason for each one left out."),
    (HANDBOOK, "When all pass, the run merges `run/<run id>` into the integration branch with `git merge --no-ff`,"),
    (HANDBOOK, "removes the worktree, deletes the branch and sets the work item to `done`."),
    (HANDBOOK, "Pushing stays with you."),
    (HANDBOOK, "The ways a run ends without that, and the item reset, are the same as for `bugfix`:"),
    (
        HANDBOOK,
        "Before ccpr shipped `change`, a project could carry its own recipe `change` and phase `change-build` in `.ccpr-custom/`.",
    ),
    (HANDBOOK, "| The change and its tests | the merge commit of `run/<run id>` on the integration branch |"),
    (HANDBOOK, "| Review report | `.ccpr-docs/reviews/<run>-review.md` |"),
    (HANDBOOK, "| Retro report and instincts | `.ccpr-docs/retros/<run>-retro-0.md`;"),
    (HANDBOOK, "instinct commits on agent memory or `.claude/rules/` |"),
    (
        HANDBOOK,
        "| Run state | `.ccpr-state/runs/change-<4 hex>.md` with `status: closed`, plus the `chore(ccpr)` commits |",
    ),
    (HANDBOOK, "| Work item | `in-progress` during the run, then `done` |"),
]


@pytest.mark.parametrize(("path", "sentence"), PINS, ids=[f"{p.name}-{i}" for i, (p, _s) in enumerate(PINS)])
def test_the_text_says(path, sentence):
    assert sentence in _flat(path)


@pytest.mark.parametrize("path", [PLAN, HANDBOOK, REPRODUCE], ids=["plan", "handbook", "reproduce"])
@pytest.mark.parametrize("claim", ["so no note exceeds", "so that no note exceeds"])
def test_no_text_claims_that_one_note_per_decision_fits_the_limit(path, claim):
    assert claim not in _flat(path)


def test_the_unattended_stop_is_in_the_orchestrator_part_not_the_agent_constraints():
    constraints = " ".join(_frontmatter(PLAN)["constraints"])

    assert "ccpr item note" not in constraints
    assert "ccpr item ask" not in constraints
    assert "ccpr item ask" not in PLAN.read_text(encoding="utf-8")
    assert re.search(r"Orchestrator, once the plan comes back", PLAN.read_text(encoding="utf-8"))


def test_the_fix_step_constraints_forbid_settling_an_open_decision_alone():
    constraints = " ".join(_frontmatter(FIX_IMPLEMENT)["constraints"])

    assert "Do not settle an open decision alone: build what the `Human Decisions` section of" in constraints
    assert "-triage.md answers; if a decision listed under `Open Decisions` has no answer there," in constraints
    assert "the fix needs a decision the note does not list" in constraints
    assert "stop and say so" in constraints


def test_the_triage_note_template_has_no_human_decisions_section():
    text = REPRODUCE.read_text(encoding="utf-8")
    template = re.search(r"```markdown\n(.*?)\n   ```", text, re.DOTALL)

    assert template is not None
    assert "## Open Decisions" in template.group(1)
    assert "## Human Decisions" not in template.group(1)


def test_the_unmet_criteria_form_is_an_entry_at_the_end_of_part_one_not_a_line_of_the_plan():
    assert "`Unmet criteria` line" not in _flat(PLAN)
    assert "plan ends with an `Unmet criteria`" not in _flat(HANDBOOK)


def test_the_unattended_sentence_of_the_change_handbook_is_not_a_comma_splice():
    assert "and stops, each note is kept short" not in _flat(HANDBOOK)
