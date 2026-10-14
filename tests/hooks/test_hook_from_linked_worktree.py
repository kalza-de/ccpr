"""The team guard, started from a real linked worktree, finds the session
binding in the main checkout (it lives in the git common dir).

The run's phase lets `debugger` start; an unbound session would block it as
core-pack-only, so "allowed" proves the binding was found. The environment is
built explicitly: `CLAUDE_PROJECT_DIR` is set only where the case says so.
"""

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helpers import run_guard_case  # noqa: E402
from test_team_guard import _new_project, _start_run  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from _engine_test_helpers import git  # noqa: E402

from ccpr.engine import session  # noqa: E402

SESSION = "sess-worktree"


def _env(*, project_dir=None):
    env = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", "/nonexistent")}
    if project_dir is not None:
        env["CLAUDE_PROJECT_DIR"] = str(project_dir)
    return env


def _bound_project_with_worktree(tmp_path):
    project = _new_project(tmp_path)
    session.bind(project, SESSION, _start_run(project).run)
    worktree = tmp_path / "project.worktrees" / "x"
    git(project, "worktree", "add", "-q", str(worktree), "-b", "item/x")
    subdirectory = worktree / "deep" / "er"
    subdirectory.mkdir(parents=True)
    return worktree, subdirectory


def _guard(cwd, *, project_dir=None):
    payload = json.dumps(
        {
            "session_id": SESSION,
            "hook_event_name": "PreToolUse",
            "tool_name": "Agent",
            "tool_input": {"subagent_type": "debugger"},
            "cwd": str(cwd),
        }
    )
    return run_guard_case("team-guard", payload, env=_env(project_dir=project_dir))


@pytest.mark.parametrize("claude_project_dir_is_the_worktree", [False, True])
def test_guard_in_a_linked_worktree_finds_the_binding_in_the_main_checkout(tmp_path, claude_project_dir_is_the_worktree):
    worktree, subdirectory = _bound_project_with_worktree(tmp_path)

    result = _guard(subdirectory, project_dir=worktree if claude_project_dir_is_the_worktree else None)

    assert result.returncode == 0, result.stderr
    assert "'debugger' is allowed" in result.stdout
