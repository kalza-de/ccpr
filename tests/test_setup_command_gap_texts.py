"""The setup `detect` and `ask` steps and the handbook on suggested commands that
are not runnable, pinned claim by claim. The behaviour is pinned in
test_setup_detect.py and test_commands_config_cmd.py.
"""

import re
from pathlib import Path

import pytest

from ccpr.paths import data_root

DETECT = data_root() / "phases" / "setup" / "detect.md"
ASK = data_root() / "phases" / "setup" / "ask.md"
COMMANDS_HANDBOOK = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"


def _fold(text):
    return " ".join(text.split())


def _detect_check_paragraph():
    text = DETECT.read_text(encoding="utf-8")
    start = text.index("   `ccpr config detect` checks")
    return _fold(text[start : text.index("\n3. ", start)])


def _ask_item_6():
    text = ASK.read_text(encoding="utf-8")
    start = text.index("- **Test/lint commands**")
    return _fold(text[start : text.index("\n- **Milestone mode**", start)])


def _handbook_paragraph():
    text = COMMANDS_HANDBOOK.read_text(encoding="utf-8")
    start = text.index("Each suggested command is checked without being run")
    return _fold(text[start : text.index("\n\n", start)])


DETECT_CLAIMS = [
    pytest.param(
        "`ccpr config detect` checks the first word of each suggested command", id="checks-first-word-of-each"
    ),
    pytest.param("without running it:", id="without-running-it"),
    pytest.param("first the project-local tool directories", id="local-directories-first"),
    pytest.param("`.venv/bin`, `venv/bin`, `node_modules/.bin` and `vendor/bin`, in this order,", id="local-dir-order"),
    pytest.param("then the `PATH`.", id="then-path"),
    pytest.param(
        "A command found in a local directory is suggested with that relative path", id="local-path-suggested"
    ),
    pytest.param("in place of the bare name (for example `.venv/bin/pytest -q`).", id="replaces-bare-name"),
    pytest.param("A command it cannot find is left out of `suggested_commands`", id="not-found-left-out"),
    pytest.param("and listed under `command_gaps` with its reason;", id="listed-under-command-gaps"),
    pytest.param("name each such command and its reason to the human.", id="name-each-gap-to-human"),
    pytest.param("Only the first word is checked,", id="only-first-word"),
    pytest.param("so the inner command of an `sh -c` wrapper is not.", id="sh-c-inner-not-checked"),
]


@pytest.mark.parametrize("claim", DETECT_CLAIMS)
def test_detect_step_2_states(claim):
    assert claim in _detect_check_paragraph()


def test_detect_check_paragraph_belongs_to_step_2():
    steps = re.split(r"\n(?=\d+\. )", DETECT.read_text(encoding="utf-8"))
    step_2 = [s for s in steps if s.startswith("2. ")]
    assert len(step_2) == 1
    assert "`ccpr config detect` checks the first word" in _fold(step_2[0])


ASK_CLAIMS = [
    pytest.param("For each `command_gaps` entry of `detect`,", id="for-each-gap-entry"),
    pytest.param("do not offer the suggestion for confirmation:", id="no-confirmation-offer"),
    pytest.param("name the command and its reason,", id="name-command-and-reason"),
    pytest.param("and ask outright for a command to use or whether to leave that command out.", id="ask-outright"),
    pytest.param("`ccpr config write` does not check a command the human gives,", id="write-does-not-check"),
    pytest.param("so a corrected command is not checked again.", id="corrected-not-rechecked"),
]


@pytest.mark.parametrize("claim", ASK_CLAIMS)
def test_ask_item_6_states(claim):
    assert claim in _ask_item_6()


HANDBOOK_CLAIMS = [
    pytest.param("Each suggested command is checked without being run, on its first word only.", id="first-word-only"),
    pytest.param(
        "A bare name is looked up in `.venv/bin`, `venv/bin`, `node_modules/.bin` and `vendor/bin` of the project,"
        " in this order, then on the `PATH`;",
        id="lookup-order",
    ),
    pytest.param("a local directory wins over the `PATH`,", id="local-beats-path"),
    pytest.param("and the suggestion then names that relative path (`.venv/bin/pytest -q`),", id="relative-path"),
    pytest.param("because a configured command is run without a shell.", id="why-relative-path"),
    pytest.param(
        "A first word with a slash must be an executable file (a relative path counts from the project root).",
        id="slash-executable-file",
    ),
    pytest.param(
        "A command that is not found, is not an executable file or cannot be parsed"
        " is left out of `suggested_commands`;",
        id="three-gap-causes-left-out",
    ),
    pytest.param(
        "`--json` lists it under `command_gaps` (command name to `command` and `reason`)", id="json-command-gaps"
    ),
    pytest.param(
        "the text output prints a `command gaps:` block with one `<name>: <command> -- <reason>` line each.",
        id="text-block",
    ),
    pytest.param("The inner command of a `sh -c` call is not checked.", id="sh-c-not-checked"),
    pytest.param("`config write` does not check a command given in the answers.", id="write-does-not-check"),
]


@pytest.mark.parametrize("claim", HANDBOOK_CLAIMS)
def test_handbook_config_detect_states_the_command_check(claim):
    assert claim in _handbook_paragraph()


PROJECT_SETUP_HANDBOOK = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "recipes" / "project-setup.md"

TOOL_DIRECTORY_CLAIMS = [
    pytest.param("A suggestion such as `.venv/bin/pytest -q`", id="example-suggestion"),
    pytest.param("points into a tool directory of the project", id="points-into-tool-directory"),
    pytest.param("that git ignores and does not copy into a run's worktree;", id="not-copied-into-worktree"),
    pytest.param("if a command uses such a path,", id="when-a-command-uses-such-a-path"),
    pytest.param(
        "the project needs `commands.setup` to create that directory in the worktree,", id="needs-commands-setup"
    ),
    pytest.param("otherwise the gate's command fails there", id="gate-command-fails-otherwise"),
]


def _detect_tool_directory_paragraph():
    text = DETECT.read_text(encoding="utf-8")
    start = text.index("   A suggestion such as `.venv/bin/pytest -q`")
    return _fold(text[start : text.index("\n3. ", start)])


def _handbook_tool_directory_paragraph():
    text = PROJECT_SETUP_HANDBOOK.read_text(encoding="utf-8")
    start = text.index("A suggestion such as `.venv/bin/pytest -q`")
    return _fold(text[start : text.index("\n\n", start)])


@pytest.mark.parametrize("claim", TOOL_DIRECTORY_CLAIMS)
def test_detect_step_2_states_the_tool_directory_need(claim):
    assert claim in _detect_tool_directory_paragraph()


def test_detect_step_2_has_the_human_told_without_a_question_of_its_own():
    paragraph = _detect_tool_directory_paragraph()
    assert "Name this to the human;" in paragraph
    assert "it is not a question of its own." in paragraph


@pytest.mark.parametrize("claim", TOOL_DIRECTORY_CLAIMS)
def test_project_setup_handbook_states_the_tool_directory_need(claim):
    assert claim in _handbook_tool_directory_paragraph()


def test_project_setup_handbook_links_the_tool_directory_need_to_the_sprint_worktree_command():
    paragraph = _handbook_tool_directory_paragraph()
    assert "[`ccpr sprint worktree`](../commands.md#ccpr-sprint-worktree)" in paragraph
    commands = COMMANDS_HANDBOOK.read_text(encoding="utf-8")
    assert "\n### `ccpr sprint worktree`\n" in commands
