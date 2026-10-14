"""Where the hooks look for the project: `$CLAUDE_PROJECT_DIR` first, else the
payload's `cwd`, resolved to the main checkout through the git common dir.

Real `ccpr hook ...` subprocesses against real git repositories. The
environment is built explicitly, so no inherited `CLAUDE_PROJECT_DIR` or
`PATH` decides a result. The bound-run cases use a session whose run lets
`debugger` start: an unbound session would block it, so "allowed" proves the
binding was found.
"""

import json
import os
import subprocess

import pytest

from context_helpers import run_context_hook_case
from helpers import new_project, run_guard_case, start_run

from _engine_test_helpers import git, init_repo

from ccpr.engine import session

SESSION = "sess-root"


def _env(*, project_dir=None):
    env = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/nonexistent")}
    if project_dir is not None:
        env["CLAUDE_PROJECT_DIR"] = str(project_dir)
    return env


def _guard_payload(cwd):
    return json.dumps(
        {
            "session_id": SESSION,
            "hook_event_name": "PreToolUse",
            "tool_name": "Agent",
            "tool_input": {"subagent_type": "debugger"},
            "cwd": str(cwd),
        }
    )


def _bound_project(tmp_path):
    project = new_project(tmp_path)
    run_state = start_run(project)
    session.bind(project, SESSION, run_state.run)
    return project


def _guard(cwd, *, project_dir=None):
    return run_guard_case(
        "team-guard", _guard_payload(cwd), env=_env(project_dir=project_dir)
    )


def _outside(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    return outside


def _submodule_checkout(tmp_path):
    inner = init_repo(tmp_path / "inner")
    (inner / "f.txt").write_text("x\n")
    git(inner, "add", "-A")
    git(inner, "commit", "-q", "-m", "inner")
    outer = init_repo(tmp_path / "outer")
    git(
        outer,
        "-c",
        "protocol.file.allow=always",
        "submodule",
        "add",
        "-q",
        str(inner),
        "sub",
    )
    return outer / "sub"


def _separate_git_dir_checkout(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    subprocess.run(
        [
            "git",
            "init",
            "-q",
            "--separate-git-dir",
            str(tmp_path / "elsewhere"),
            str(work),
        ],
        check=True,
        capture_output=True,
    )
    return work


def test_guard_finds_the_binding_from_a_subdirectory_of_the_project_without_claude_project_dir(
    tmp_path,
):
    project = _bound_project(tmp_path)
    sub = project / "src" / "deep"
    sub.mkdir(parents=True)

    result = _guard(sub)

    assert result.returncode == 0, result.stderr
    assert "'debugger' is allowed" in result.stdout


def test_guard_blocks_naming_the_cause_when_the_payload_cwd_is_outside_any_git_repository(
    tmp_path,
):
    outside = _outside(tmp_path)

    result = _guard(outside)

    assert result.returncode == 2
    assert "not inside a git repository" in result.stderr
    assert str(outside) in result.stderr


@pytest.mark.parametrize(
    "make_checkout", [_submodule_checkout, _separate_git_dir_checkout]
)
def test_guard_blocks_naming_the_cause_for_a_submodule_or_separate_git_dir_checkout(
    tmp_path, make_checkout
):
    checkout = make_checkout(tmp_path)

    result = _guard(checkout)

    assert result.returncode == 2
    assert "not named .git" in result.stderr


def test_guard_blocks_when_there_is_neither_claude_project_dir_nor_a_payload_cwd():
    payload = json.dumps(
        {
            "session_id": SESSION,
            "tool_name": "Agent",
            "tool_input": {"subagent_type": "debugger"},
        }
    )

    result = run_guard_case("team-guard", payload, env=_env())

    assert result.returncode == 2
    assert "no CLAUDE_PROJECT_DIR and no payload cwd" in result.stderr


def test_claude_project_dir_wins_over_a_payload_cwd_outside_the_project(tmp_path):
    project = _bound_project(tmp_path)

    result = _guard(_outside(tmp_path), project_dir=project)

    assert result.returncode == 0, result.stderr
    assert "'debugger' is allowed" in result.stdout


def test_without_claude_project_dir_a_payload_cwd_outside_the_project_blocks(tmp_path):
    _bound_project(tmp_path)
    outside = _outside(tmp_path)

    result = _guard(outside)

    assert result.returncode == 2
    assert "not inside a git repository" in result.stderr


@pytest.mark.parametrize(
    ("hook", "payload"),
    [
        (
            "session-start",
            {
                "session_id": SESSION,
                "hook_event_name": "SessionStart",
                "source": "startup",
            },
        ),
        (
            "prompt-status",
            {
                "session_id": SESSION,
                "hook_event_name": "UserPromptSubmit",
                "prompt": "hi",
            },
        ),
        (
            "subagent-start",
            {
                "session_id": SESSION,
                "hook_event_name": "SubagentStart",
                "agent_type": "debugger",
            },
        ),
    ],
)
@pytest.mark.parametrize("where", ["outside", "submodule"])
def test_context_hooks_stay_silent_and_never_block_when_the_root_cannot_be_determined(
    tmp_path, hook, payload, where
):
    cwd = _outside(tmp_path) if where == "outside" else _submodule_checkout(tmp_path)

    result = run_context_hook_case(
        hook, json.dumps({**payload, "cwd": str(cwd)}), env=_env()
    )

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert "unavailable" not in result.stdout
    assert "Open runs" not in result.stdout
    assert "none bound" not in result.stdout
    if hook != "session-start":
        assert result.stdout == ""
