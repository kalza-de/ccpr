"""The setup steps, the specialize apply step, the project-setup recipe and its
handbook page describe one `ccpr config write` per setup: credentials first,
the proposal from the answers file, one dry run, one summary with one yes, one
real write, one setup commit that includes the agent memory, and the answers
file deleted by the orchestrator.

Each claim is asserted on its own paragraph. The command behaviour a sentence
names is pinned in tests/test_commands_config_cmd.py (named in the comment above
the test).
"""

import re
from pathlib import Path

from ccpr.paths import data_root

REPO_ROOT = Path(__file__).resolve().parent.parent
ASK = data_root() / "phases" / "setup" / "ask.md"
WRITE = data_root() / "phases" / "setup" / "write.md"
COMMIT = data_root() / "phases" / "setup" / "commit.md"
APPLY = data_root() / "phases" / "specialize" / "apply.md"
RECIPE = data_root() / "recipes" / "project-setup.md"
HANDBOOK = REPO_ROOT / "docs" / "handbook" / "recipes" / "project-setup.md"

_PARAGRAPH_END = re.compile(r"\n\n|\n- \*\*")


def _slice(path, start, end=None):
    """The whitespace-normalised text from `start` to `end`, or to the end of
    its paragraph or list bullet when no `end` is given.
    """
    text = path.read_text(encoding="utf-8")
    assert text.count(start) == 1, f"{path.name}: marker {start!r} must occur exactly once"
    begin = text.index(start)
    if end is not None:
        stop = text.index(end, begin)
    else:
        match = _PARAGRAPH_END.search(text, begin + len(start))
        stop = match.start() if match else len(text)
    return " ".join(text[begin:stop].split())


def _write_item(start, end=None):
    return _slice(WRITE, start, end)


# -- write.md item 1 ---------------------------------------------------------------------


def test_write_item_1_sends_youtrack_to_item_6_first_and_says_the_maps_come_after_the_proposal():
    item = _write_item("1. Write the human's answers", "2. Once the answers")

    assert "for `youtrack` read item 6 first" in item
    assert "the file starts without the maps and gets them after the proposal" in item
    assert "a second write adds them" not in item


# -- write.md items 2 to 5 -----------------------------------------------------------------


def test_write_item_2_runs_the_one_config_write_dry_run_once_the_answers_are_complete():
    item = _write_item("2. Once the answers are complete", "3. Show the diff")

    assert "Once the answers are complete (for `youtrack` after item 6)" in item
    assert "run `ccpr config write --project <root> --answers <file> --dry-run` once" in item
    assert "shows a unified diff against any existing `ccpr.config.yml` (a reconfigure)" in item
    assert "or the full new content (a first write) without touching disk" in item


def test_write_item_3_puts_the_maps_with_the_default_guesses_marked_to_check_in_the_summary():
    item = _write_item("3. Show the diff", "4. Once")

    assert "For `youtrack` the summary also carries the type, state and priority maps" in item
    assert 'with the default guesses marked "to check"' in item


# behaviour: tests/test_commands_config_cmd.py::test_the_setup_order_files_credentials_then_proposes_then_writes_the_config_once_without_them
def test_write_item_4_runs_exactly_one_real_config_write_and_the_other_commands_run_none():
    item = _write_item("4. Once", "5. A validation")

    assert "A setup runs exactly one `ccpr config write` without `--dry-run`: this one" in item
    assert "the credentials step and the proposal run no `ccpr config write` at all" in item


def test_write_item_5_keeps_the_answers_file_for_the_retry():
    item = _write_item("5. A validation", "6. **`youtrack`")

    assert "The answers file is kept for the retry" in item


# -- write.md item 6 -----------------------------------------------------------------------


def test_write_item_6_says_credentials_write_no_config_and_the_maps_come_from_the_tracker():
    item = _write_item("6. **`youtrack` files the credentials", "If `ccpr config show` already")

    assert (
        "The type/state/priority maps come from the tracker, which only `ccpr config` may talk to with the token"
        in item
    )
    assert "`ccpr config credentials` files the token source and writes no `ccpr.config.yml`" in item


def test_write_item_6_keeps_the_skip_rule_for_a_config_that_already_has_all_three_maps():
    item = _write_item("If `ccpr config show` already", "a. Write the answers without the maps")

    assert "If `ccpr config show` already lists all three maps and the tracker and project are unchanged" in item
    assert "restate those maps in the answers and skip a to c" in item
    assert "a write without them would drop them, since `work_items` is replaced as a whole" in item


def test_write_item_6_skip_path_files_the_credentials_in_the_one_write_and_takes_the_lines_from_its_dry_run():
    item = _write_item("If `ccpr config show` already", "a. Write the answers without the maps")

    assert "On that path no credentials step runs" in item
    assert "if the answers still carry `youtrack_credentials`, the one real `ccpr config write` files them" in item
    assert (
        "the binding line, any `rebinding:` line and the unencrypted-token warning come from the "
        "`ccpr config write --dry-run` of item 2" in item
    )
    assert "go into the closing summary, whose one yes covers them" in item
    assert "no yes is asked before the filing" in item


# behaviour: tests/test_commands_config_cmd.py::test_credentials_dry_run_writes_neither_file
def test_write_item_6a_runs_the_credentials_dry_run_first_and_names_what_it_prints():
    step = _write_item("a. Write the answers without the maps", "b. Run `ccpr config propose-mappings")

    assert "Run `ccpr config credentials --project <root> --answers <file> --dry-run`" in step
    assert "It prints the binding line" in step
    assert "a `rebinding:` line when the name is filed under another URL" in step
    assert "and the unencrypted-token warning for a plain `http` URL" in step
    assert "and files nothing" in step


# behaviour: test_credentials_states_a_rebinding_to_a_different_host and
# test_credentials_prints_the_unencrypted_token_warning_after_the_binding
def test_write_item_6a_asks_a_yes_before_filing_only_for_a_rebinding_line_or_the_unencrypted_token_warning():
    step = _write_item("a. Write the answers without the maps", "b. Run `ccpr config propose-mappings")

    assert (
        "Only when the dry run shows a `rebinding:` line or the unencrypted-token warning, "
        "show those lines to the human and ask for a yes before filing" in step
    )
    assert "On a no nothing is filed and the setup stops" in step


# behaviour: tests/test_commands_config_cmd.py::test_credentials_files_the_entry_and_writes_no_config
def test_write_item_6a_files_at_once_when_nothing_needs_a_question_and_reports_the_binding_line_in_the_summary():
    step = _write_item("a. Write the answers without the maps", "b. Run `ccpr config propose-mappings")

    assert (
        "Otherwise, and after the yes, run `ccpr config credentials --project <root> --answers <file>` at once" in step
    )
    assert "Its binding line goes into the closing summary" in step


# behaviour: tests/test_commands_config_cmd.py::test_credentials_refuses_invalid_answers_and_writes_nothing
def test_write_item_6a_says_a_failed_credentials_command_files_nothing_and_keeps_the_answers_file():
    step = _write_item("a. Write the answers without the maps", "b. Run `ccpr config propose-mappings")

    assert "If it exits non-zero, nothing is filed: fix the answers file and run it again" in step


# behaviour: tests/test_commands_config_cmd.py::test_propose_mappings_with_answers_needs_no_config_and_uses_the_filed_credentials
def test_write_item_6b_proposes_from_the_answers_file_without_a_config():
    step = _write_item("b. Run `ccpr config propose-mappings", "c. Add the confirmed maps")

    assert "Run `ccpr config propose-mappings --project <root> --answers <file>`" in step
    assert "It reads `work_items.youtrack` from the answers file, so no `ccpr.config.yml` is needed" in step
    assert "prints which token source it uses for which host on stderr" in step


def test_write_item_6c_adds_the_maps_drops_the_credentials_and_continues_with_item_2():
    step = _write_item("c. Add the confirmed maps", "7. **Permission mode.**")

    assert "Add the confirmed maps to the same answers file (restate the whole `work_items` block" in step
    assert "it is replaced as a whole" in step
    assert "drop `youtrack_credentials` (the filed entry stays untouched when the answers omit it)" in step
    assert "then continue with item 2" in step


# -- write.md item 8 ---------------------------------------------------------------------


def test_write_item_8_has_the_orchestrator_delete_the_answers_file_and_the_engine_delete_nothing():
    item = _write_item("8. **Delete the answers file.**")

    assert "The orchestrator deletes the answers file; the engine deletes nothing" in item


def test_write_item_8_deletes_after_the_one_successful_real_write():
    item = _write_item("8. **Delete the answers file.**")

    assert "It deletes it after the one real `ccpr config write` succeeded" in item


def test_write_item_8_deletes_also_after_a_no_to_the_summary_and_after_a_stop_without_a_write():
    item = _write_item("8. **Delete the answers file.**")

    assert "It also deletes it when the human answers no to the closing summary" in item
    assert "It also deletes it when the setup stops without a write, including a no to the question in item 6 a" in item


def test_write_item_8_says_a_no_to_the_summary_leaves_the_filed_credentials_filed_and_the_human_is_told():
    item = _write_item("8. **Delete the answers file.**")

    assert (
        "A no to the closing summary does not undo the credentials that `ccpr config credentials` already filed" in item
    )
    assert "they stay filed, and the orchestrator tells the human so" in item


def test_write_item_8_keeps_the_file_after_a_validation_error_for_the_retry():
    item = _write_item("8. **Delete the answers file.**")

    assert "After a validation error (item 5) it keeps the file for the retry" in item


# -- ask.md -----------------------------------------------------------------------------------


def test_ask_part_2_says_the_write_step_files_the_credentials_and_part_3_reads_them():
    paragraph = _slice(ASK, "Once this block is answered")

    assert "the `write` step files the credentials with `ccpr config credentials --answers <file>`" in paragraph
    assert "the proposal of part 3 reads them from there" in paragraph


# behaviour: tests/test_commands_config_cmd.py::test_propose_mappings_with_answers_needs_no_config_and_uses_the_filed_credentials
def test_ask_part_3_says_the_maps_are_gathered_before_the_one_write_after_the_credentials_are_filed():
    paragraph = _slice(ASK, "`youtrack` needs a `type_map`")

    assert "The maps are gathered before the one write, after the credentials are filed" in paragraph
    assert "so the token never passes through this conversation" in paragraph
    assert (
        "the `write` step runs `ccpr config propose-mappings --answers <file>` "
        "(it resolves the token itself from the user-local credentials file)" in paragraph
    )
    assert "and writes once with the confirmed maps" in paragraph
    assert "after the first write" not in paragraph
    assert "writes again" not in paragraph


def test_ask_part_4_summary_lists_the_maps_with_the_default_guesses_marked_to_check():
    paragraph = _slice(ASK, "**Part 4: one closing summary.**")

    assert 'for `youtrack` the type, state and priority maps with the default guesses marked "to check"' in paragraph


def test_ask_part_4_summary_names_the_setup_commit_paths_and_the_engine_commits():
    paragraph = _slice(ASK, "**Part 4: one closing summary.**")

    assert (
        "the setup paths the `commit` step will commit (`ccpr.config.yml`, `.claude/settings.json`, "
        "`.gitignore`, `.ccpr-custom`, `.claude/agent-memory` if anything is there by then" in paragraph
    )
    assert (
        "the engine commits `.ccpr-docs/project/stack.md` and `.claude/rules/constitution.md` itself "
        "when their steps finish" in paragraph
    )


# -- commit.md --------------------------------------------------------------------------------


def test_commit_includes_the_agent_memory_because_apply_does_not_commit_it_in_a_setup_run():
    bullet = _slice(COMMIT, "   - `.claude/agent-memory`", "   - `.ccpr-docs/project/stack.md`")

    assert "In a setup run `specialize/apply` writes the stack rules there and does not commit them" in bullet
    assert "so this commit includes it whenever something under it is uncommitted" in bullet
    assert "`specialize/apply` commits the stack rules it wrote itself" not in bullet


def test_commit_names_stack_and_constitution_as_committed_by_the_engine_in_their_own_commits():
    bullet = _slice(COMMIT, "   - `.ccpr-docs/project/stack.md`", "   - `.ccpr-state`")

    assert "`.ccpr-docs/project/stack.md` and `.claude/rules/constitution.md`" in bullet
    assert (
        "the engine commits each one when its step finishes "
        "(`ccpr step done specialize/facts`, `ccpr step done constitution`), in its own commit" in bullet
    )
    assert "They are not part of the setup commit; do not commit them" in bullet


def test_commit_makes_one_setup_commit_named_chore_set_up_ccpr_over_the_listed_paths():
    step = _slice(COMMIT, "3. Once confirmed", "4. Do not commit")

    assert '`git commit -m "chore: set up ccpr" -- <paths>`' in step
    assert "`.gitignore`, `.ccpr-custom`, `.claude/agent-memory`" in step


# -- specialize/apply.md ----------------------------------------------------------------------


def test_apply_commits_the_memory_files_in_a_p3_architecture_run():
    step = _slice(APPLY, "6. In a run of the `p3-architecture` phase", "7. ")

    assert "commit the memory files that were written, by explicit path" in step
    assert '`git commit -m "docs: give the agents stack rules" -- .claude/agent-memory/<agent>/MEMORY.md`' in step
    assert "(`.ccpr-docs/project/stack.md` is committed by `ccpr step done specialize/facts`, not by you)" in step


def test_apply_does_not_commit_the_memory_files_in_a_setup_run_and_leaves_them_to_the_commit_step():
    step = _slice(APPLY, "6. In a run of the `p3-architecture` phase", "7. ")

    assert "In a run of `project-setup`, do not commit them" in step
    assert "the `commit` step of the `setup` phase commits `.claude/agent-memory` with the setup" in step


def test_apply_shows_the_clean_status_only_in_a_p3_architecture_run():
    step = _slice(APPLY, "7. ", None)

    assert "In a run of the `p3-architecture` phase, show `git status --short` as evidence" in step
    assert "none of these paths may be listed any more" in step
    assert "In a setup run they stay listed until the `commit` step" in step


# -- recipe ---------------------------------------------------------------------------------


def _recipe_item(number):
    text = " ".join(RECIPE.read_text(encoding="utf-8").split())
    start = text.index(f" {number}. **")
    following = re.search(r" \d+\. \*\*", text[start + 4 :])
    stop = start + 4 + following.start() if following else len(text)
    return text[start:stop]


def test_recipe_step_3_files_the_credentials_and_proposes_the_maps_from_the_answers_for_youtrack():
    item = _recipe_item(3)

    assert (
        "for `youtrack` the orchestrator first files the credentials with `ccpr config credentials --answers <file>`"
        in item
    )
    assert "(a `--dry-run` first, a question only for a `rebinding:` line or the unencrypted-token warning)" in item
    assert "and proposes the maps with `ccpr config propose-mappings --answers <file>`" in item


def test_recipe_step_3_deletes_the_answers_file_afterwards():
    item = _recipe_item(3)

    assert "The orchestrator deletes the answers file afterwards" in item


def test_recipe_step_7_says_apply_does_not_commit_in_this_recipe_but_does_in_the_architecture_phase():
    item = _recipe_item(7)

    assert "in this recipe the step does not commit them, the `commit` step does" in item
    assert "`.ccpr-docs/project/stack.md` was committed by `specialize/facts`" in item
    assert "where the step commits the memory files itself" in item
    assert "committed by the step;" not in item


def test_recipe_step_9_commits_the_setup_paths_including_agent_memory_as_one_setup_commit():
    item = _recipe_item(9)

    assert (
        "the setup paths (`ccpr.config.yml`, `.claude/settings.json`, `.gitignore`, `.ccpr-custom` "
        "and `.claude/agent-memory`) are committed by explicit path after the human confirmed them" in item
    )
    assert "as one `chore: set up ccpr`" in item
    assert "`git status --short` is shown as evidence" in item


def test_recipe_step_9_names_stack_and_constitution_as_committed_by_the_engine():
    item = _recipe_item(9)

    assert (
        "`.ccpr-docs/project/stack.md` and `.claude/rules/constitution.md` are committed by the engine "
        "when their steps finish, not here" in item
    )


# -- handbook ----------------------------------------------------------------------------------


def _handbook_row(start):
    return _slice(HANDBOOK, start, "\n| `")


def test_handbook_write_row_files_the_credentials_and_proposes_before_the_one_write():
    row = _slice(HANDBOOK, "| `write` |", end="\n| `check` |")

    assert "Writes your answers to a scratch file outside the repo" in row
    assert (
        "With `youtrack` it first files the credentials with `ccpr config credentials` "
        "and proposes the maps with `ccpr config propose-mappings --answers`" in row
    )
    assert "then runs one `ccpr config write --dry-run`" in row
    assert "writes twice" not in row


def test_handbook_write_row_deletes_the_scratch_file_when_the_write_is_done_or_the_setup_stops():
    row = _slice(HANDBOOK, "| `write` |", end="\n| `check` |")

    assert "It deletes the scratch file when the write is done or the setup stops" in row


def test_handbook_write_row_says_filed_credentials_stay_filed_after_a_no_and_the_orchestrator_tells_you():
    row = _slice(HANDBOOK, "| `write` |", end="\n| `check` |")

    assert "After a no to the closing summary the credentials already filed stay filed" in row
    assert "the orchestrator tells you so" in row


def test_handbook_apply_row_says_the_commit_step_commits_the_memory():
    row = _slice(HANDBOOK, "| `specialize/apply` |", end="\n| `constitution` |")

    assert "writes the confirmed ones into the agents' project memory" in row
    assert "The `commit` step commits them" in row


def test_handbook_commit_row_lists_the_setup_paths_and_the_engine_commits():
    row = _slice(HANDBOOK, "| `commit` |", end="\n\n")

    assert (
        "Commits the setup paths by explicit path as one `chore: set up ccpr`: `ccpr.config.yml`, "
        "`.claude/settings.json`, `.gitignore`, `.ccpr-custom` and `.claude/agent-memory`" in row
    )
    assert (
        "The engine commits `.ccpr-docs/project/stack.md` and `.claude/rules/constitution.md` itself "
        "when their steps finish" in row
    )


def test_handbook_part_4_says_the_summary_lists_the_maps_with_the_default_guesses_marked_to_check():
    item = _slice(HANDBOOK, "4. **One closing summary,**")

    assert "for `youtrack` it also lists the maps, with the default guesses marked to check" in item


def test_handbook_credentials_paragraph_says_credentials_writes_no_config_and_config_write_files_nothing():
    paragraph = _slice(HANDBOOK, "`ccpr config credentials` files that source outside the project")

    assert "it writes no `ccpr.config.yml`" in paragraph
    assert "`ccpr config write` files that source" not in paragraph


def test_handbook_tracker_flow_files_the_credentials_proposes_from_the_answers_and_writes_once():
    text = _slice(
        HANDBOOK, "The flow, because the token may not pass through the conversation:", "The proposal matches names"
    )

    assert "1. The orchestrator files the credentials with `ccpr config credentials` (no config is written)." in text
    assert "2. The orchestrator runs `ccpr config propose-mappings --answers`." in text
    assert "3. You answer only the gaps. The orchestrator writes the config once, with the confirmed maps" in text
    assert "(and without the credentials, which stay filed)" in text
    assert "writes again" not in text


def test_handbook_apply_bullet_says_the_step_commits_in_the_architecture_phase_only():
    text = " ".join(HANDBOOK.read_text(encoding="utf-8").split())
    bullet = text[text.index("- **Apply.**") : text.index("- A declined draft is written nowhere")]

    assert "In this recipe the step does not commit them: the `commit` step does, with the setup" in bullet
    assert (
        "In the architecture phase of `software-project` it commits them itself "
        "(`docs: give the agents stack rules`)" in bullet
    )
    assert "`ccpr step done specialize/facts` commits `.ccpr-docs/project/stack.md`" in bullet


def test_handbook_setup_commit_row_names_the_paths_and_the_engine_commits():
    text = " ".join(HANDBOOK.read_text(encoding="utf-8").split())
    row = text[text.index("| Setup commit |") : text.index("## Re-running it to reconfigure")]

    assert "`chore: set up ccpr`, covering the setup paths the `commit` step lists" in row
    assert "(criterion 4 names the setup paths, criterion 5 the agent memory)" in row
    assert "(criterion 4 names them)" not in row
    assert (
        "The engine commits `.ccpr-docs/project/stack.md` and `.claude/rules/constitution.md` itself, "
        "each in its own commit" in row
    )


def test_handbook_pitfalls_name_config_credentials_as_a_main_session_only_command():
    text = " ".join(HANDBOOK.read_text(encoding="utf-8").split())
    bullet = text[text.index("- **Some commands are main-session only.**") :]

    assert "`config write`, `config credentials` and `config propose-mappings` are for the main session only" in bullet


def test_handbook_host_paragraph_says_the_binding_line_of_the_credentials_dry_run_shows_the_url():
    paragraph = _slice(HANDBOOK, "**The host stays out of the repo.**")

    assert "the binding line of the credentials dry run shows it together with the name" in paragraph


def test_ask_names_no_internal_ticket_id_and_keeps_the_token_source_rule():
    paragraph = _slice(ASK, "itself doesn't go into `ccpr.config.yml` either")

    assert "record it as the answers file's `youtrack_credentials` field" in paragraph
    assert "which `ccpr config write` sends to the user-local credentials file instead" in paragraph
    assert "Since IC-" not in ASK.read_text(encoding="utf-8")
    assert "IC-45" not in RECIPE.read_text(encoding="utf-8")


def test_storage_handbook_agent_memory_row_says_who_commits_it_in_each_recipe():
    storage = REPO_ROOT / "docs" / "handbook" / "storage.md"
    row = _slice(storage, "| `.claude/agent-memory/<agent>/MEMORY.md` |", end="\n| `.ccpr-docs/project/*.md`")

    assert "`specialize/apply` in the architecture phase of `software-project`" in row
    assert "in a `project-setup` run the `commit` step, with the setup commit" in row
    assert "`retro` (one commit per instinct) and `close-stories`" in row
    assert "lists the path if anything is still uncommitted" not in row
