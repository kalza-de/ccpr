"""Entry-script-level tests for hooks/mcp_guard.py.

Runs the real entry script as a subprocess (see tests/hooks/helpers.py)
against real temp git projects, wired the same way `ccpr init` wires a
consuming project: `.ccpr-local/playbooks/` + `.ccpr-local/phases/`
fixture files, a run started via `ccpr.engine.runs.start()`, and a
session bound to it via `ccpr.engine.session.bind()`. `ccpr_root` (the
directory containing `hooks/`) is always this repo's own checkout,
the same way `hooks/team_guard.py`'s own entry-script tests set it up.

See tests/test_hook_mcp.py for the pure `matches_mcp_tool()` matrix,
exercised directly (no subprocess) for speed; this module only needs
to prove the entry script wires `ccpr.hooks.mcp.decide()` to
stdin/exit codes correctly, including the resolver/run-state plumbing
that only makes sense against a real project.
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helpers import run_guard_case  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from _engine_test_helpers import init_repo  # noqa: E402

from ccpr.engine import runs, session  # noqa: E402
from ccpr.resolver import resolve  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

GUARD_COVERAGE = {
    "entry_script": "mcp_guard.py",
    "cases": {"allowed", "forbidden", "broken_input"},
}

PLAYBOOK_MD = """---
id: mcp-guard-test
version: 1
title: Mcp Guard Test
summary: fixture playbook for the mcp guard's entry-script tests.
work_item:
  mode: none
phases:
  - use: restricted-phase
  - use: unrestricted-phase
  - use: no-mcp-tools-phase
  - use: override-phase
    mcp_tools:
      - "mcp__slack__*"
---
Fixture playbook.
"""

RESTRICTED_PHASE_MANIFEST_MD = """---
id: restricted-phase
title: Restricted Phase
tags: []
team:
  - debugger
inputs: []
outputs: []
steps: []
exit:
  - type: manual
    check: "exit review"
mcp_tools:
  - "mcp__github__*"
---
Fixture phase whose manifest restricts mcp_tools.
"""

UNRESTRICTED_PHASE_MANIFEST_MD = """---
id: unrestricted-phase
title: Unrestricted Phase
tags: []
team:
  - debugger
inputs: []
outputs: []
steps: []
exit:
  - type: manual
    check: "exit review"
---
Fixture phase whose manifest never declares mcp_tools.
"""

NO_MCP_TOOLS_PHASE_MANIFEST_MD = """---
id: no-mcp-tools-phase
title: No Mcp Tools Phase
tags: []
team:
  - debugger
inputs: []
outputs: []
steps: []
exit:
  - type: manual
    check: "exit review"
mcp_tools: []
---
Fixture phase whose manifest declares an empty mcp_tools list.
"""

OVERRIDE_PHASE_MANIFEST_MD = """---
id: override-phase
title: Override Phase
tags: []
team:
  - debugger
inputs: []
outputs: []
steps: []
exit:
  - type: manual
    check: "exit review"
mcp_tools:
  - "mcp__github__*"
---
Fixture phase whose manifest declares mcp_tools, overridden by the playbook.
"""


def _write_fixture_playbooks(project_root):
    local = project_root / ".ccpr-local"
    (local / "playbooks").mkdir(parents=True, exist_ok=True)
    (local / "phases" / "restricted-phase").mkdir(parents=True, exist_ok=True)
    (local / "phases" / "unrestricted-phase").mkdir(parents=True, exist_ok=True)
    (local / "phases" / "no-mcp-tools-phase").mkdir(parents=True, exist_ok=True)
    (local / "phases" / "override-phase").mkdir(parents=True, exist_ok=True)

    (local / "playbooks" / "mcp-guard-test.md").write_text(PLAYBOOK_MD, encoding="utf-8")
    (local / "phases" / "restricted-phase" / "manifest.md").write_text(
        RESTRICTED_PHASE_MANIFEST_MD, encoding="utf-8"
    )
    (local / "phases" / "unrestricted-phase" / "manifest.md").write_text(
        UNRESTRICTED_PHASE_MANIFEST_MD, encoding="utf-8"
    )
    (local / "phases" / "no-mcp-tools-phase" / "manifest.md").write_text(
        NO_MCP_TOOLS_PHASE_MANIFEST_MD, encoding="utf-8"
    )
    (local / "phases" / "override-phase" / "manifest.md").write_text(
        OVERRIDE_PHASE_MANIFEST_MD, encoding="utf-8"
    )


def _new_project(tmp_path, name="project"):
    project = tmp_path / name
    init_repo(project)
    _write_fixture_playbooks(project)
    return project


def _bare_project(tmp_path, name="project"):
    """A real git project with no fixture playbooks -- for cases that
    never get as far as resolving one (no bound run, broken input,
    unsafe session id, ...).
    """
    project = tmp_path / name
    init_repo(project)
    return project


def _start_run(project_root, *, phase=None):
    resolution = resolve(REPO_ROOT, project_root=project_root, config=None)
    assert resolution.errors == [], resolution.errors
    run_state = runs.start(resolution, "mcp-guard-test", project_root, REPO_ROOT)
    if phase is not None and phase != run_state.phase:
        run_state = runs.update(project_root, run_state.run, phase=phase)
    return run_state


def _payload(session_id, *, tool_name="mcp__github__create_issue", cwd=None, tool_input=None):
    body = {
        "session_id": session_id,
        "hook_event_name": "PreToolUse",
        "tool_name": tool_name,
        "tool_input": tool_input or {},
    }
    if cwd is not None:
        body["cwd"] = cwd
    return json.dumps(body)


def _env(*, project_dir=None):
    env = dict(os.environ)
    if project_dir is None:
        env.pop("CLAUDE_PROJECT_DIR", None)
    else:
        env["CLAUDE_PROJECT_DIR"] = str(project_dir)
    return env


def _run(payload_text, *, project_dir):
    return run_guard_case("mcp_guard.py", payload_text, env=_env(project_dir=project_dir))


def test_tool_matching_an_allowed_pattern_is_allowed(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_run(project, phase="restricted-phase")
    session.bind(project, "sess-allowed", run_state.run)

    result = _run(_payload("sess-allowed", tool_name="mcp__github__create_issue"), project_dir=project)

    assert result.returncode == 0, result.stderr
    assert "matches an allowed pattern" in result.stdout
    assert "restricted-phase" in result.stdout


def test_tool_not_matching_any_pattern_is_blocked_naming_tool_phase_and_patterns(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_run(project, phase="restricted-phase")
    session.bind(project, "sess-forbidden", run_state.run)

    result = _run(_payload("sess-forbidden", tool_name="mcp__slack__post"), project_dir=project)

    assert result.returncode == 2
    assert "'mcp__slack__post' is not allowed" in result.stderr
    assert "restricted-phase" in result.stderr
    assert "mcp__github__*" in result.stderr


def test_broken_input_fails_closed_with_exit_two():
    broken_inputs = ["", "not json", '{"tool_name": 5}']

    for stdin_text in broken_inputs:
        result = run_guard_case("mcp_guard.py", stdin_text, env=_env())

        assert result.returncode == 2, f"stdin={stdin_text!r} did not fail closed"
        assert "failed closed" in result.stderr


def test_no_bound_run_is_unrestricted(tmp_path):
    project = _bare_project(tmp_path)

    result = _run(_payload("sess-unbound", tool_name="mcp__anything__whatever"), project_dir=project)

    assert result.returncode == 0, result.stderr
    assert "no run is bound" in result.stdout


def test_undeclared_mcp_tools_is_unrestricted(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_run(project, phase="unrestricted-phase")
    session.bind(project, "sess-unrestricted", run_state.run)

    result = _run(_payload("sess-unrestricted", tool_name="mcp__anything__whatever"), project_dir=project)

    assert result.returncode == 0, result.stderr
    assert "no mcp_tools restriction" in result.stdout


def test_empty_mcp_tools_list_denies_every_mcp_tool(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_run(project, phase="no-mcp-tools-phase")
    session.bind(project, "sess-empty", run_state.run)

    result = _run(_payload("sess-empty", tool_name="mcp__github__create_issue"), project_dir=project)

    assert result.returncode == 2
    assert "is not allowed" in result.stderr


def test_playbook_override_beats_the_manifests_mcp_tools(tmp_path):
    """override-phase's manifest declares mcp_tools: [mcp__github__*],
    but the playbook's phase entry overrides it to [mcp__slack__*] --
    see PLAYBOOK_MD. The guard must enforce the effective (overridden)
    value, not the manifest's own.
    """
    project = _new_project(tmp_path)
    run_state = _start_run(project, phase="override-phase")
    session.bind(project, "sess-override", run_state.run)

    denied = _run(_payload("sess-override", tool_name="mcp__github__create_issue"), project_dir=project)
    assert denied.returncode == 2
    assert "'mcp__github__create_issue' is not allowed" in denied.stderr

    session.bind(project, "sess-override-2", run_state.run)
    allowed = _run(_payload("sess-override-2", tool_name="mcp__slack__post"), project_dir=project)
    assert allowed.returncode == 0, allowed.stderr


def test_non_mcp_tool_call_is_allowed_explicitly(tmp_path):
    project = _bare_project(tmp_path)

    result = _run(
        _payload("sess-non-mcp-tool", tool_name="Bash", tool_input={"command": "echo hi"}),
        project_dir=project,
    )

    assert result.returncode == 0, result.stderr
    assert "not an MCP tool call" in result.stdout


def test_hand_edited_run_file_blocks_via_the_tamper_check(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_run(project, phase="restricted-phase")
    session.bind(project, "sess-tampered", run_state.run)

    run_path = project / ".ccpr-state" / "runs" / f"{run_state.run}.md"
    tampered = run_path.read_text(encoding="utf-8").replace("gate_passed: false", "gate_passed: true")
    run_path.write_text(tampered, encoding="utf-8")

    result = _run(_payload("sess-tampered", tool_name="mcp__github__create_issue"), project_dir=project)

    assert result.returncode == 2
    assert "failed closed" in result.stderr
    assert "RunTamperedError" in result.stderr


def test_unsafe_session_id_blocks(tmp_path):
    project = _bare_project(tmp_path)

    result = _run(_payload("../unsafe/id", tool_name="mcp__github__create_issue"), project_dir=project)

    assert result.returncode == 2
    assert "unsafe session_id" in result.stderr
