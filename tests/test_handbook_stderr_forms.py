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

import pytest

from ccpr import cli

from _cli_engine_test_helpers import init_repo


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
