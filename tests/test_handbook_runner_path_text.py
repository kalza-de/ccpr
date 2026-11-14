"""The handbook sentence on the PATH of runner sessions (docs/handbook/commands.md `sprint run`).
The behaviour is pinned in test_cli_sprint_run.py.
"""

from pathlib import Path

HANDBOOK = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"
ANCHOR = "Each session is a headless `claude -p` run in the project root"


def _session_paragraph():
    text = HANDBOOK.read_text(encoding="utf-8")
    return " ".join(text[text.index(ANCHOR) :].split("\n\n")[0].split())


def test_the_session_hooks_run_the_ccpr_that_is_first_on_path():
    assert "The session hooks run the `ccpr` that is first on `PATH`" in _session_paragraph()


def test_the_runner_leaves_path_unchanged():
    assert "the runner leaves `PATH` unchanged" in _session_paragraph()


def test_the_runner_warns_when_the_ccpr_on_path_is_not_its_own_install():
    assert "When that is not the runner's own install" in _session_paragraph()


def test_the_warning_covers_no_ccpr_on_path_none_beside_the_interpreter_and_a_different_one():
    assert "(none on `PATH`, none beside the interpreter, or a different one)" in _session_paragraph()


def test_the_warning_comes_before_the_first_session_and_the_runner_goes_on():
    assert "it warns before the first session and goes on;" in _session_paragraph()


def test_the_way_out_is_to_start_the_runner_from_the_install_first_on_path():
    assert "start `ccpr sprint run` from the install that is first on `PATH`." in _session_paragraph()
