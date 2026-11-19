"""Pins the handbook texts for `ccpr config credentials` and `config propose-mappings --answers`.

Each claim names the behaviour test that backs it (test_commands_config_cmd.py unless noted):

- files the credentials entry, writes no config, never prints a token:
  test_credentials_files_the_entry_and_writes_no_config
- binding line, rebinding line, unencrypted-token warning after the binding:
  test_credentials_states_a_rebinding_to_a_different_host
  test_credentials_prints_the_unencrypted_token_warning_after_the_binding
- `--dry-run` writes nothing: test_credentials_dry_run_writes_neither_file
- `--json` keys and warning key: test_credentials_json_carries_the_credentials_keys_and_the_warning
- refusals: test_credentials_refuses_invalid_answers_and_writes_nothing,
  test_credentials_refuses_the_files_provider, test_credentials_refuses_answers_without_youtrack_credentials,
  test_credentials_refuses_a_broken_credentials_file_and_changes_nothing,
  test_credentials_reports_a_failed_write_of_the_credentials_file,
  test_credentials_refuses_a_missing_answers_file
- refused while git is busy: test_cli_git_operation_guard.py::
  test_every_writing_command_refuses_and_changes_nothing_while_git_is_stopped_in_an_operation
- `--answers` of propose-mappings: test_propose_mappings_with_answers_needs_no_config_and_uses_the_filed_credentials,
  test_propose_mappings_answers_win_over_an_existing_config_with_another_instance,
  test_propose_mappings_with_answers_ignores_an_invalid_config,
  test_propose_mappings_with_answers_refuses_a_missing_answers_file,
  test_propose_mappings_with_answers_refuses_invalid_answers,
  test_propose_mappings_with_answers_refuses_the_files_provider,
  test_propose_mappings_without_a_config_fails_cleanly
"""

from pathlib import Path

COMMANDS = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"


def _flat(start, end):
    text = COMMANDS.read_text(encoding="utf-8")
    first = text.index(start)
    return " ".join(text[first : text.index(end, first)].split())


def _section():
    return _flat("### `ccpr config credentials`", "### `ccpr config show`")


def _bullet(start, end):
    section = _section()
    first = section.index(start)
    return section[first : section.index(end, first)]


def _propose_section():
    return _flat("### `ccpr config propose-mappings`", "### `ccpr config pin-version`")


def _answers_bullet():
    section = _propose_section()
    first = section.index("- `--answers <file.yml>` reads")
    return section[first : section.index("- With `--answers`", first)]


def test_the_usage_line_shows_answers_dry_run_and_json():
    text = COMMANDS.read_text(encoding="utf-8")
    assert "ccpr config credentials [--project <dir>] --answers <file.yml> [--dry-run] [--json]" in text


def test_the_handbook_says_credentials_files_the_answers_entry_in_the_user_local_file():
    assert (
        "Files the `youtrack_credentials` of an answers file (the file `config write` takes) "
        "in the user-local credentials file."
    ) in _section()


def test_the_handbook_says_credentials_writes_no_config():
    assert "It writes no `ccpr.config.yml`." in _section()


def test_the_handbook_says_credentials_prints_the_binding_line_like_write():
    assert "It prints the binding line, as `config write` does." in _section()


def test_the_handbook_says_credentials_adds_a_rebinding_line_for_another_host():
    assert ("If the name is already filed under another host, it adds `rebinding: <old> -> <new>`.") in _section()


def test_the_handbook_says_credentials_prints_the_unencrypted_token_warning_after_the_binding():
    bullet = _bullet("- It prints the binding line", "- `--dry-run`")
    assert "When the entry is plain http to a literal private IP with `allow_insecure_http: true`," in bullet
    assert "it prints the unencrypted-token warning after the binding lines." in bullet


def test_the_handbook_says_credentials_dry_run_prints_the_binding_and_writes_nothing():
    assert "- `--dry-run` prints the binding and writes nothing." in _section()


def test_the_handbook_says_credentials_json_has_the_credentials_keys_and_the_warning_when_set():
    bullet = _bullet("- `--json`", "- It never reads")
    assert "prints the `credentials_*` keys of `config write`," in bullet
    assert "and `insecure_http_warning` only when set." in bullet


def test_the_handbook_says_credentials_never_reads_or_prints_a_token_value():
    assert "- It never reads or prints a token value." in _section()


def test_the_handbook_names_the_credentials_refusals_with_exit_1_and_nothing_written():
    bullet = _bullet("- It refuses", "- It exits `2`")
    assert "It refuses with exit `1` and writes nothing when the answers are invalid," in bullet
    assert "`work_items.provider` is not `youtrack`," in bullet
    assert "the answers have no `youtrack_credentials`," in bullet
    assert "or the credentials file is invalid." in bullet


def test_the_handbook_says_credentials_exits_1_when_the_credentials_file_cannot_be_written():
    assert "It also exits `1` when the credentials file cannot be written." in _section()


def test_the_handbook_says_credentials_exits_2_for_a_missing_answers_file():
    assert "- It exits `2` when the answers file is missing." in _section()


def test_the_handbook_says_credentials_is_refused_while_git_is_busy():
    assert "- It is refused while git is busy, like `config write`." in _section()


def test_the_usage_line_of_propose_mappings_shows_answers():
    assert "ccpr config propose-mappings [--project <dir>] [--answers <file.yml>]" in _propose_section()


def test_the_handbook_says_propose_mappings_answers_replace_the_config_as_the_source_of_work_items():
    assert (
        "`--answers <file.yml>` reads `work_items` from that answers file instead of `ccpr.config.yml`."
    ) in _answers_bullet()


def test_the_handbook_says_propose_mappings_answers_win_over_an_existing_config():
    assert "The answers win over an existing config," in _answers_bullet()


def test_the_handbook_says_propose_mappings_answers_do_not_read_a_missing_or_invalid_config():
    assert "and a config that is missing or invalid is not read." in _answers_bullet()


def test_the_handbook_says_a_setup_run_can_propose_mappings_before_config_write():
    assert "A setup run can so propose mappings before `config write`;" in _answers_bullet()


def test_the_handbook_says_the_token_comes_from_the_credentials_file_filed_with_config_credentials():
    bullet = _answers_bullet()
    assert "the token comes from the credentials file," in bullet
    assert "so file it first with `config credentials`." in bullet


def test_the_handbook_names_the_propose_mappings_answers_refusals_and_exit_codes():
    section = _propose_section()
    assert "With `--answers`, a missing answers file exits `2`," in section
    assert "and invalid answers or the `files` provider exit `1`." in section


def test_the_handbook_says_propose_mappings_exits_1_without_a_config_and_without_answers():
    assert "exit `1` without a config and without `--answers`, or with another provider" in _propose_section()


def test_the_overview_and_the_permission_table_list_config_credentials():
    text = COMMANDS.read_text(encoding="utf-8")
    assert "`ccpr config <detect|write|credentials|show|propose-mappings|pin-version|permission-mode>`" in text
    assert "| `config credentials` | main session | request |" in text
