"""The setup `ask` and `write` steps say what the provider and the credentials file do."""

import dataclasses
import re
import socket
import subprocess
from pathlib import Path

from ccpr import credentials
from ccpr.commands import config_cmd
from ccpr.paths import data_root
from ccpr.schema.config import SetupAnswers
from ccpr.schema.credentials import MAX_LOGIN_LENGTH
from ccpr.schema.document import load_yaml_document

ASK = data_root() / "phases" / "setup" / "ask.md"
WRITE = data_root() / "phases" / "setup" / "write.md"

_PARAGRAPH_END = re.compile(r"\n\n|\n- \*\*")


def _slice(path, start, end=None):
    """The whitespace-normalised text from `start` to `end`, or to the end of
    its paragraph or list bullet when no `end` is given.
    """
    text = open(path, encoding="utf-8").read()
    assert text.count(start) == 1, f"{path}: marker {start!r} must occur exactly once"
    begin = text.index(start)
    if end is not None:
        stop = text.index(end, begin)
    else:
        match = _PARAGRAPH_END.search(text, begin + len(start))
        stop = match.start() if match else len(text)
    return " ".join(text[begin:stop].split())


def test_ask_says_what_the_provider_needs_to_construct_and_that_a_missing_value_fails_on_use():
    paragraph = _slice(ASK, "`youtrack` needs a `type_map`", end="`state_map` may")

    assert "needs a `type_map`, `state_map` and `priority_map` (ccpr value -> tracker value) to construct" in paragraph
    assert (
        "`YouTrackWorkItemProvider` refuses a missing map, an empty tracker value or empty list, "
        "and a tracker value under two ccpr values" in paragraph
    )
    assert "The maps need not be complete" in paragraph
    assert "a ccpr value without an entry fails only when it is written" in paragraph
    assert "a tracker value that no ccpr value maps to fails only when an item carrying it is read" in paragraph
    assert "complete" not in paragraph.replace("need not be complete", "")
    assert "before the provider will construct" not in paragraph


def test_ask_maps_paragraph_still_lets_ready_and_resolved_be_missing():
    paragraph = _slice(ASK, "`youtrack` needs a `type_map`")

    assert "`state_map` may leave `ready` out" in paragraph
    assert "`resolved` may be left out only until the sprint runner is used" in paragraph


# -- setup ask / write: the optional login ----------------------------------------------


def test_ask_asks_youtrack_for_an_optional_login_that_stays_in_the_credentials_file():
    paragraph = _slice(ASK, "The block also asks for the human's own tracker login")

    assert "optional" in paragraph
    assert "Work items are assigned to it when a run starts with `--work-item` (`ccpr runs start`)" in paragraph
    assert "and on `ccpr item set --state in-progress`" in paragraph
    assert "without a login nothing is assigned and those commands print a hint" in paragraph
    assert "Record it as `login` under the answers file's `youtrack_credentials`" in paragraph
    assert "goes only to the user-local credentials file, never to `ccpr.config.yml`" in paragraph
    assert f"at most {MAX_LOGIN_LENGTH} characters" in paragraph
    assert "non-empty without leading or trailing whitespace" in paragraph
    assert "it is not checked against the tracker" in paragraph
    assert "keeps the login already filed for that instance" in paragraph


def test_write_example_carries_an_optional_login_under_the_credentials_answer():
    text = open(WRITE, encoding="utf-8").read()
    [example] = re.findall(r"```yaml\n(.*?)```", text, re.S)

    assert "    login: your-login             # optional: your tracker login" in example
    assert example.index("youtrack_credentials:") < example.index("login: your-login")


def test_the_write_example_login_lands_in_the_youtrack_credentials_of_the_parsed_answers(tmp_path):
    text = open(WRITE, encoding="utf-8").read()
    [example] = re.findall(r"```yaml\n(.*?)```", text, re.S)
    answers = tmp_path / "answers.yml"
    answers.write_text(example, encoding="utf-8")

    document = load_yaml_document(answers, SetupAnswers).document

    assert document.youtrack_credentials.login == "your-login"


def _git_project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
    return root


_YOUTRACK_ANSWERS = (
    "work_items:\n  provider: youtrack\n  youtrack:\n    instance: tracker-1\n    project: DEMO\n"
    "companion_level: phase\n"
    "youtrack_credentials:\n  base_url: https://youtrack.invalid\n  token_env: YOUTRACK_TOKEN\n"
    "  login: jdoe\n"
)


def test_a_login_in_the_answers_goes_to_the_credentials_file_only_and_is_not_checked_against_the_tracker(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(tmp_path / "cfg"))

    def no_network(*args, **kwargs):
        raise AssertionError("config write must not contact the tracker")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    project = _git_project(tmp_path)
    answers = tmp_path / "answers.yml"
    answers.write_text(_YOUTRACK_ANSWERS, encoding="utf-8")

    code = config_cmd.run(["write", "--project", str(project), "--answers", str(answers)])

    assert code == 0, capsys.readouterr().err
    assert credentials.resolve_login("tracker-1") == "jdoe"
    assert "jdoe" not in (project / "ccpr.config.yml").read_text(encoding="utf-8")


# -- setup ask / write: fewer questions, one confirmation ---------------------------------

HANDBOOK = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "recipes" / "project-setup.md"


def test_ask_part_1_asks_its_fields_as_one_interactive_selection_not_a_text_list():
    paragraph = _slice(ASK, "**Part 1: one selection round.**")

    assert "Ask every field of this part as one interactive selection" in paragraph
    assert "not as a numbered text list" in paragraph
    assert "free text is only for a value without a fixed set, such as a corrected command" in paragraph


def test_ask_part_1_words_each_option_label_as_the_resulting_state():
    paragraph = _slice(ASK, "**Part 1: one selection round.**")

    assert "Word each option label as the resulting state" in paragraph
    assert "not only as an action" in paragraph


def test_ask_part_1_lists_the_fields_in_order():
    text = _slice(ASK, "**Part 1: one selection round.**", end="**Part 2")
    fields = [
        "- **Project type**",
        "- **Companion level**",
        "- **Work-item provider**",
        "- **Public repo**",
        "- **Regulatory**",
        "- **Git host**",
        "- **Test/lint commands**",
        "- **Milestone mode**",
        "- **Permission mode**",
    ]

    positions = [text.index(field) for field in fields]

    assert positions == sorted(positions)


def test_ask_part_1_offers_each_suggested_command_as_confirm_correct_or_leave_out():
    bullet = _slice(ASK, "- **Test/lint commands**")

    assert "offer each suggested command as a selection with the choices `confirm`, `correct` and `leave out`" in bullet
    assert "free text is only for the correction" in bullet


def test_ask_part_1_asks_the_milestone_mode_only_for_youtrack():
    bullet = _slice(ASK, "- **Milestone mode**")

    assert "only when the provider is `youtrack`" in bullet
    assert "asked in the same selection after the provider" in bullet


def test_ask_public_repo_is_a_yes_or_no_kept_only_in_the_conversation_for_the_constitution_step():
    bullet = _slice(ASK, "- **Public repo**")

    assert "`yes` or `no`" in bullet
    assert "It is not a field of the answers file and never goes into `ccpr.config.yml`" in bullet
    assert "it is kept only in this conversation" in bullet
    assert "It is asked once here, and the `constitution` step uses it." in bullet
    assert "can use it later" not in bullet
    assert "does not act on it" not in bullet


def test_the_answers_file_has_no_public_repo_field():
    names = {field.name for field in dataclasses.fields(SetupAnswers)}

    assert not [name for name in names if "public" in name]


def test_ask_part_2_is_one_free_text_block_for_youtrack_only():
    paragraph = _slice(ASK, "**Part 2: `youtrack` only, one free-text block.**")

    assert "Ask in one message, not field by field" in paragraph
    assert "an instance name of the human's choosing" in paragraph
    assert "the tracker's base URL" in paragraph
    assert "project key" in paragraph
    assert "how the token is supplied" in paragraph
    assert "the human's own tracker login (next paragraph)" in paragraph


def test_ask_part_2_asks_the_login_inside_the_block():
    paragraph = _slice(ASK, "The block also asks for the human's own tracker login")

    assert "optional, so the human may skip it" in paragraph


def test_ask_part_3_runs_after_the_proposal_and_asks_only_its_gaps_in_one_message():
    paragraph = _slice(ASK, "**Part 3: `youtrack` only, the mapping gaps.**")

    assert "The `write` step runs this part after the credentials are filed" in paragraph
    assert "and `ccpr config propose-mappings --answers <file>` has proposed from them" in paragraph
    assert "Ask only about the gaps of the proposal, in one message" in paragraph


def test_ask_part_3_gaps_are_the_unplaced_ccpr_values_and_the_unmatched_tracker_values():
    paragraph = _slice(ASK, "**Part 3: `youtrack` only, the mapping gaps.**")

    assert "a ccpr value that has no entry in the proposal" in paragraph
    assert "`resolved`, which is never proposed" in paragraph
    assert "`ready` when it has no name match" in paragraph
    assert "each tracker value that a `# tracker values not placed in` line lists (the `unmatched` values)" in paragraph


def test_ask_part_3_does_not_ask_about_matches_or_default_guesses():
    paragraph = _slice(ASK, "**Part 3: `youtrack` only, the mapping gaps.**")

    assert "Do not ask about a ccpr value the proposal matched by name or filled with a default guess" in paragraph
    assert "do not ask about the default guesses one by one" in paragraph
    assert "they are the `# default guesses, check them:` line (the `defaults` values)" in paragraph


def test_ask_part_3_shows_the_default_guesses_marked_to_check_in_the_closing_summary():
    paragraph = _slice(ASK, "**Part 3: `youtrack` only, the mapping gaps.**")

    assert 'the closing summary (part 4) shows them marked "to check" with the maps' in paragraph
    assert "second `--dry-run`" not in paragraph


def test_ask_part_4_is_one_closing_summary_confirmed_once_after_the_one_dry_run():
    paragraph = _slice(ASK, "**Part 4: one closing summary.**")

    assert "After the credentials are filed, the proposal is settled" in paragraph
    assert "and the one `ccpr config write --dry-run` of the `write` step has run" in paragraph
    assert "first" not in paragraph
    assert 'show one summary, "I will write and commit this", and ask for one explicit yes to it' in paragraph


def test_ask_part_4_summary_lists_answers_binding_line_diff_and_commit_paths():
    paragraph = _slice(ASK, "**Part 4: one closing summary.**")

    assert "the answers of parts 1 and 2 (never a token value)" in paragraph
    assert (
        "the binding line of the credentials step (`binding <source> to <url> ...`) when credentials are given"
        in paragraph
    )
    assert "the diff of `ccpr.config.yml` (on a reconfigure the diff against the current file)" in paragraph
    assert "the setup paths the `commit` step will commit" in paragraph


def test_ask_part_4_summary_shows_every_rebinding_line_of_the_dry_run():
    paragraph = _slice(ASK, "**Part 4: one closing summary.**")

    assert (
        "every `rebinding: <old> -> <new>` line of the credentials step (the instance name was already filed under another URL)"
        in paragraph
    )


def test_ask_part_4_summary_shows_the_unencrypted_token_warning_line_of_the_dry_run():
    paragraph = _slice(ASK, "**Part 4: one closing summary.**")

    assert "the unencrypted-token warning line of the credentials step (a plain `http` URL)" in paragraph


def test_ask_part_4_says_a_rebinding_or_unencrypted_token_line_was_answered_before_the_credentials_were_filed():
    paragraph = _slice(ASK, "**Part 4: one closing summary.**")

    assert (
        "Where the credentials step ran, a rebinding or unencrypted-token line was already answered with a yes "
        "before the credentials were filed" in paragraph
    )
    assert "so the one yes covers them" not in paragraph


def test_ask_part_4_says_the_skip_path_lines_come_from_the_dry_run_and_are_shown_in_the_closing_summary():
    paragraph = _slice(ASK, "**Part 4: one closing summary.**")

    assert "On the reconfigure path that skips the credentials step" in paragraph
    assert (
        "the binding, `rebinding:` and unencrypted-token lines come from the `ccpr config write --dry-run`" in paragraph
    )
    assert "and are shown in this summary" in paragraph
    assert "no yes is asked before the filing" in paragraph


def test_write_step_3_shows_the_binding_line_of_the_credentials_step_in_the_summary():
    item = _write_step("3. Show the diff", end="4. Once")

    assert "The binding line of the credentials step belongs in it too" in item
    assert "with its `rebinding:` or unencrypted-token warning line when it printed one" in item


def test_handbook_says_the_orchestrator_asks_before_filing_only_for_a_rebinding_or_unencrypted_token_line():
    paragraph = _slice(HANDBOOK, "`ccpr config credentials` files that source outside the project")

    assert (
        "The orchestrator files the credentials at once, and asks you for a yes first only when the dry run shows"
        in paragraph
    )
    assert "a `rebinding: <old> -> <new>` line (the instance name was already filed under another URL)" in paragraph
    assert "or the unencrypted-token warning (a plain `http` URL)" in paragraph
    assert "so your one yes covers them" not in paragraph


def test_ask_part_4_yes_covers_the_writes_and_leaves_no_write_to_be_confirmed_again():
    paragraph = _slice(ASK, "**Part 4: one closing summary.**")

    assert "That yes covers the one `ccpr config write` of the `write` step" in paragraph
    assert "no write and no diff is confirmed again on its own" in paragraph
    assert "they come from the proposal after the first write" not in paragraph


def _write_step(start, end=None):
    return _slice(WRITE, start, end)


def test_write_shows_the_diff_inside_the_closing_summary_and_gets_the_one_yes_there():
    item = _write_step("3. Show the diff", end="4. Once")

    assert "Show the diff to the human inside the closing summary of the `ask` step (part 4)" in item
    assert "get the one explicit yes there, not for the diff on its own" in item


def test_write_shows_a_reconfigure_diff_against_the_current_file_in_the_summary():
    item = _write_step("3. Show the diff", end="4. Once")

    assert "On a reconfigure the diff is the one against the current `ccpr.config.yml`" in item
    assert "so the summary shows what changes" in item


def test_write_applies_the_write_once_the_closing_summary_is_confirmed():
    item = _write_step("4. Once", end="5. A validation")

    assert "Once the closing summary is confirmed, run the same command again without `--dry-run`" in item


def test_write_youtrack_runs_one_dry_run_of_the_config_write_after_the_credentials_and_the_maps():
    item = _write_step("6. **`youtrack` files the credentials", end="If `ccpr config show` already")

    assert "so the maps and the credentials are settled before the dry-run of item 2" in item
    assert "and `ccpr config write` runs only once" in item
    assert "two writes" not in item


def test_write_youtrack_has_one_closing_summary_and_one_yes_and_a_to_c_are_not_summaries():
    item = _write_step("6. **`youtrack` files the credentials", end="If `ccpr config show` already")

    assert "There is one closing summary and one yes" in item
    assert "none of a to c is a summary or a second yes" in item
    assert "besides the gaps of b, the only question before the closing summary is the one in a" in item


def test_write_youtrack_asks_only_the_gaps_of_the_proposal_after_the_first_write():
    step = _write_step("b. Run `ccpr config propose-mappings", end="c. Add the confirmed maps")

    assert "Ask the human only about its gaps (part 3 of the `ask` step)" in step
    assert "`milestone_mode` was asked in part 1, restate it in the answers" in step


def test_write_youtrack_names_the_default_guesses_as_to_check_in_the_closing_summary_without_asking():
    step = _write_step("b. Run `ccpr config propose-mappings", end="c. Add the confirmed maps")

    assert "The default guesses are not asked" in step
    assert 'marked "to check" in the closing summary' in step
    assert "second write" not in step


def test_write_has_no_confirmation_of_its_own_for_every_write():
    text = _slice(WRITE, "2. Once the answers are complete", end="7. **Permission mode.**")

    assert "explicit confirmation" not in text
    assert "never run one without that" not in text
    assert "in full" not in text
    assert "deserves a deliberate" not in text


def test_handbook_says_ask_has_four_parts_and_asks_nothing_outside_them():
    text = _slice(HANDBOOK, "`ask` has four parts", end="## Credentials")

    assert "`ask` has four parts, in this order, and asks nothing outside them" in text


def test_handbook_part_1_is_one_selection_round_with_options_named_by_the_resulting_state():
    item = _slice(HANDBOOK, "1. **One selection round.**")

    assert "Everything with a fixed set of values (the table below) is one interactive selection" in item
    assert "each option is named by the state it results in" in item


def test_handbook_part_2_is_one_free_text_block_for_youtrack():
    item = _slice(HANDBOOK, "2. **`youtrack` only: one free-text block**")

    assert "for the instance name, the tracker URL, the project key, the token source and your login" in item


def test_handbook_part_3_asks_only_the_values_the_proposal_could_not_place():
    item = _slice(HANDBOOK, "3. **`youtrack` only: the mapping gaps.**")

    assert "only the values it could not place are asked" in item


def test_handbook_part_4_is_one_closing_summary_confirmed_once():
    item = _slice(HANDBOOK, "4. **One closing summary,**")

    assert '**One closing summary,** "I will write and commit this"' in item
    assert "You confirm it once" in item
    assert "the diff and the binding line are shown in it, not asked about separately" in item


def test_handbook_step_table_says_ask_has_four_parts_and_write_is_confirmed_once():
    ask_row = _slice(HANDBOOK, "| `ask` |", end="\n| `write` |")
    write_row = _slice(HANDBOOK, "| `write` |", end="\n| `check` |")

    assert "in four parts (see below)" in ask_row
    assert "| Answer; confirm the summary |" in ask_row
    assert "and shows the diff in the closing summary" in write_row
    assert "writes for real, exactly once, after you confirmed it" in write_row
    assert "| Confirm the summary once |" in write_row
    assert "Confirm each diff" not in write_row


def test_handbook_lists_the_public_repo_answer_as_kept_out_of_the_config():
    row = _slice(HANDBOOK, "| Public repo |", end="\n| Regulatory |")

    assert "Yes or no" in row
    assert "not written to the config" in row
    assert "used by the `constitution` step" in row


def test_handbook_test_and_lint_commands_are_a_confirm_correct_or_leave_out_selection():
    row = _slice(HANDBOOK, "| Test and lint commands |", end="\n\n")

    assert "A selection of confirm, correct or leave out per command" in row


def test_handbook_youtrack_block_asks_the_login_with_the_other_values_and_milestone_mode_in_the_selection():
    text = _slice(HANDBOOK, "For `youtrack` the orchestrator asks one free-text block", end="The milestone field is")

    assert "the project key (the short name, for example `CT`, or the internal id), where the token comes from" in text
    assert "an optional login" in text
    assert "`milestone_mode` is part of the selection round" in text


def test_handbook_says_the_closing_summary_carries_the_binding_line():
    paragraph = _slice(HANDBOOK, "`ccpr config credentials` files that source outside the project")

    assert "Its dry run prints the binding line" in paragraph
    assert "The closing summary carries the binding line: read it there, before you confirm." in paragraph


def test_handbook_says_default_guesses_are_not_asked_and_show_in_the_second_dry_run():
    paragraph = _slice(HANDBOOK, "The proposal matches names")

    assert "You are not asked about them one by one" in paragraph
    assert "they show with the maps in the closing summary" in paragraph
    assert "second write" not in paragraph


def test_ask_has_four_parts_in_order_and_asks_nothing_outside_them():
    paragraph = _slice(ASK, "The step has four parts")
    text = _slice(ASK, "**Part 1", end="Record the answers")

    assert "The step has four parts, in this order" in paragraph
    assert "Nothing is asked outside them, and no field gets a message of its own" in paragraph
    parts = ["**Part 1:", "**Part 2:", "**Part 3:", "**Part 4:"]
    assert [text.index(part) for part in parts] == sorted(text.index(part) for part in parts)


def test_ask_part_1_says_what_the_provider_and_regulatory_and_public_repo_choices_are():
    provider = _slice(ASK, "- **Work-item provider**")
    regulatory = _slice(ASK, "- **Regulatory**")
    public_repo = _slice(ASK, "- **Public repo**")

    assert "`youtrack` (asked further in parts 2 and 3)" in provider
    assert "the human may select none, one or both" in regulatory
    assert "whether the repository will be public" in public_repo


def test_ask_part_3_keeps_the_default_guesses_in_the_maps():
    step = _slice(WRITE, "b. Run `ccpr config propose-mappings", end="c. Add the confirmed maps")

    assert "they stay in the maps" in step


def test_handbook_part_3_follows_the_proposal():
    item = _slice(HANDBOOK, "3. **`youtrack` only: the mapping gaps.**")

    assert "After the proposal (see [Tracker mappings](#tracker-mappings-youtrack-only))" in item
