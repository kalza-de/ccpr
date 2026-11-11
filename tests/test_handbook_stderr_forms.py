"""The handbook paragraph on the three stderr forms (docs/handbook/commands.md)
and the behaviour it states, pinned claim by claim.

Behaviour of the `error:` form for exit 1 and 3 is pinned in
test_cli_engine_broken_run_file.py; the `error:` form for exit 4 and the
`warning:` form in test_cli_engine_versions.py
(test_runs_start_is_refused_with_exit_4_when_the_installed_version_is_older_than_the_pin,
test_runs_start_warns_on_stderr_and_starts_when_the_installed_version_is_newer_than_the_pin).
The four report-on-stdout cases (exit 1, no `error:` line) are pinned in
test_cli_report_on_stdout_exit_1.py, one test per case.
"""

from pathlib import Path

import pytest

from ccpr import cli

from _cli_engine_test_helpers import init_repo

COMMANDS_HANDBOOK = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"
PARAGRAPH_START = "A command that stops with a message, or warns, uses one of three forms on"

PINNED_PHRASES = [
    "A command that stops with a message, or warns, uses one of three forms on stderr.",
    "A refusal or error that ends the command with exit `1`, `2` or `4` is `<prog>: error: <message>`.",
    "A nothing-to-do message (exit `3`), for example for no open run or for `check` finding no files,"
    " is `<prog>: <message>`, with no word after the program name.",
    "A warning that does not change the exit code is `<prog>: warning: <message>`.",
    "A command whose result is a report on stdout exits `1` without an `error:` line when the report is a failure:"
    " a `gate` that records a `failed` verdict, `check` with findings, `inbox ingest` with rejected files,"
    " and a failed `sprint run`.",
    "`inbox ingest` with an unreadable `incoming/` or `entries/`, or an unusable `rejected/`, ends with the `error:` form instead, naming the path.",
    'With no open run, a run file that does not load is an error (exit `1`), not "no open run":',
    "the message names the file, its load error and the hint `ccpr runs abandon <run> --reason <why>`.",
    "This also holds for the run file of an already closed run, and `ccpr runs abandon` deletes such a file.",
    "The only open run is used although another run file does not load.",
]


def _paragraph():
    text = COMMANDS_HANDBOOK.read_text(encoding="utf-8")
    start = text.index(PARAGRAPH_START)
    return " ".join(text[start:].split("\n\n", 1)[0].split())


@pytest.mark.parametrize("phrase", PINNED_PHRASES)
def test_the_handbook_paragraph_states(phrase):
    assert phrase in _paragraph()


def test_the_handbook_paragraph_holds_nothing_but_pinned_sentences():
    rest = _paragraph()
    for phrase in PINNED_PHRASES:
        rest = rest.replace(phrase, "")
    assert rest.strip() == ""


def test_the_exit_code_table_names_a_run_file_that_does_not_load_for_exit_1_and_keeps_no_open_run_for_exit_3():
    rows = {
        line.split("|")[1].strip(): line
        for line in COMMANDS_HANDBOOK.read_text(encoding="utf-8").splitlines()
        if line.startswith("| `")
    }

    assert "a run file that does not load" in rows["`1`"]
    assert rows["`3`"].startswith("| `3` | Nothing to do: no open run,")


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = init_repo(tmp_path / "project").resolve()
    monkeypatch.chdir(root)
    monkeypatch.setattr(cli, "data_root", lambda: tmp_path / "no-packaged-data")
    return root


def test_check_finding_no_files_is_nothing_to_do_without_a_word_after_the_program_name(project, capsys):
    exit_code = cli.main(["check"])

    assert exit_code == 3
    assert capsys.readouterr().err == "ccpr check: 0 file(s) checked -- nothing to check\n"


def test_a_usage_error_is_an_error_line(project, capsys):
    exit_code = cli.main(["check", str(project / "missing.md")])

    assert exit_code == 2
    assert capsys.readouterr().err.startswith("ccpr check: error: no such file or directory")


def test_an_invalid_config_file_is_an_error_line(project, capsys):
    (project / "ccpr.config.yml").write_text("version: 1\nno_such_field: 1\n", encoding="utf-8")

    exit_code = cli.main(["config", "show"])

    assert exit_code == 1
    last_line = capsys.readouterr().err.rstrip("\n").split("\n")[-1]
    assert last_line.startswith("ccpr config show: error: ")
