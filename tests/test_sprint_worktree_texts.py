"""What the step text, the handbook and ADR 0012 say about `ccpr sprint worktree` and
`commands.setup`: each behaviour sentence is pinned on the text that carries it.
"""

import re
from pathlib import Path

from ccpr.engine import sprintrun
from ccpr.paths import data_root

REPO_ROOT = Path(__file__).resolve().parent.parent
HANDBOOK = REPO_ROOT / "docs" / "handbook"
BUILD_MD = data_root() / "phases" / "p5-sprint" / "build.md"
ADR = REPO_ROOT / "docs" / "adr" / "0012-sprint-item-worktrees.md"


def _flat(path):
    return " ".join(path.read_text(encoding="utf-8").split())


def _section(path, heading):
    """The text from `heading` up to the next heading of the same or a higher level, whitespace folded."""
    text = path.read_text(encoding="utf-8")
    level = len(heading) - len(heading.lstrip("#"))
    start = text.index(heading + "\n")
    rest = text[start + len(heading) :]
    end = re.search(rf"^#{{1,{level}}} ", rest, re.MULTILINE)
    return " ".join((rest[: end.start()] if end else rest).split())


def _build_step(number):
    text = BUILD_MD.read_text(encoding="utf-8").split("\n---\n", 1)[1]
    starts = [(int(m.group(1)), m.start()) for m in re.finditer(r"^(\d+)\. ", text, re.MULTILINE)]
    # the "For each item" steps are the second run of numbers (the first run is "Before each item")
    for_each = text.index("## For each item")
    steps = [(n, s) for n, s in starts if s > for_each]
    ends = [s for _n, s in steps[1:]] + [len(text)]
    return {n: " ".join(text[s:e].split()) for (n, s), e in zip(steps, ends)}[number]


# -- build.md step 3 --------------------------------------------------------


def test_build_step_3_prepares_the_worktree_with_one_ccpr_command():
    step = _build_step(3)

    assert (
        "Prepare the worktree for `<worktree>` = `../<project-folder>.worktrees/<id>` "
        "with `ccpr sprint worktree <id> --json`." in step
    )


def test_build_step_3_says_what_the_command_does():
    assert (
        "It creates the worktree on branch `item/<id>` starting from the sprint branch, or brings an existing one "
        "up to date (a rebase onto the sprint branch), and runs `commands.setup` of `ccpr.config.yml` in it."
    ) in _build_step(3)


def test_build_step_3_names_run_for_several_open_runs():
    assert (
        "With several open runs and no bound session, `ccpr sprint worktree` needs `--run <run id>` and exits `2` "
        "without it."
    ) in _build_step(3)


def test_build_step_3_exit_0_means_ready_and_rebased_hashes_are_recorded():
    step = _build_step(3)

    assert "Exit `0`: the worktree is ready at the `worktree` field." in step
    assert (
        "When `rebased` is true, record the new hashes from `commits`: "
        "a rebase rewrites the hashes of the commits an earlier sprint recorded." in step
    )


def test_build_step_3_exit_1_asks_with_the_message_and_stops_with_the_item():
    assert "Exit `1`: ask (step 8) with the message the command printed and stop with this item." in _build_step(3)


def test_build_step_3_a_refusal_naming_the_main_checkout_stops_the_whole_step():
    assert (
        "A refusal that names the main checkout (a detached HEAD, an `item/*` branch checked out there) "
        "or the sprint branch stops the whole step, not only this item." in _build_step(3)
    )


def test_build_md_no_longer_has_the_orchestrator_run_git_for_the_worktree_setup():
    text = " ".join(BUILD_MD.read_text(encoding="utf-8").split())

    for removed in ("git worktree add", "git rebase", "git status --porcelain", "git rebase --abort"):
        assert removed not in text, removed
    assert "cd <worktree> && <commands.tests>" in text  # step 6 stays as it is


# -- build.md step 4: the git form in the worktree ---------------------------


def test_build_step_4_prescribes_git_c_worktree_for_the_five_git_commands():
    assert (
        "every git command in the worktree as `git -C <worktree> status`, `git -C <worktree> add <paths>`, "
        "`git -C <worktree> commit`, `git -C <worktree> diff` or `git -C <worktree> log`" in _build_step(4)
    )


def test_build_step_4_forbids_cd_before_git_and_says_why():
    assert (
        "never as `cd <worktree> && git status` (Claude Code blocks a `cd` before a git command "
        "in a headless session, whatever the rules)" in _build_step(4)
    )


def test_build_step_4_stages_by_explicit_path_and_checks_status_in_the_git_c_form():
    step = _build_step(4)

    assert (
        "stage by explicit path (`git -C <worktree> add <paths>`, never `git add -A` or `git add .`), "
        "`git -C <worktree> status` before every commit" in step
    )
    assert "`git add <paths>`" not in step


def test_build_step_4_no_longer_has_the_deny_list_workarounds():
    step = _build_step(4)

    for removed in ("deny list", "denied", "./<path>", "commit-msg", "-F ", "multi-line"):
        assert removed not in step, removed
    assert (
        "build only this item's acceptance criteria and add no scope. It reports back, with any question, in its result."
        in step
    )


def test_build_md_names_no_deny_list():
    assert "deny list" not in " ".join(BUILD_MD.read_text(encoding="utf-8").split())


def _before_step(number):
    text = " ".join(BUILD_MD.read_text(encoding="utf-8").split())
    block = text[text.index("## Before each item") : text.index("## For each item")]
    parts = re.split(r" (?=\d\. )", block)
    return next(part for part in parts if part.startswith(f"{number}. "))


def test_build_md_says_the_prompt_names_the_three_paths_and_every_git_command_names_its_directory():
    text = _flat(BUILD_MD)

    assert (
        "**Every git command names its directory.** The sprint runner's prompt names the absolute paths "
        "`<project root>` (the main checkout), `<sprint worktree>` and `<worktree>` (the item's worktree), and the "
        "runner allows git only in the form `git -C <project root> ...`, `git -C <sprint worktree> ...` and "
        "`git -C <worktree> ...`." in text
    )


def test_build_md_says_each_tree_has_its_own_git_form_and_none_is_bare():
    assert (
        "So every git command in the main checkout runs as `git -C <project root> ...`, every one in the sprint "
        "worktree as `git -C <sprint worktree> ...`, every one in the item's worktree as `git -C <worktree> ...`, "
        "and none as a bare `git ...`: a bare command follows the session's working directory, which step 6's "
        "`cd` moves into the worktree." in _flat(BUILD_MD)
    )


def test_build_md_says_what_the_project_root_is_without_the_runner():
    assert "Without the runner, `<project root>` is the path of the main checkout." in _flat(BUILD_MD)


def test_build_before_step_1_checks_the_main_checkout_and_the_sprint_worktree_with_their_own_git_forms():
    step = _before_step(1)

    assert (
        "The main checkout must be on its base branch, clean, with no git operation in progress: "
        "`git -C <project root> branch --show-current` names the base branch (`sprint_base`), and "
        "`git -C <project root> status` shows no changes" in step
    )
    assert (
        "The sprint worktree must be clean on the sprint branch, with no git operation in progress either: "
        "`git -C <sprint worktree> branch --show-current` names `sprint/<name>` (note it as the sprint branch) and "
        "`git -C <sprint worktree> status` shows no changes (apart from `.claude/agent-memory/`, which the agents "
        "write during every session) and no merge, rebase, cherry-pick or revert in progress." in step
    )
    assert "If any of that is not so, stop the whole step and report it to the human. Never repair it yourself." in step


def test_build_before_step_2_checks_a_leftover_branch_in_the_sprint_worktree():
    step = _before_step(2)

    assert (
        "(`git -C <sprint worktree> branch --merged` also lists a fresh branch with no commits of its own; "
        'a branch counts as merged only if `git -C <sprint worktree> log --merges --grep "(<id>)" --oneline` '
        "finds its merge commit)." in step
    )
    assert "branch item/<id> is <merged into the sprint branch | not merged>; needs a human" in step


def test_build_step_5_hands_the_reviewer_the_diff_and_log_against_the_sprint_branch():
    assert (
        "Brief `code-reviewer` with the output of `git -C <sprint worktree> diff refs/heads/<sprint-branch>...refs/heads/item/<id>` "
        "and the commit list `git -C <sprint worktree> log refs/heads/<sprint-branch>..refs/heads/item/<id>` (it has no shell)."
        in _build_step(5)
    )


def test_build_step_7_runs_the_protected_path_check_against_the_sprint_branch():
    step = _build_step(7)

    assert (
        "first the protected-path check: "
        "`git -C <sprint worktree> diff --name-only refs/heads/<sprint-branch>...refs/heads/item/<id>` must list nothing under"
        in step
    )
    assert (
        'Phrase the question as "the branch touches protected paths; see '
        '`git -C <sprint worktree> diff --name-only refs/heads/<sprint-branch>...refs/heads/item/<id>`".' in step
    )


def test_build_step_7_merges_in_the_sprint_worktree_and_aborts_a_conflict_there():
    step = _build_step(7)

    assert (
        "Then, in the sprint worktree run "
        '`git -C <sprint worktree> merge --no-ff -m "<conventional type>: <item title> (<id>)" refs/heads/item/<id>`'
        in step
    )
    assert "On a conflict run `git -C <sprint worktree> merge --abort`, ask" in step


def test_build_step_7_removes_the_item_worktree_from_the_project_root_and_deletes_the_branch_in_the_sprint_worktree():
    assert (
        "Then `git -C <project root> worktree remove --force <worktree>` (build output may be left in it) "
        "and `git -C <sprint worktree> branch -d item/<id>`." in _build_step(7)
    )


def test_build_step_9_commits_the_sprint_document_on_the_base_branch_with_git_c_project_root():
    step = _build_step(9)

    assert "Then commit `.ccpr-docs/project/sprint.md` on the base branch by explicit path" in step
    assert (
        "(`git -C <project root> add .ccpr-docs/project/sprint.md`, then "
        '`git -C <project root> commit -m "docs: sprint record for <id>" -- .ccpr-docs/project/sprint.md`)' in step
    )


def test_build_step_5_briefs_every_fix_with_step_4s_git_form_and_commit_rule():
    assert (
        "Brief every fix (a review round, red tests, a rejection) with step 4's git form "
        "(`git -C <worktree> status`, never `cd <worktree> && git status`) and its commit rule." in _build_step(5)
    )


def test_build_steps_6_and_7_send_red_tests_and_a_rejection_to_the_fix_of_step_5():
    assert "Red: have `senior-developer` fix it (part of the current review round, step 5)." in _build_step(6)
    assert "have `senior-developer` fix, review again (step 5)" in _build_step(7)


# -- commands.md: the runner's allow-list --------------------------------------


def _runner_paragraph():
    text = _flat(HANDBOOK / "commands.md")
    start = text.index("Each session is a headless `claude -p` run")
    return text[start : text.index("A session may also read, and only read", start)]


def test_commands_handbook_names_exact_path_rules_with_no_star_before_a_subcommand():
    paragraph = _runner_paragraph()

    assert (
        "an allow-list built per session, in which every git rule names an exact directory, "
        "`git -C <path> <subcommand>`, and none has a `*` before the subcommand (Claude Code's `*` spans "
        "several words, so `git -C * status` would also match `git -C <dir> -c <option> status`)." in paragraph
    )
    assert "Each rule is allowed bare and with arguments." in paragraph


def test_commands_handbook_lists_the_rules_of_an_item_session():
    assert (
        "An item session gets `ccpr`, `git -C <worktree>` with `status`, `add`, `commit`, `diff` or `log`, "
        "`git -C <sprint worktree>` with `status`, `diff`, `log`, `merge`, `branch --merged`, "
        "`branch --show-current` or `branch -d`, `git -C <project root>` with `status`, `add`, `commit`, "
        "`branch --show-current` or `worktree remove`, `cd` and the project's test command. "
        "For a run without a sprint worktree the sprint worktree is the project root." in _runner_paragraph()
    )


def test_commands_handbook_lists_the_rules_of_the_closing_session():
    assert (
        "The closing session gets `ccpr` and read-only git on the project root: `git -C <project root>` with "
        "`status`, `log` or `diff`, no worktree rule and no writing git." in _runner_paragraph()
    )


def test_commands_handbook_says_why_there_is_no_bare_git_rule():
    assert (
        "There is no bare `git ...` rule, because a bare command follows the session's working directory, "
        "which `cd <worktree> && <tests>` moves." in _runner_paragraph()
    )


def test_commands_handbook_says_a_symlinked_path_gets_a_rule_for_its_realpath_too():
    assert (
        "A path that is reached through a symlink (`/tmp` is `/private/tmp` on macOS) gets a rule for the path "
        "as the runner has it and for its realpath." in _runner_paragraph()
    )


def test_commands_handbook_says_a_path_the_shell_quotes_gets_its_rules_in_quoted_form_too():
    paragraph = _runner_paragraph()

    assert (
        "A path that the shell would quote (one with a space, for example) also gets its rules with the path in "
        "double quotes and in single quotes" in paragraph
    )
    assert "a path holding a double quote, `$`, a backtick or a backslash gets no double-quoted form" in paragraph
    assert "a path holding a single quote gets no single-quoted form" in paragraph


def test_commands_handbook_says_the_other_special_characters_are_not_escaped():
    assert (
        "Apart from those quoted forms, paths are put into the rules unescaped, so a path with glob characters, "
        "a comma or a parenthesis may leave a rule not matching and the session parked." in _runner_paragraph()
    )


def test_allowed_tools_docstring_says_a_path_the_shell_quotes_gets_its_rules_in_quoted_form_too():
    doc = " ".join(sprintrun.allowed_tools.__doc__.split())

    assert (
        "A path the shell would quote (one with a space, for example) also gets its rules with the path in "
        'double and in single quotes; a path holding `"`, `$`, a backtick or a backslash gets no double-quoted '
        "form, one holding `'` no single-quoted form." in doc
    )
    assert (
        "Apart from those quoted forms the paths are put into the rules verbatim: a path with glob characters "
        "(`*`, `?`, `[`), a comma or a parenthesis is not escaped" in doc
    )


def test_commands_handbook_says_the_prompt_names_the_exact_paths():
    assert (
        "The prompt names the exact project root (and, in an item session, the exact worktree) and says every "
        "git command runs as `git -C <that path> ...`." in _runner_paragraph()
    )


def test_commands_handbook_no_longer_describes_a_deny_list():
    text = _flat(HANDBOOK / "commands.md")

    assert "--disallowedTools" not in text
    assert "deny list" not in text
    assert "commit-msg" not in text


# -- storage.md section D ---------------------------------------------------


def test_storage_says_the_command_creates_the_worktree_and_runs_the_setup():
    section = _section(HANDBOOK / "storage.md", "## D. Item worktrees")

    assert (
        "`ccpr sprint worktree <id>` creates it, on a new branch `item/<id>` from the sprint branch "
        "`sprint/<sprint name>` of the run (dependent items see their predecessors' code), "
        "and runs `commands.setup` in it." in section
    )
    assert "git worktree add" not in section


def test_storage_says_why_a_worktree_needs_a_setup_command():
    assert (
        "git does not copy ignored files such as a `.venv` into a worktree, so `commands.setup` is what gives "
        "it its environment; see [`sprint worktree`](commands.md#ccpr-sprint-worktree)."
        in _section(HANDBOOK / "storage.md", "## D. Item worktrees")
    )


# -- software-project.md ----------------------------------------------------


def test_software_project_recipe_names_the_command_for_taking_an_item():
    text = _flat(HANDBOOK / "recipes" / "software-project.md")

    assert (
        "`ccpr sprint worktree` creates the worktree fresh, or reuses the branch of a parked item and "
        "rebases it onto the sprint branch, and runs `commands.setup` in it. "
        "A dirty or inconsistent worktree, a rebase conflict or a failing setup becomes a question." in text
    )


def test_software_project_recipe_says_where_the_setup_command_is_run():
    assert (
        "The optional `commands.setup` runs in every item worktree after it is created or updated and gives "
        "it its environment." in _flat(HANDBOOK / "recipes" / "software-project.md")
    )


# -- commands.md ------------------------------------------------------------

COMMANDS = HANDBOOK / "commands.md"
SECTION = "### `ccpr sprint worktree`"


def test_commands_has_the_synopsis():
    assert "ccpr sprint worktree <id> [--project <dir>] [--run <run-id>] [--json]" in COMMANDS.read_text(
        encoding="utf-8"
    )


def test_commands_says_what_the_command_does():
    assert (
        "Prepares the worktree of item `<id>` for the sprint build and runs the project's `commands.setup` in it."
        in _section(COMMANDS, SECTION)
    )


def test_commands_says_what_the_integration_branch_and_the_worktree_are():
    section = _section(COMMANDS, SECTION)

    assert (
        "The integration branch is the sprint branch `sprint/<name>` of the selected run (`--run`, else "
        "auto-selected like every command that acts on a run) while its sprint lives in its worktree; "
        "for a run without a sprint worktree (its sprint branch is checked out in the main checkout, or it has no "
        "sprint) and for a project without an open run it is the branch checked out in the main checkout. "
        "The worktree is `<project>.worktrees/<id>` next to the project, on branch `item/<id>`." in section
    )


def test_commands_says_when_the_main_checkout_is_refused():
    assert (
        "Refused with exit `1`, nothing changed, on a detached HEAD or with an `item/*` branch checked out in "
        "the main checkout, and for an id other than letters, digits, `.`, `_` and `-`. Four cases:"
        in _section(COMMANDS, SECTION)
    )


def test_commands_describes_cases_1_and_2():
    section = _section(COMMANDS, SECTION)

    assert "1. Neither branch nor worktree: `git worktree add -b item/<id> <worktree> <integration branch>`." in section
    assert (
        "2. The branch exists, the worktree does not: the branch is checked out in a new worktree and rebased "
        "onto the integration branch as in case 4." in section
    )


def test_commands_says_an_empty_directory_at_the_path_is_used():
    assert "An empty directory at the path counts as nothing being there: the worktree is created in it." in _section(
        COMMANDS, SECTION
    )


def test_commands_describes_case_3():
    assert (
        "3. Something else is at the path (a worktree on another branch or a detached HEAD, a registered worktree "
        "whose directory is gone, a file or a directory with entries at the path that is no worktree, or the branch "
        "checked out in another worktree): "
        "refused with exit `1`, nothing changed; the message names the path and what is there."
        in _section(COMMANDS, SECTION)
    )


def test_commands_describes_case_4_dirty_and_rebase():
    section = _section(COMMANDS, SECTION)

    assert (
        "4. Both exist: if `git status --porcelain` in the worktree lists anything (an untracked file counts), "
        "it is refused with exit `1` and the paths listed; otherwise the branch is rebased onto the integration "
        "branch." in section
    )
    assert (
        "If the rebase fails, it is aborted, the branch stays as it was and the command exits `1` naming the "
        "conflicting files." in section
    )


def test_commands_describes_the_setup_command():
    section = _section(COMMANDS, SECTION)

    assert (
        "`commands.setup` of `ccpr.config.yml` is optional, next to `tests` and `lint`, for example "
        "`sh -c 'uv venv -q --allow-existing .venv && uv pip install -q -e . pytest ruff'`." in section
    )
    assert (
        "After case 1, 2 or 4 succeeded it runs in the worktree, every time, also in an existing worktree, "
        "so a failed or partial setup is repaired by running the command again." in section
    )
    assert (
        "It is parsed with `shlex` and run without a shell, like the gate's commands, with a 30 minute timeout."
        in section
    )
    assert "Without `commands.setup` nothing runs and the output says so." in section


def test_commands_says_the_setup_must_be_safe_to_run_again():
    assert (
        "The setup must be safe to run again, because it runs on every call, an existing `.venv` included."
        in _section(COMMANDS, SECTION)
    )


def test_commands_says_what_a_failing_setup_does():
    assert (
        "A non-zero exit, an unparsable or empty command or a timeout ends with exit `1`, the command, its exit "
        "status and the last 20 lines of its output; the worktree stays." in _section(COMMANDS, SECTION)
    )


def test_commands_says_files_the_setup_creates_must_be_ignored():
    assert (
        "Files the setup creates in the worktree must be ignored by git, otherwise the next run finds the "
        "worktree dirty and refuses it." in _section(COMMANDS, SECTION)
    )


def test_commands_says_why_the_main_checkouts_environment_is_not_reused():
    assert (
        "The main checkout's `.venv` is not reused: an editable install in it imports the main checkout's `src/`."
        in _section(COMMANDS, SECTION)
    )


def test_commands_describes_output_and_exit_codes():
    section = _section(COMMANDS, SECTION)

    assert (
        "`--json` prints `worktree`, `branch`, `integration_branch`, `created`, `rebased`, `commits` (the item "
        "branch's commits not on the integration branch after the command, `hash` and `subject`, oldest first) "
        "and `setup` (`null` without `commands.setup`, else `command` and `status` `ok`)." in section
    )
    assert (
        "Exit `0` only when the worktree is ready and the setup, if any, succeeded; `1` refused or failed; "
        "`2` usage error." in section
    )


def test_commands_says_where_it_writes():
    assert (
        "ccpr itself writes only into `<project>.worktrees/` and the git directory; "
        "what `commands.setup` writes is up to that command."
    ) in _section(COMMANDS, SECTION)


def test_commands_lists_the_command_for_the_orchestrator_and_says_it_has_no_run_flag():
    text = _flat(COMMANDS)

    assert (
        "| `gate`, `step done`, `outcome`, `runs start\\|bind\\|select\\|land`, `sprint start`, `sprint worktree`,"
        in text
    )
    assert "`sprint worktree` takes no `--run`." not in text
    assert "and `sprint start|worktree|next-item|run`. Everywhere else it is accepted and ignored" in text


# -- ADR 0012 addendum ------------------------------------------------------

ADDENDUM = "## Addendum 11.11.2026: the environment of a worktree"


def test_adr_says_a_worktree_has_no_environment():
    assert (
        "`git worktree add` does not copy ignored paths such as `.venv`, so a new worktree has no project "
        "environment and the tests command cannot run there." in _section(ADR, ADDENDUM)
    )


def test_adr_records_the_decision():
    section = _section(ADR, ADDENDUM)

    assert (
        "A project names how a new worktree gets its environment in `commands.setup` of `ccpr.config.yml`: "
        "optional, next to `tests` and `lint`; without it nothing runs; changed only through `ccpr config write`."
        in section
    )
    assert (
        "The engine runs it: `ccpr sprint worktree <id>` creates the worktree and runs `commands.setup` in it, "
        "without a shell like the gate's commands, and the build step calls only that command." in section
    )


def test_adr_says_why_the_main_checkouts_venv_cannot_be_reused():
    assert (
        "The main checkout's `.venv` cannot be reused: with an editable install it imports the main checkout's "
        "`src/`, so reusing, copying or linking it tests the wrong code." in _section(ADR, ADDENDUM)
    )


def test_adr_records_the_measurement():
    assert (
        "Measured: a fresh `uv venv` plus `uv pip install -e . pytest pytest-xdist ruff` in a clone took 0.75 s "
        "with a warm uv cache (30 MB) and imports the clone's code." in _section(ADR, ADDENDUM)
    )


def test_adr_records_the_rejected_options_and_the_reuse_for_run_worktrees():
    section = _section(ADR, ADDENDUM)

    assert "Rejected: a fixed command per project type; the session running the setup through Bash." in section
    assert "The run worktrees of ADR 0013 will use the same function." in section


def test_adr_says_the_setup_runs_with_the_trust_of_the_tests_command():
    assert (
        "The setup runs with the same trust as the `tests` command: project-configured, read from the main "
        "checkout's `ccpr.config.yml`, with the item worktree as its working directory, so it runs item-branch code."
        in _section(ADR, ADDENDUM)
    )
