"""`run_command_line`: one parse-and-run for the gate's command criteria and the worktree setup."""

import sys

import pytest

from ccpr.engine import commandrun
from ccpr.engine.commandrun import CommandNotRunError, run_command_line


def test_an_exit_status_is_an_outcome_whatever_it_is(tmp_path):
    outcome = run_command_line(f"{sys.executable} -c 'import sys; print(1); sys.exit(3)'", tmp_path, 60)

    assert outcome.returncode == 3
    assert "1" in outcome.output_tail


def test_the_command_runs_in_the_given_directory(tmp_path):
    outcome = run_command_line(f"{sys.executable} -c 'import os; print(os.getcwd())'", tmp_path, 60)

    assert outcome.output_tail.strip() == str(tmp_path.resolve())


def test_the_command_is_run_without_a_shell(tmp_path):
    outcome = run_command_line("echo one ; echo two && echo three", tmp_path, 60)

    assert outcome.output_tail.strip() == "one ; echo two && echo three"


def test_the_output_tail_keeps_only_the_end(tmp_path, monkeypatch):
    monkeypatch.setattr(commandrun, "OUTPUT_TAIL_CHARS", 5)

    outcome = run_command_line(f"{sys.executable} -c 'print(\"0123456789\")'", tmp_path, 60)

    assert outcome.output_tail == "6789\n"


def test_the_output_tail_is_stdout_followed_by_stderr(tmp_path):
    code = "import sys; print('out'); print('err', file=sys.stderr)"

    outcome = run_command_line(f'{sys.executable} -c "{code}"', tmp_path, 60)

    assert outcome.output_tail == "out\nerr\n"


def test_non_utf8_output_is_shown_as_backslash_escapes_and_keeps_the_exit_status(tmp_path):
    code = "import sys; sys.stdout.buffer.write(b'ok \\xff\\n'); sys.stderr.buffer.write(b'\\xfe'); sys.exit(3)"

    outcome = run_command_line(f'{sys.executable} -c "{code}"', tmp_path, 60)

    assert outcome.returncode == 3
    assert "ok \\xff" in outcome.output_tail
    assert "\\xfe" in outcome.output_tail


def test_valid_utf8_output_stays_decoded(tmp_path):
    code = "import sys; sys.stdout.buffer.write('\\u00e4\\n'.encode())"

    outcome = run_command_line(f'{sys.executable} -c "{code}"', tmp_path, 60)

    assert outcome.output_tail == "\u00e4\n"


@pytest.mark.parametrize(
    ("command", "reason"),
    [("echo 'open", "could not parse"), ("   ", "empty command"), ("/nonexistent/program", "No such file")],
)
def test_a_command_that_cannot_run_raises_with_the_reason(tmp_path, command, reason):
    with pytest.raises(CommandNotRunError, match=reason):
        run_command_line(command, tmp_path, 60)


def test_a_timeout_raises(tmp_path):
    with pytest.raises(CommandNotRunError, match="timed out"):
        run_command_line(f"{sys.executable} -c 'import time; time.sleep(30)'", tmp_path, 0.2)
