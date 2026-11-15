"""What the handbook says about the read rule for the ccpr data directory (init step 7).

The behaviour is pinned in test_cli_init_data_read_rule.py and test_cli_init_tracked_settings_local.py.
"""

from pathlib import Path

COMMANDS = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"


def _step_7():
    text = COMMANDS.read_text(encoding="utf-8")
    start = text.index("### `ccpr init`")
    section = " ".join(text[start : text.index("### `ccpr check`", start)].split())
    return section[section.index(" 7. Adds the worktrees") : section.index(" 8. Runs a self-test")]


def test_the_rule_is_a_read_rule_for_the_data_directory_in_permissions_allow_of_the_same_file():
    step = _step_7()

    assert "In the same file it adds a read-only rule `Read(/<absolute path>/**)` for the ccpr data directory" in step
    assert "to `permissions.allow`," in step


def test_the_handbook_says_why_the_rule_is_there():
    step = _step_7()

    assert "because the step documents that `ccpr next` names lie in that directory, outside the project," in step
    assert "and a session in the default permission mode would ask before reading them." in step


def test_the_handbook_says_the_rule_gives_no_write_access():
    assert "The rule gives no write access." in _step_7()


def test_the_handbook_says_which_paths_get_a_rule():
    step = _step_7()

    assert "It is written for the resolved path of the data directory and," in step
    assert "where the path as `ccpr next` prints it differs because of a symlink, also for that path." in step
    assert "A data directory inside the project gets no rule." in step


def test_the_handbook_says_init_reports_the_rule_as_added_or_already_there():
    assert "It says what it added, or that the rule was already there." in _step_7()


def test_the_handbook_says_a_rule_for_an_earlier_data_directory_stays():
    step = _step_7()

    assert "A rule for an earlier data directory (after a Python or install change) stays in the file;" in step
    assert "`init` does not remove it." in step


def test_the_handbook_says_a_tracked_file_gets_no_path_and_no_rule_and_the_way_out_adds_them():
    step = _step_7()

    assert "step 4 adds no ignore line for it and this step writes no path or rule into it;" in step
    assert "`ccpr init` again, which adds them." in step


def test_the_handbook_says_an_allow_that_is_not_an_array_stops_init_with_the_directory_already_written():
    step = _step_7()

    assert "or has a `permissions.additionalDirectories` or a `permissions.allow` that is not a JSON array;" in step
    assert "in that last case the worktrees directory is already in the file." in step
