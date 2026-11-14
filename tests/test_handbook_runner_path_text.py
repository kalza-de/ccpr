"""The handbook sentence on the PATH of runner sessions (docs/handbook/commands.md `sprint run`).
The behaviour is pinned in test_cli_sprint_run.py.
"""

from pathlib import Path

HANDBOOK = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"
ANCHOR = "Each session is a headless `claude -p` run in the project root"


def _session_paragraph():
    text = HANDBOOK.read_text(encoding="utf-8")
    return " ".join(text[text.index(ANCHOR) :].split("\n\n")[0].split())


def test_the_runner_puts_the_bin_directory_of_its_own_install_first_on_path_for_its_sessions():
    assert "puts the bin directory of its own install first on `PATH` for its sessions" in _session_paragraph()


def test_hooks_and_agents_of_a_session_use_the_runners_ccpr_install():
    assert "so hooks and agents use that install" in _session_paragraph()


def test_the_runner_warns_before_the_first_session_when_no_ccpr_sits_in_that_directory_and_goes_on():
    paragraph = _session_paragraph()
    assert "When no `ccpr` sits there, it warns before the first session" in paragraph
    assert "and goes on." in paragraph
