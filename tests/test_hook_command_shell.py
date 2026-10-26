"""The generated hook commands, executed in a real shell (`dash -c` and `bash -c`)
with a `ccpr` that is only a shim in a temporary directory: the real source
under test, or a fake that exits with a fixed code. `PATH` is that directory
alone (see tests/_hook_shell_helpers.py).
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _engine_test_helpers import init_repo  # noqa: E402
from _hook_shell_helpers import (  # noqa: E402
    SHELLS,
    fake_ccpr_shim,
    real_ccpr_shim,
    run_in_shell,
    shadowed_ccpr_shim,
)

from ccpr.install.settings import context_command, guard_command, hook_command  # noqa: E402

pytestmark = pytest.mark.parametrize("shell", SHELLS)

FAIL_CLOSED = "failed closed"
DIAGNOSIS = "run ccpr --version to diagnose"
CONTEXT_HINT = "run ccpr --version or reproduce with: ccpr hook {name} </dev/null"
NOT_ON_PATH = "127 means ccpr is not on PATH"
MARKER = "fake-ccpr-marker"

GUARD = hook_command("team-guard")
CONTEXT_NAMES = ["session-start", "prompt-status", "subagent-start"]


def _no_ccpr_on_path(tmp_path):
    empty = tmp_path / "empty-path"
    empty.mkdir()
    return empty


def _payload(session_id="sess-1", subagent_type="wingman"):
    return json.dumps(
        {
            "session_id": session_id,
            "hook_event_name": "PreToolUse",
            "tool_name": "Agent",
            "tool_input": {"subagent_type": subagent_type},
        }
    )


def _project_env(tmp_path):
    project = tmp_path / "project"
    init_repo(project)
    return {"CLAUDE_PROJECT_DIR": str(project)}


def _context_message(name, rc):
    """The one stderr line a failing context command prints: Claude Code shows
    only the first stderr line of a non-blocking error, so ccpr's own stderr is
    discarded.
    """
    return (
        f"ccpr hook {name} failed with exit code {rc} ({NOT_ON_PATH}); "
        + CONTEXT_HINT.format(name=name)
        + "\n"
    )


# ---- guard ---------------------------------------------------------------


def test_guard_blocks_with_a_readable_message_when_ccpr_is_not_on_path(shell, tmp_path):
    completed = run_in_shell(shell, GUARD, _no_ccpr_on_path(tmp_path), stdin=_payload())

    assert completed.returncode == 2
    assert "ccpr hook team-guard failed closed with exit code 127" in completed.stderr
    assert NOT_ON_PATH in completed.stderr
    assert DIAGNOSIS in completed.stderr


def test_guard_passes_a_block_of_ccpr_through_with_only_its_own_reason(shell, tmp_path):
    path_dir = fake_ccpr_shim(tmp_path / "bin", 2)

    completed = run_in_shell(shell, GUARD, path_dir, stdin=_payload())

    assert completed.returncode == 2
    assert completed.stderr == MARKER + "\n"


@pytest.mark.parametrize("ccpr_exit", [1, 126, 127, 139])
def test_guard_fails_closed_with_the_message_on_any_other_exit_of_ccpr(shell, tmp_path, ccpr_exit):
    path_dir = fake_ccpr_shim(tmp_path / "bin", ccpr_exit)

    completed = run_in_shell(shell, GUARD, path_dir, stdin=_payload())

    assert completed.returncode == 2
    assert MARKER in completed.stderr
    assert f"ccpr hook team-guard failed closed with exit code {ccpr_exit}" in completed.stderr
    assert NOT_ON_PATH in completed.stderr
    assert DIAGNOSIS in completed.stderr


def test_guard_passes_exit_0_through_without_a_message(shell, tmp_path):
    path_dir = fake_ccpr_shim(tmp_path / "bin", 0)

    completed = run_in_shell(shell, GUARD, path_dir, stdin=_payload())

    assert completed.returncode == 0
    assert completed.stderr == MARKER + "\n"


def test_guard_delivers_stdin_to_ccpr(shell, tmp_path):
    from _hook_shell_helpers import write_shim

    path_dir = write_shim(tmp_path / "bin", 'read -r line\necho "got:$line"\n')

    completed = run_in_shell(shell, GUARD, path_dir, stdin='{"tool_name": "Agent"}\n')

    assert completed.returncode == 0
    assert completed.stdout == 'got:{"tool_name": "Agent"}\n'


def test_real_team_guard_blocks_a_forbidden_agent_with_its_own_reason_only(shell, tmp_path):
    path_dir = real_ccpr_shim(tmp_path / "bin")

    completed = run_in_shell(
        shell, GUARD, path_dir, stdin=_payload(subagent_type="debugger"), env=_project_env(tmp_path)
    )

    assert completed.returncode == 2, completed.stderr
    assert "ccpr guard team_guard blocked" in completed.stderr
    assert "no run is bound" in completed.stderr
    assert FAIL_CLOSED not in completed.stderr
    assert DIAGNOSIS not in completed.stderr


def test_real_team_guard_allows_a_core_pack_agent(shell, tmp_path):
    path_dir = real_ccpr_shim(tmp_path / "bin")

    completed = run_in_shell(shell, GUARD, path_dir, stdin=_payload(), env=_project_env(tmp_path))

    assert completed.returncode == 0, completed.stderr
    assert "'wingman' is in the core pack" in completed.stdout


def test_real_team_guard_fails_closed_on_broken_input_with_its_own_message(shell, tmp_path):
    path_dir = real_ccpr_shim(tmp_path / "bin")

    completed = run_in_shell(shell, GUARD, path_dir, stdin="not json", env=_project_env(tmp_path))

    assert completed.returncode == 2
    assert "ccpr guard team_guard failed closed: invalid JSON" in completed.stderr
    assert DIAGNOSIS not in completed.stderr


def test_a_guard_command_for_an_unknown_hook_name_fails_closed_with_the_message_not_usage(shell, tmp_path):
    path_dir = real_ccpr_shim(tmp_path / "bin")

    completed = run_in_shell(shell, guard_command("no-such-hook"), path_dir, stdin=_payload())

    assert completed.returncode == 2
    assert "ccpr hook: error: argument <name>: invalid choice: 'no-such-hook'" in completed.stderr
    assert "ccpr hook no-such-hook failed closed with exit code 1" in completed.stderr
    assert "usage:" not in completed.stderr


# ---- context hooks --------------------------------------------------------


@pytest.mark.parametrize("name", CONTEXT_NAMES)
def test_context_hook_does_not_block_and_says_why_when_ccpr_is_not_on_path(shell, tmp_path, name):
    completed = run_in_shell(shell, hook_command(name), _no_ccpr_on_path(tmp_path), stdin=_payload())

    assert completed.returncode == 1
    assert completed.stderr == _context_message(name, 127)


@pytest.mark.parametrize("name", CONTEXT_NAMES)
@pytest.mark.parametrize("ccpr_exit", [1, 2, 127])
def test_context_hook_turns_every_failure_of_ccpr_into_exit_1_with_the_message(shell, tmp_path, name, ccpr_exit):
    path_dir = fake_ccpr_shim(tmp_path / "bin", ccpr_exit)

    completed = run_in_shell(shell, hook_command(name), path_dir, stdin=_payload())

    assert completed.returncode == 1
    assert completed.stderr == _context_message(name, ccpr_exit)
    assert MARKER not in completed.stderr


@pytest.mark.parametrize("name", CONTEXT_NAMES)
def test_context_hook_passes_exit_0_through_without_a_message(shell, tmp_path, name):
    path_dir = fake_ccpr_shim(tmp_path / "bin", 0)

    completed = run_in_shell(shell, hook_command(name), path_dir, stdin=_payload())

    assert completed.returncode == 0
    assert completed.stderr == ""


def test_a_context_command_for_an_unknown_hook_name_exits_1_never_2(shell, tmp_path):
    path_dir = real_ccpr_shim(tmp_path / "bin")

    completed = run_in_shell(shell, context_command("no-such-hook"), path_dir, stdin=_payload())

    assert completed.returncode == 1
    assert completed.stderr == _context_message("no-such-hook", 1)


def test_real_session_start_prints_one_json_object_with_the_brief_and_the_self_test_failures(shell, tmp_path):
    path_dir = real_ccpr_shim(tmp_path / "bin")

    completed = run_in_shell(
        shell, hook_command("session-start"), path_dir, stdin=_payload(), env=_project_env(tmp_path)
    )

    assert completed.returncode == 0, completed.stderr
    obj = json.loads(completed.stdout)
    assert "orchestrator" in obj["hookSpecificOutput"]["additionalContext"].lower()
    assert any(line.startswith("self-test: settings-file") for line in obj["systemMessage"].splitlines())


def test_real_subagent_start_keeps_stdout_empty_on_a_degraded_run(shell, tmp_path):
    path_dir = real_ccpr_shim(tmp_path / "bin")

    completed = run_in_shell(shell, hook_command("subagent-start"), path_dir, stdin="", env=_project_env(tmp_path))

    assert completed.returncode == 0
    assert completed.stdout == ""


# ---- ccpr that fails to import ---------------------------------------------


def _broken_import_path(tmp_path):
    return shadowed_ccpr_shim(tmp_path / "bin", tmp_path / "shadow")


def test_the_shadowed_ccpr_really_fails_with_an_import_error(shell, tmp_path):
    completed = run_in_shell(shell, "ccpr --version", _broken_import_path(tmp_path))

    assert completed.returncode == 1
    assert "ImportError: simulated" in completed.stderr


def test_guard_fails_closed_with_the_message_when_ccpr_cannot_be_imported(shell, tmp_path):
    completed = run_in_shell(shell, GUARD, _broken_import_path(tmp_path), stdin=_payload())

    assert completed.returncode == 2
    assert "ImportError: simulated" in completed.stderr
    assert "ccpr hook team-guard failed closed with exit code 1" in completed.stderr


def test_context_hook_shows_only_its_message_when_ccpr_cannot_be_imported(shell, tmp_path):
    completed = run_in_shell(shell, hook_command("session-start"), _broken_import_path(tmp_path), stdin=_payload())

    assert completed.returncode == 1
    assert completed.stderr == _context_message("session-start", 1)
    assert "ImportError" not in completed.stderr
