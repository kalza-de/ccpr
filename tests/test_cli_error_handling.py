"""Every failure an engine command can hit reaches the user as one `error:` line
and a deliberate exit code, never a traceback; an unknown command is a usage
error (2).
"""

from _cli_engine_test_helpers import make_project, run_ccpr


def _assert_clean_failure(result, code):
    assert result.returncode == code, (result.returncode, result.stderr)
    assert "Traceback" not in result.stderr
    assert "error:" in result.stderr
    assert result.stdout == ""


def _project_with_a_run_at_the_triage_gate(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")
    run_ccpr(project_root, "step", "done", "investigate")
    run_ccpr(project_root, "outcome", "bug")
    return project_root


def test_runs_start_in_a_directory_that_is_not_a_git_repository_is_an_engine_error(tmp_path):
    project_root = make_project(tmp_path)
    not_a_repo = tmp_path / "plain"
    not_a_repo.mkdir()

    result = run_ccpr(project_root, "runs", "start", "bugfix", "--project", str(not_a_repo))

    _assert_clean_failure(result, 1)


def test_gate_on_a_hand_edited_run_file_is_an_engine_error_not_a_traceback(tmp_path):
    project_root = _project_with_a_run_at_the_triage_gate(tmp_path)
    [run_file] = (project_root / ".ccpr-state" / "runs").glob("*.md")
    run_file.write_text(run_file.read_text(encoding="utf-8").replace("gate_passed: false", "gate_passed: true", 1), encoding="utf-8")

    result = run_ccpr(project_root, "gate")

    _assert_clean_failure(result, 1)


def test_gate_when_git_state_is_gone_is_an_engine_error_not_a_traceback(tmp_path):
    import shutil

    project_root = _project_with_a_run_at_the_triage_gate(tmp_path)
    shutil.rmtree(project_root / ".git")

    result = run_ccpr(project_root, "gate")

    _assert_clean_failure(result, 1)


def test_an_unknown_command_is_a_usage_error_with_an_accurate_message(tmp_path):
    project_root = make_project(tmp_path)

    result = run_ccpr(project_root, "frobnicate")

    assert result.returncode == 2
    assert "unknown command 'frobnicate'" in result.stderr
    assert "not implemented" not in result.stderr


def _main_raising(monkeypatch, exc):
    from ccpr import cli

    def _boom(argv):
        raise exc

    monkeypatch.setattr(cli, "_dispatch", _boom)
    return cli.main(["status"])


def test_an_unexpected_exception_is_one_line_and_no_traceback_by_default(monkeypatch, capsys):
    monkeypatch.delenv("CCPR_DEBUG", raising=False)

    code = _main_raising(monkeypatch, RuntimeError("boom"))

    err = capsys.readouterr().err
    assert code == 1
    assert "unexpected RuntimeError: boom" in err
    assert "Traceback" not in err


def test_ccpr_debug_adds_the_traceback_without_changing_the_message_or_the_exit_code(monkeypatch, capsys):
    monkeypatch.setenv("CCPR_DEBUG", "1")

    code = _main_raising(monkeypatch, RuntimeError("boom"))

    err = capsys.readouterr().err
    assert code == 1
    assert "unexpected RuntimeError: boom" in err
    assert "Traceback" in err


def test_ccpr_debug_does_not_add_a_traceback_to_an_expected_engine_error(monkeypatch, capsys):
    from ccpr.errors import EngineError

    monkeypatch.setenv("CCPR_DEBUG", "1")

    code = _main_raising(monkeypatch, EngineError("no such run"))

    assert code == 1
    assert "Traceback" not in capsys.readouterr().err
