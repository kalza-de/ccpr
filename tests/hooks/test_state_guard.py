"""Entry-script-level tests for hooks/state_guard.py (IC-22).

Runs the real entry script as a subprocess (see tests/hooks/helpers.py)
against real temp directories. See tests/test_hook_state.py for the
pure `ccpr.hooks.state.decide()` matrix, exercised directly (no
subprocess) for speed; this module only needs to prove the entry
script wires that logic to stdin/exit codes correctly.
"""

import hashlib
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helpers import run_guard_case  # noqa: E402

GUARD_COVERAGE = {
    "entry_script": "state_guard.py",
    "cases": {"allowed", "forbidden", "broken_input"},
}

_PROTECTED_PATH_RE = re.compile(r"mentions a protected path \(([^)]*)\)")


def _fragments_mentioned(text):
    """The comma-separated fragment list a Bash-guard denial's "mentions
    a protected path (...)" reason names -- mirrors
    tests/test_hook_state.py's helper of the same name.

    The denied command segment itself is also echoed verbatim in the
    same reason text (`{segment!r}`), so a plain `fragment in
    result.stderr` check would pass even if the guard matched the
    fragment for the wrong reason (or not at all) -- the fragment text
    is already present in the input. Scoping the check to this
    parenthetical instead pins that the guard's own fragment-detection
    logic, not just the echoed input, produced it.
    """
    match = _PROTECTED_PATH_RE.search(text)
    assert match, f"text does not look like a protected-path Bash denial: {text!r}"
    return match.group(1)


def _payload(*, tool_name, tool_input, agent_type=None):
    body = {
        "session_id": "sess-1",
        "hook_event_name": "PreToolUse",
        "tool_name": tool_name,
        "tool_input": tool_input,
    }
    if agent_type is not None:
        body["agent_id"] = "agent-1"
        body["agent_type"] = agent_type
    return json.dumps(body)


def _env(project_dir):
    env = dict(os.environ)
    env["CLAUDE_PROJECT_DIR"] = str(project_dir)
    return env


def _run(payload_text, *, project_dir):
    return run_guard_case("state_guard.py", payload_text, env=_env(project_dir))


def test_allowed_write_outside_every_protected_path(tmp_path):
    payload = _payload(tool_name="Write", tool_input={"file_path": "src/main.py", "content": "x"})

    result = _run(payload, project_dir=tmp_path)

    assert result.returncode == 0, result.stderr
    assert "outside every ccpr-protected path" in result.stdout


def test_forbidden_write_to_runs(tmp_path):
    (tmp_path / ".ccpr-state" / "runs").mkdir(parents=True)
    payload = _payload(tool_name="Write", tool_input={"file_path": ".ccpr-state/runs/foo.md", "content": "x"})

    result = _run(payload, project_dir=tmp_path)

    assert result.returncode == 2
    assert ".ccpr-state/runs" in result.stderr


def test_broken_input_fails_closed_with_exit_two():
    broken_inputs = ["", "not json", '{"tool_name": 5}']

    for stdin_text in broken_inputs:
        result = run_guard_case("state_guard.py", stdin_text, env=dict(os.environ))

        assert result.returncode == 2, f"stdin={stdin_text!r} did not fail closed"
        assert "failed closed" in result.stderr


def test_bash_read_of_a_protected_path_is_denied_with_a_pointer_to_the_read_tools(tmp_path):
    payload = _payload(tool_name="Bash", tool_input={"command": "cat .ccpr-state/runs/a.md"})

    result = _run(payload, project_dir=tmp_path)

    assert result.returncode == 2
    assert "ccpr status" in result.stderr


def test_bash_redirect_into_a_protected_path_is_denied(tmp_path):
    payload = _payload(tool_name="Bash", tool_input={"command": "echo x > .ccpr-state/runs/a.md"})

    result = _run(payload, project_dir=tmp_path)

    assert result.returncode == 2
    assert ".ccpr-state" in _fragments_mentioned(result.stderr)


def test_bash_engine_wrapper_invocation_is_allowed(tmp_path):
    payload = _payload(tool_name="Bash", tool_input={"command": ".ccpr/bin/ccpr status"})

    result = _run(payload, project_dir=tmp_path)

    assert result.returncode == 0, result.stderr


def test_read_only_agent_writing_a_source_file_is_denied(tmp_path):
    payload = _payload(
        tool_name="Write",
        tool_input={"file_path": "src/main.py", "content": "x"},
        agent_type="code-reviewer",
    )

    result = _run(payload, project_dir=tmp_path)

    assert result.returncode == 2
    assert "code-reviewer" in result.stderr


def test_a_non_guarded_tool_is_allowed_without_touching_the_filesystem(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.py").write_text("x = 1\n", encoding="utf-8")
    payload = _payload(tool_name="Grep", tool_input={"pattern": "TODO"})

    before = _tree_snapshot(tmp_path)
    result = _run(payload, project_dir=tmp_path)
    after = _tree_snapshot(tmp_path)

    assert result.returncode == 0, result.stderr
    assert before == after


def _tree_snapshot(root):
    """`{relative_path: (size, mtime_ns, content_hash)}` for every file
    under `root` -- a guard that touched the project tree despite
    allowing a non-guarded tool call would show up here. Mirrors
    `tests/hooks/test_team_guard.py`'s helper of the same name.
    """
    snapshot = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            data = path.read_bytes()
            stat = path.stat()
            rel = str(path.relative_to(root))
            snapshot[rel] = (stat.st_size, stat.st_mtime_ns, hashlib.sha256(data).hexdigest())
    return snapshot


def test_main_session_decide_asks_the_human_with_exit_zero_and_json(tmp_path):
    payload = _payload(tool_name="Bash", tool_input={"command": ".ccpr/bin/ccpr decide gate-1 retry"})

    result = _run(payload, project_dir=tmp_path)

    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)["hookSpecificOutput"]
    assert output["hookEventName"] == "PreToolUse"
    assert output["permissionDecision"] == "ask"
    assert "human" in output["permissionDecisionReason"]


def test_main_session_judging_with_no_bound_run_asks_the_human(tmp_path):
    payload = _payload(tool_name="Bash", tool_input={"command": "ccpr gate --judge 'exit[0]=pass'"})

    result = _run(payload, project_dir=tmp_path)

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"] == "ask"


def test_subagent_engine_transition_is_denied_with_exit_two(tmp_path):
    payload = _payload(
        tool_name="Bash", tool_input={"command": ".ccpr/bin/ccpr gate --judge 'dod[1]=pass:ok'"}, agent_type="debugger"
    )

    result = _run(payload, project_dir=tmp_path)

    assert result.returncode == 2
    assert "main session" in result.stderr
    assert result.stdout == ""
