"""The sentences the shared `test-env` steps added to or changed in step texts, manifests, recipes and handbook
pages, each pinned as written to the test that makes it true (the engine side is in `test_shipped_test_env.py` and
`test_cli_engine_bugfix_test_env.py`; a sentence with `None` states a rule only an agent follows). Every pin only
asserts that its sentence is still in its section.
"""

from pathlib import Path

import re

import pytest

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "src" / "ccpr" / "data"
TEST_ENV = DATA / "phases" / "test-env"
P4 = DATA / "phases" / "p4-planning"
FIX = DATA / "phases" / "fix"
BUGFIX_PAGE = ROOT / "docs" / "handbook" / "recipes" / "bugfix.md"
PROJECT_PAGE = ROOT / "docs" / "handbook" / "recipes" / "software-project.md"

WALK = "test_cli_engine_bugfix_test_env.py"
P4_WALK = "test_cli_engine_software_project_recipe.py::test_p4_step_prompts_carry_the_rules_the_engine_cannot_check"
STRUCTURE = "test_shipped_test_env.py"
CONFIG_WRITE = "test_commands_config_cmd.py::test_write_answers_built_from_show_json_keep_regulatory_and_recipe_sources"


def _flat(path, start=None, end=None):
    text = path.read_text(encoding="utf-8")
    begin = text.index(start) if start else 0
    stop = text.index(end, begin) if end else len(text)
    return " ".join(text[begin:stop].split())


# name -> (file, section start or None, section end or None, [(sentence, test)])
SECTIONS = {}

SECTIONS["ensure-constraints"] = (
    TEST_ENV / "ensure.md",
    "constraints:",
    "---\nFind out",
    [
        (
            "Do not edit ccpr.config.yml: propose the `tests` command (and a `setup` command if the environment needs one) "
            "in the record file; the `configure` step applies them with the human.",
            None,
        ),
        (
            "Each proposed command runs without a shell: a single program with arguments, from the repository root. "
            "No `&&`, `;`, pipes, redirects, `cd` or `VAR=value` prefixes; if more is needed, wrap it in a Makefile "
            "target or a script (`make test`, `./scripts/test.sh`).",
            P4_WALK,
        ),
        (
            "Commit your setup work (Conventional Commits): stage only the files you created or changed, by explicit "
            "path (`git add <paths>`, never `git add -A` or `git add .`), check `git status` before committing, and "
            "never include `.ccpr-state/`.",
            P4_WALK,
        ),
        ("In a run with a worktree use `git -C <worktree> ...`.", None),
        (
            "Leave only git-ignored output in the worktree: any other new file makes the definition of done fail at its "
            "`landed` check.",
            "test_cli_bugfix_worktree_run.py::test_output_of_the_tests_command_that_git_does_not_ignore_fails_the_dod_by_landed",
        ),
        (
            "Never ask the human to skip the test environment: without a runnable test suite the phase cannot pass.",
            None,
        ),
    ],
)

SECTIONS["ensure-body"] = (
    TEST_ENV / "ensure.md",
    "Find out whether",
    None,
    [
        (
            "Find out whether the project can run its tests, and make it able to when it cannot.",
            None,
        ),
        (
            "Run it in the foreground with a tool timeout that covers the whole suite with headroom (the maximum the "
            "tool allows);",
            None,
        ),
        ("never start it in the background and wait for it.", None),
        ("The run id is `ccpr status --json`'s `run` field.", None),
        ("Take the command to check: `commands.tests` of `ccpr config show --json`.", None),
        (
            "A P4 run without one takes the `tests` command proposed in `## Setup` of `.ccpr-docs/project/plan.md`.",
            None,
        ),
        ("Run it from the repository root.", None),
        (
            "In a run with a worktree (`ccpr status --json` has a `worktree` field) run it there, in a subshell, "
            "`(cd <worktree> && <tests command>)`, so the session stays in the main checkout.",
            None,
        ),
        ("Note its exit code and the last lines of its output.", None),
        ("Sort the result:", None),
        ("It exits 0: the test environment is **present**. Set up nothing.", WALK),
        (
            "It ran tests and some failed: the environment is **present, red before the fix**. Set up nothing, keep "
            "the failing summary (the names of the failed tests and their count) and finish this step.",
            None,
        ),
        (
            "A red suite is the reason for the run, not a missing environment; the exit criterion of the phase still "
            "needs it green.",
            "test_cli_engine_bugfix_recipe.py::test_bugfix_recipe_fix_phase_command_criterion_failing_blocks_progress",
        ),
        (
            "There is no `tests` command, the command is not found, there is no runner, or nothing was collected "
            "(pytest exits 5 without tests, jest exits 1 without `--passWithNoTests`): **set up** the environment, "
            "see step 4.",
            P4_WALK,
        ),
        (
            "Any other outcome (a timeout, a collection or import error, a usage error such as pytest exit 2 or 4) "
            "sets up nothing:",
            None,
        ),
        ("it is recorded as **present, red before the fix** with the summary of the output,", None),
        ("and the step finishes.", None),
        (
            "Set up: layout, test runner and one real smoke test that runs and passes, for the stack of "
            "`.ccpr-docs/project/architecture.md` when the project has it.",
            None,
        ),
        ("Do not rely on an empty suite.", None),
        (
            "Touch only what testing needs (runner, its configuration, the smoke test), nothing else.",
            None,
        ),
        (
            "Run the proposed `tests` command exactly as you will propose it, from the repository root (in the worktree "
            "for a run with one), and record its exit code. It must exit 0.",
            None,
        ),
        (
            "Write the record file `.ccpr-docs/test-env/<run>-test-env.md` in the main checkout, also for a run with a "
            "worktree.",
            f"{STRUCTURE}::test_the_test_env_container_declares_the_record_file_and_no_exit_criterion",
        ),
        ("Headings and content:", None),
        ("`## Status`: exactly one of `present`, `present, red before the fix` or `set up`.", None),
        (
            "`## Commands`: one line per command, `` - `<name>`: `<command>` (exit <code>) ``, `tests` always in it; "
            "for `set up` these are the PROPOSED commands, otherwise the configured `tests` command.",
            None,
        ),
        (
            "`## Failing summary`: only for `present, red before the fix`, the failing tests from step 3 in a fenced "
            "block.",
            None,
        ),
    ],
)

SECTIONS["configure"] = (
    TEST_ENV / "configure.md",
    "inputs:",
    None,
    [
        (
            ".ccpr-docs/test-env/{run}-test-env.md",
            f"{STRUCTURE}::test_the_test_env_container_declares_the_record_file_and_no_exit_criterion",
        ),
        (
            "Put the commands the `ensure` step proposed into `ccpr.config.yml` with the human.",
            None,
        ),
        (
            "Performed by the orchestrator directly; subagents cannot talk to the human and must not edit "
            "`ccpr.config.yml`.",
            f"{STRUCTURE}::test_ensure_is_devops_work_and_configure_is_the_orchestrators",
        ),
        (
            "Read the record file `.ccpr-docs/test-env/<run>-test-env.md` (the run id is `ccpr status --json`'s `run` field) "
            "and `ccpr config show --json`.",
            None,
        ),
        (
            "The commands to compare are the record's `## Commands` and, in a P4 run, the `commands` proposed in "
            "`## Setup` of `.ccpr-docs/project/plan.md`.",
            None,
        ),
        (
            "When none of them differs from `commands` of the config (always so for the status `present` or `present, "
            "red before the fix`, unless P4 proposes more), there is nothing to change: ask nothing and mark the step done.",
            f"{WALK}::test_a_run_whose_implement_step_is_done_is_offered_the_test_env_steps",
        ),
        (
            "When the record and `plan.md` give a command under the same name, the record's command is the one in the "
            "map;",
            None,
        ),
        ("name the differing `plan.md` command when you show the map.", None),
        ("Otherwise show the human the commands that differ. Collect corrections and confirm.", None),
        (
            "Check every confirmed command: it runs without a shell (`shlex.split`, from the repository root), so it "
            "must be a single program with arguments -- no `&&`, `;`, pipes, redirects, `cd` or `VAR=value` prefixes "
            "-- and `tests` must be in the map.",
            P4_WALK,
        ),
        ("Send back anything else to be wrapped in a Makefile target or a script.", None),
        (
            "Commands, with the reconfigure flow of the `write` step of the `setup` phase.",
            "test_texts_named_references.py::test_the_text_names_the_phase_step_or_recipe_instead_of_its_data_path",
        ),
        (
            "Build the answers file programmatically from `ccpr config show --json`, do not retype it.",
            CONFIG_WRITE,
        ),
        ("Stop and tell the human if `show` exits non-zero or reports `exists: false`.", P4_WALK),
        (
            "Otherwise copy `config.work_items` and `config.companion_level` exactly, add the FULL confirmed `commands` "
            "map (a given `commands` replaces the old one, so keep existing entries you want to keep) and nothing else.",
            CONFIG_WRITE,
        ),
        ("The answers file lives outside the repository.", None),
        (
            "Run `ccpr config write --answers <file> --dry-run`: the diff must change `commands:` only -- anything else "
            "means stop and ask the human.",
            None,
        ),
        (
            'Show the diff, and only after the human\'s explicit "yes" run it again without `--dry-run`.',
            None,
        ),
    ],
)

SECTIONS["p4-setup"] = (
    P4 / "setup.md",
    "Make the project buildable",
    None,
    [
        ("Make the project buildable and testable:", None),
        ("repository layout for the chosen stack;", None),
        ("a CI pipeline as described in the architecture;", None),
        ("linter wired;", None),
        ("local development setup, documented briefly (a README section is fine).", None),
        (
            "The test runner and the smoke test are set up by the `test-env/ensure` step that follows this one; "
            "propose the `tests` command anyway.",
            f"{STRUCTURE}::test_p4_planning_checks_the_test_environment_between_setup_and_create_items",
        ),
        (
            "Run each proposed command except `tests` exactly as you will propose it, from the repository root, and "
            "record its exit code. Every command you ran must exit 0; the `test-env/ensure` step runs `tests`.",
            None,
        ),
        ("Then add to `.ccpr-docs/project/plan.md`:", None),
        (
            "`## Setup`: what you set up and where, and the PROPOSED `commands` for `ccpr.config.yml` as a name -> "
            "command list. `tests` is always in the map; add `lint` etc. where they exist. Give the exit code each "
            "returned when you ran it (none for `tests`).",
            None,
        ),
        ('`## Open Questions`: anything unresolved, or "none".', None),
    ],
)

SECTIONS["p4-create-items"] = (
    P4 / "create-items.md",
    "Turn the proposals",
    None,
    [
        (
            "Turn the proposals into work items with the human. Performed by the orchestrator directly; subagents "
            "cannot talk to the human and must not create work items or edit `ccpr.config.yml`.",
            None,
        ),
        (
            "Show the human the `## Backlog` and `## Order` proposal. Collect corrections (items dropped, merged, "
            "re-prioritised, another milestone) and confirm.",
            None,
        ),
        (
            "Update `## Backlog` and `## Order` in plan.md so they match what the human confirmed, and `## Setup` so "
            "its commands match `ccpr config show`: the commands were put into the config by the `test-env/configure` "
            "step before this one.",
            f"{STRUCTURE}::test_p4_planning_checks_the_test_environment_between_setup_and_create_items",
        ),
        (
            "Items, re-entrant: `ccpr runs --json` gives the epic id (the run's bound work item). `ccpr item list "
            "--json --epic <epic-id>` lists what exists; skip every confirmed item whose title already exists there. "
            'Create the rest with `ccpr item add --type story|task --title "<title>" --priority <priority> --parent '
            '<epic-id> --milestone "<milestone>" --body-file <file>`, where the scratch file holds the item\'s '
            "description and acceptance criteria from `## Backlog`.",
            P4_WALK,
        ),
        (
            "Afterwards run `ccpr item list --json --epic <epic-id>` again. Any child without a milestone (e.g. an "
            "existing item attached in P1) needs one: ask the human which, then `ccpr item set <id> --milestone "
            '"<name>"`.',
            P4_WALK,
        ),
        (
            "Append `## Plan Decision` to `.ccpr-docs/project/plan.md`: what the human changed against the proposals (in "
            "their words), the verbatim output of `ccpr item list --epic <epic-id>` and of `ccpr config show`, each in "
            "a fenced block, so a reviewer without Bash can check them. Keep `## Open Questions` (add it with "
            '"none" if empty).',
            None,
        ),
    ],
)

SECTIONS["p4-manifest"] = (
    P4 / "manifest.md",
    "- `setup` (`devops`)",
    "- `retro/reflect`",
    [
        (
            "`setup` (`devops`) makes the project buildable (layout, CI, linter) and proposes the `commands` for "
            "`ccpr.config.yml`. It does not edit the config itself.",
            None,
        ),
        (
            "`test-env/ensure` (`devops`) and `test-env/configure` (orchestrator) are the shared steps of the "
            "`test-env` phase (its manifest):",
            f"{STRUCTURE}::test_p4_planning_checks_the_test_environment_between_setup_and_create_items",
        ),
        (
            "`ensure` runs the proposed `tests` command and sets up the test runner and a smoke test when there is "
            "none, `configure` applies the commands with `ccpr config write` after the human's confirmation.",
            None,
        ),
        (
            "They run before the items exist, so a project without a runnable test suite stops here.",
            None,
        ),
        (
            "`create-items` (orchestrator) shows the backlog proposal to the human, creates the confirmed items under "
            "the epic and records the decision. Re-running it skips what exists.",
            None,
        ),
    ],
)

SECTIONS["test-env-manifest"] = (
    TEST_ENV / "manifest.md",
    "# Test environment",
    None,
    [
        ("# Test environment", None),
        (
            "Shared steps that check whether the project can run its tests and set the test environment up when it "
            "cannot.",
            None,
        ),
        (
            "They are not a phase of a recipe: the phases that need a runnable test suite (`p4-planning`, `fix`) "
            "reference the steps as `test-env/ensure` and `test-env/configure`, and keep their own exit criterion "
            "`command: tests`, which is where a missing or red suite stops the run.",
            f"{STRUCTURE}::test_the_test_env_container_declares_the_record_file_and_no_exit_criterion",
        ),
        ("A phase of its own would only add a gate stop.", None),
        ("## Who does what", None),
        (
            "`ensure` (`devops`) runs the configured `tests` command and sets up a runner and a smoke test when there "
            "is none. It proposes the commands and does not edit the config.",
            f"{STRUCTURE}::test_ensure_is_devops_work_and_configure_is_the_orchestrators",
        ),
        (
            "`configure` (orchestrator) writes the confirmed commands into `ccpr.config.yml` with the human, or does "
            "nothing when there is nothing to change.",
            f"{STRUCTURE}::test_ensure_is_devops_work_and_configure_is_the_orchestrators",
        ),
        ("## Why `may_change` and no exit", None),
        (
            "`ccpr.config.yml` is a protected path of the gate's default `unchanged` check; the phases that use the "
            "steps carry the same `may_change`, because a step reference does not inherit it.",
            f"{WALK}::test_the_fix_gate_passes_unchanged_when_ccpr_config_changed_in_the_fix_phase",
        ),
        (
            "The container has no exit criterion of its own: the using phase's exit decides.",
            f"{STRUCTURE}::test_the_test_env_container_declares_the_record_file_and_no_exit_criterion",
        ),
        ("## Where the steps are used", None),
        (
            "`p4-planning` (after `setup`, before `create-items`) and the `fix` phase of the `bugfix` recipe (before "
            "`implement`).",
            f"{STRUCTURE}::test_the_bugfix_fix_phase_checks_the_test_environment_before_implement",
        ),
        ("The record file `.ccpr-docs/test-env/{run}-test-env.md` is written by `ensure`.", None),
    ],
)

SECTIONS["fix-manifest"] = (
    FIX / "manifest.md",
    "The phase opens with",
    "`senior-developer` builds the fix",
    [
        (
            "The phase opens with the shared steps `test-env/ensure` and `test-env/configure` (the manifest of the "
            "`test-env` phase):",
            f"{STRUCTURE}::test_the_bugfix_fix_phase_checks_the_test_environment_before_implement",
        ),
        (
            "`devops` runs the configured tests in the worktree and sets up a runner and a smoke test when there is "
            "none, and the orchestrator puts the proposed commands into `ccpr.config.yml` with the human.",
            None,
        ),
        (
            "A suite that runs and is red on the unfixed tree does not stop them, because the bug is the reason for "
            "the run: `ensure` records `present, red before the fix` and `implement` starts.",
            None,
        ),
        (
            "`exit[0]` of this phase still needs the suite green.",
            "test_cli_engine_bugfix_recipe.py::test_bugfix_recipe_fix_phase_command_criterion_failing_blocks_progress",
        ),
    ],
)

SECTIONS["fix-implement"] = (
    FIX / "implement.md",
    "The `test-env/ensure` step",
    "For a run in a worktree",
    [
        (
            "The `test-env/ensure` step before this one has checked that the tests can run; its record is "
            "`.ccpr-docs/test-env/<run>-test-env.md`.",
            f"{STRUCTURE}::test_the_bugfix_fix_phase_checks_the_test_environment_before_implement",
        ),
        ("Do not set up a test runner here.", None),
        (
            "When the record's `## Status` is `present, red before the fix`, the failures it lists were there before "
            "your change: the regression test fails for the reason triage names, and the suite is green at step 4.",
            None,
        ),
        ("A failure the record lists that your bug did not cause is not fixed in this run.", None),
        ("Do not skip, delete, mark xfail or loosen such a test.", None),
        ("Stop instead, and say which tests fail and why they are unrelated to the bug.", None),
        (
            "The orchestrator files them as their own work item in the main session with `ccpr item add --type bug "
            '--title "<summary>" --priority <priority> --body-file <file>`,',
            None,
        ),
        ("naming the failing tests in the body,", None),
        ("and tells the human where it landed.", None),
        ("The run does not go on: the `fix` gate needs the suite green,", None),
        (
            "so the human decides whether that item is built first or the run ends with `ccpr runs abandon`.",
            None,
        ),
    ],
)

SECTIONS["bugfix-recipe"] = (
    DATA / "recipes" / "bugfix.md",
    "phases: `triage`",
    "## Work item",
    [
        (
            "`fix` first checks the test environment with the shared steps of the `test-env` phase (its manifest) and "
            "then builds a test-first regression test plus the minimal change,",
            f"{STRUCTURE}::test_the_bugfix_fix_phase_checks_the_test_environment_before_implement",
        ),
        (
            "**No fix without a runnable test suite.** The `fix` phase starts with `test-env/ensure` and "
            "`test-env/configure`: a project without a test runner gets one, with a smoke test, before the regression "
            "test is written. A suite that is red before the fix is recorded, not repaired.",
            None,
        ),
    ],
)

SECTIONS["project-recipe"] = (
    DATA / "recipes" / "software-project.md",
    "7. **p4-planning**",
    "8. **p5-sprint**",
    [
        (
            "a buildable project (CI, linter) with proposed commands, a check that the tests can run (the shared steps "
            "of the `test-env` phase, its manifest) with the commands put into `ccpr.config.yml` with the human's "
            "confirmation, then the items under the epic, then a retro.",
            f"{STRUCTURE}::test_p4_planning_checks_the_test_environment_between_setup_and_create_items",
        ),
    ],
)

SECTIONS["handbook-bugfix-fix"] = (
    BUGFIX_PAGE,
    "The phase opens with two shared steps",
    "`senior-developer` reads the triage note",
    [
        (
            "The phase opens with two shared steps, `test-env/ensure` and `test-env/configure`.",
            f"{STRUCTURE}::test_the_bugfix_fix_phase_checks_the_test_environment_before_implement",
        ),
        (
            "`devops` runs `commands.tests` in the worktree. When it passes, the test environment is present and nothing is set up.",
            None,
        ),
        (
            "When there is no `commands.tests`, the command is not found or no test is collected, `devops` sets up a "
            "test runner and a smoke test and proposes the commands;",
            None,
        ),
        (
            "the orchestrator shows them to you and, after your yes, writes them into `ccpr.config.yml` (a dry run "
            "first, whose diff changes `commands` only).",
            None,
        ),
        (
            'When the tests run and some fail, the step records "present, red before the fix" with the failing '
            "summary and the phase goes on, because the bug is the reason for the run;",
            None,
        ),
        (
            "the `fix` gate still needs the suite green.",
            "test_cli_engine_bugfix_recipe.py::test_bugfix_recipe_fix_phase_command_criterion_failing_blocks_progress",
        ),
        ("When there is nothing to change, you are asked nothing.", None),
        ("The record is `.ccpr-docs/test-env/<run>-test-env.md`.", None),
        (
            "A run started before the upgrade is offered `test-env/ensure` and, after it, `test-env/configure` as its "
            "remaining steps, also when `implement` is done.",
            f"{WALK}::test_a_run_whose_implement_step_is_done_is_offered_the_test_env_steps",
        ),
    ],
)

SECTIONS["handbook-bugfix-table"] = (
    BUGFIX_PAGE,
    "| `fix` |",
    "| `review` |",
    [
        (
            "| `fix` | `devops`, then `senior-developer` | `debugger` | the test environment, a regression test and the "
            "minimal fix, committed |",
            f"{STRUCTURE}::test_the_bugfix_recipe_puts_devops_into_the_fix_team",
        ),
    ],
)

SECTIONS["handbook-bugfix-start"] = (
    BUGFIX_PAGE,
    "You do not have to set",
    "The run builds in its own git worktree",
    [
        (
            "You do not have to set `commands.tests` in `ccpr.config.yml` before you start: the `fix` phase checks it "
            "and sets it up when it is missing (see [Fix](#fix)).",
            f"{STRUCTURE}::test_the_bugfix_fix_phase_checks_the_test_environment_before_implement",
        ),
        ("The `fix` gate and the definition of done both run it.", None),
        ("It runs without a shell (one command, no pipes or `&&`) with a time limit of 30 minutes.", None),
        (
            "A missing entry is an error; once the judgements are recorded in that call it counts as a failed gate "
            "attempt.",
            None,
        ),
    ],
)

SECTIONS["handbook-bugfix-pitfall"] = (
    BUGFIX_PAGE,
    "- **No runnable tests.**",
    "- **Wrong classification.**",
    [
        (
            "**No runnable tests.** The `fix` phase does not go on without a runnable test suite: `devops` sets a test "
            "environment up before `implement` and does not ask you to skip it.",
            f"{STRUCTURE}::test_the_bugfix_fix_phase_checks_the_test_environment_before_implement",
        ),
        (
            "A red suite alone does not stop the phase, but the `fix` gate and the definition of done fail until it is "
            "green.",
            "test_cli_engine_bugfix_recipe.py::test_bugfix_recipe_fix_phase_command_criterion_failing_blocks_progress",
        ),
    ],
)

SECTIONS["handbook-project-p4"] = (
    PROJECT_PAGE,
    "The `project-planner` proposes the backlog",
    "Check the commands carefully",
    [
        (
            "`devops` makes the project buildable (layout, CI, linter) and proposes the `commands` for "
            "`ccpr.config.yml`; it does not edit the config itself.",
            None,
        ),
        (
            "Then two shared steps, `test-env/ensure` and `test-env/configure`, check that the project can run its "
            "tests.",
            f"{STRUCTURE}::test_p4_planning_checks_the_test_environment_between_setup_and_create_items",
        ),
        (
            "`devops` runs the proposed `tests` command and sets up a test runner and a smoke test when there is none.",
            None,
        ),
        (
            "The orchestrator shows you the commands and, after your confirmation, writes them with `ccpr config "
            "write`.",
            None,
        ),
        ("The record is `.ccpr-docs/test-env/<run>-test-env.md`.", None),
        (
            "The orchestrator shows you the backlog proposal. After your confirmation it creates the items under the "
            "epic and records the decision in `.ccpr-docs/project/plan.md`. A retro closes the phase.",
            None,
        ),
        (
            "A run started before the upgrade is offered `test-env/ensure` and, after it, `test-env/configure` as its "
            "remaining steps.",
            f"{WALK}::test_a_run_whose_implement_step_is_done_is_offered_the_test_env_steps",
        ),
    ],
)

SECTIONS["handbook-project-row"] = (
    PROJECT_PAGE,
    "| P4 planning |",
    "| P5 sprint",
    [("build and test commands, a runnable test suite |", None)],
)


def _all_pins():
    return [(name, sentence, refs) for name, (*_rest, pins) in SECTIONS.items() for sentence, refs in pins]


@pytest.mark.parametrize("name, sentence, _refs", _all_pins(), ids=[f"{n}:{s[:40]}" for n, s, _r in _all_pins()])
def test_the_text_says(name, sentence, _refs):
    path, start, end, _pins = SECTIONS[name]
    assert " ".join(sentence.split()) in _flat(path, start, end)


def test_every_named_behaviour_test_exists():
    tests = Path(__file__).resolve().parent
    missing = []
    for _name, _sentence, refs in _all_pins():
        if not refs:
            continue
        file_name, _, test_name = refs.partition("::")
        text = (tests / file_name).read_text(encoding="utf-8")
        if test_name and not re.search(rf"^def {re.escape(test_name)}\(", text, re.M):
            missing.append(refs)
    assert missing == []
