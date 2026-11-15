"""The handbook sentence on the warning of `ccpr sprint start` without `commands.setup`, each claim pinned to the test
that makes it true."""

from pathlib import Path

COMMANDS = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"
WARN = "test_cli_sprint_start_setup_warning.py"


def _section():
    text = COMMANDS.read_text(encoding="utf-8")
    start = text.index("### `ccpr sprint start`")
    return " ".join(text[start : text.index("### `ccpr sprint list`")].split())


# Without `commands.setup` the warning is printed ...
def test_the_sentence_says_the_warning_is_the_one_of_runs_start_on_stderr():
    # behaviour: WARN::test_a_sprint_start_without_commands_setup_warns_on_stderr_naming_the_sprint_worktree
    assert (
        "Without `commands.setup` it prints, on stderr, the same warning as `runs start` for the sprint worktree"
        in _section()
    )


def test_the_sentence_says_json_has_the_warning_in_a_field():
    # behaviour: WARN::test_json_carries_the_warning_in_a_field_and_prints_nothing_on_stderr
    assert ", and `--json` has it in `warning` instead." in _section()
