"""Tests for `ccpr start` -- exec of an interactive `claude` session with a
first message. The exec, PATH lookup and TTY check are injected, so no real
claude is ever launched.
"""

import pytest

from ccpr.commands import start_cmd

from _cli_engine_test_helpers import init_repo


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A git project whose working directory is a subdirectory of it."""
    root = init_repo(tmp_path / "project").resolve()
    (root / "sub").mkdir()
    monkeypatch.chdir(root / "sub")
    return root


class Recorder:
    def __init__(self):
        self.calls = []

    def __call__(self, *args):
        self.calls.append(args)


def start(argv, ccpr_root, *, which="/usr/bin/claude", tty=True):
    execvp = Recorder()
    chdir = Recorder()
    code = start_cmd.run(
        argv,
        ccpr_root,
        execvp=execvp,
        chdir=chdir,
        which=lambda name: which,
        isatty=lambda: tty,
    )
    return code, execvp.calls, chdir.calls


def test_start_execs_claude_with_the_start_prompt_in_the_project_root(project, tmp_path):
    code, exec_calls, chdir_calls = start([], tmp_path / "ccpr")

    assert exec_calls == [("claude", ["claude", "--", start_cmd.START_PROMPT])]
    assert chdir_calls == [(project,)]
    assert code == 0


def test_start_passes_extra_arguments_to_claude_before_the_prompt(project, tmp_path):
    _, exec_calls, _ = start(["--model", "opus", "--verbose"], tmp_path / "ccpr")

    assert exec_calls == [
        ("claude", ["claude", "--model", "opus", "--verbose", "--", start_cmd.START_PROMPT])
    ]


def test_start_separates_the_prompt_so_a_trailing_flag_cannot_swallow_it(project, tmp_path):
    _, exec_calls, _ = start(["--add-dir", "../x"], tmp_path / "ccpr")

    assert exec_calls == [
        ("claude", ["claude", "--add-dir", "../x", "--", start_cmd.START_PROMPT])
    ]


def test_start_with_closed_stdin_is_refused_like_no_terminal(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(start_cmd.sys, "stdin", None)
    execvp = Recorder()

    code = start_cmd.run(
        [], tmp_path / "ccpr", execvp=execvp, chdir=Recorder(), which=lambda name: "/usr/bin/claude"
    )

    assert code == 2
    assert execvp.calls == []
    assert "terminal" in capsys.readouterr().err


def test_start_without_claude_on_path_is_an_error_and_launches_nothing(capsys, tmp_path):
    code, exec_calls, chdir_calls = start([], tmp_path / "ccpr", which=None)

    assert code == 1
    assert exec_calls == []
    assert chdir_calls == []
    err = capsys.readouterr().err
    assert err.strip().count("\n") == 0
    assert err.startswith("ccpr start: error:")
    assert "claude" in err


def test_start_without_a_tty_is_refused_and_launches_nothing(capsys, tmp_path):
    code, exec_calls, _ = start([], tmp_path / "ccpr", tty=False)

    assert code == 2
    assert exec_calls == []
    err = capsys.readouterr().err
    assert err.startswith("ccpr start: error:")
    assert "terminal" in err


def test_start_outside_a_git_repository_is_a_usage_error_naming_the_directory(capsys, tmp_path):
    code, exec_calls, chdir_calls = start([], tmp_path / "ccpr")

    assert code == 2
    assert exec_calls == []
    assert chdir_calls == []
    err = capsys.readouterr().err
    assert err.startswith("ccpr start: error:")
    assert str(tmp_path) in err
    assert "not inside a git repository" in err


def test_start_help_prints_usage_and_launches_nothing(capsys, tmp_path):
    code, exec_calls, chdir_calls = start(["--help"], tmp_path / "ccpr", tty=False, which=None)

    assert code == 0
    assert exec_calls == []
    assert chdir_calls == []
    assert "usage: ccpr start" in capsys.readouterr().out


def test_start_reports_a_failing_exec_as_an_engine_error(capsys, project, tmp_path):
    def failing_execvp(*args):
        raise OSError("exec format error")

    code = start_cmd.run(
        [],
        tmp_path / "ccpr",
        execvp=failing_execvp,
        chdir=Recorder(),
        which=lambda name: "/usr/bin/claude",
        isatty=lambda: True,
    )

    assert code == 1
    err = capsys.readouterr().err
    assert err.startswith("ccpr start: error:")
    assert "exec format error" in err
