"""Entry-script-level tests for hooks/team_guard.py.

Runs the real entry script as a subprocess (see tests/hooks/helpers.py)
against real temp git projects, wired the same way `ccpr init` wires a
consuming project: `.ccpr-local/recipes/` + `.ccpr-local/phases/`
fixture files, a run started via `ccpr.engine.runs.start()`, and a
session bound to it via `ccpr.engine.session.bind()`. `ccpr_root` (the
directory containing `hooks/`) is always this repo's own checkout --
that's what `hooks/team_guard.py`'s own on-disk location resolves to,
the same way `hooks/example_guard.py` does -- so every fixture
recipe/phase below references real shipped agent names
(`agents/*.md`), not fixture-only ones.

See tests/test_hook_team.py for the pure `allowed_agents()`/`decide()`
matrix, exercised directly (no subprocess) for speed; this module only
needs to prove the entry script wires that logic to stdin/exit codes
correctly, plus the read-only and timing properties that only make
sense against a real subprocess.
"""

import hashlib
import json
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helpers import run_guard_case  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from _engine_test_helpers import init_repo  # noqa: E402

from ccpr.engine import runs, session  # noqa: E402
from ccpr.resolver import resolve  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

GUARD_COVERAGE = {
    "entry_script": "team_guard.py",
    "cases": {"allowed", "forbidden", "broken_input"},
}

RECIPE_MD = """---
id: guard-test
version: 1
title: Guard Test
summary: fixture recipe for the team guard's entry-script tests.
work_item:
  mode: none
phases:
  - use: impl-phase
---
Fixture recipe.
"""

PHASE_MANIFEST_MD = """---
id: impl-phase
title: Impl Phase
tags: []
team:
  - debugger
  - senior-developer
gate_by: code-reviewer
inputs: []
outputs: []
steps: []
exit:
  - type: review
    by: qa-tester
    check: "exit review"
---
Fixture phase.
"""

DOD_RECIPE_MD = """---
id: guard-test-dod
version: 1
title: Guard Test Dod
summary: fixture recipe with a definition-of-done review criterion.
work_item:
  mode: none
phases:
  - use: impl-phase
dod:
  - type: review
    by: security-master
    check: "dod review"
---
Fixture recipe with a DoD judge.
"""


def _write_fixture_recipes(project_root, *, include_dod=False):
    local = project_root / ".ccpr-local"
    (local / "recipes").mkdir(parents=True, exist_ok=True)
    (local / "phases" / "impl-phase").mkdir(parents=True, exist_ok=True)

    (local / "recipes" / "guard-test.md").write_text(RECIPE_MD, encoding="utf-8")
    (local / "phases" / "impl-phase" / "manifest.md").write_text(PHASE_MANIFEST_MD, encoding="utf-8")
    if include_dod:
        (local / "recipes" / "guard-test-dod.md").write_text(DOD_RECIPE_MD, encoding="utf-8")


def _new_project(tmp_path, name="project", *, include_dod=False):
    project = tmp_path / name
    init_repo(project)
    _write_fixture_recipes(project, include_dod=include_dod)
    return project


def _bare_project(tmp_path, name="project"):
    """A real git project with no fixture recipes -- for cases that
    never get as far as resolving one (no bound run, broken input,
    unsafe session id, ...).
    """
    project = tmp_path / name
    init_repo(project)
    return project


def _start_run(project_root, recipe_id="guard-test", *, gate_passed=False):
    resolution = resolve(REPO_ROOT, project_root=project_root, config=None)
    assert resolution.errors == [], resolution.errors
    run_state = runs.start(resolution, recipe_id, project_root, REPO_ROOT)
    if gate_passed:
        run_state = runs.update(project_root, run_state.run, "test", gate_passed=True)
    return run_state


def _payload(session_id, *, tool_name="Agent", cwd=None, tool_input=None, subagent_type=None):
    if tool_input is None:
        tool_input = {"subagent_type": subagent_type} if subagent_type is not None else {}
    body = {
        "session_id": session_id,
        "hook_event_name": "PreToolUse",
        "tool_name": tool_name,
        "tool_input": tool_input,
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
    return run_guard_case("team_guard.py", payload_text, env=_env(project_dir=project_dir))


def test_agent_in_the_effective_team_is_allowed(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_run(project)
    session.bind(project, "sess-allowed", run_state.run)

    result = _run(_payload("sess-allowed", subagent_type="debugger"), project_dir=project)

    assert result.returncode == 0, result.stderr
    assert "'debugger' is allowed" in result.stdout
    assert "impl-phase" in result.stdout


def test_agent_outside_the_allowed_set_is_blocked_naming_agent_allowed_set_and_phase(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_run(project)
    session.bind(project, "sess-forbidden", run_state.run)

    result = _run(_payload("sess-forbidden", subagent_type="pentester"), project_dir=project)

    assert result.returncode == 2
    assert "'pentester' is not allowed" in result.stderr
    assert "impl-phase" in result.stderr
    # The allowed set is named explicitly, e.g. containing the phase's
    # real team/judge members -- not just "blocked".
    assert "debugger" in result.stderr
    assert "code-reviewer" in result.stderr


def test_broken_input_fails_closed_with_exit_two():
    broken_inputs = ["", "not json", '{"tool_name": 5}']

    for stdin_text in broken_inputs:
        result = run_guard_case("team_guard.py", stdin_text, env=_env())

        assert result.returncode == 2, f"stdin={stdin_text!r} did not fail closed"
        assert "failed closed" in result.stderr


def test_core_pack_is_allowed_even_with_no_bound_run(tmp_path):
    project = _bare_project(tmp_path)

    result = _run(_payload("sess-unbound", subagent_type="wingman"), project_dir=project)

    assert result.returncode == 0, result.stderr
    assert "'wingman' is in the core pack" in result.stdout


@pytest.mark.parametrize("subagent_type", ["Explore", "claude-code-guide"])
def test_builtin_core_addition_is_allowed_with_no_bound_run(tmp_path, subagent_type):
    """Explore and claude-code-guide (IC-20) are read-only Claude Code
    built-ins joining the core pack alongside project-guide/wingman --
    see ccpr.hooks.team's module docstring for the verified exact
    subagent_type strings. Allowed even with no run bound, same as any
    other core-pack member.
    """
    project = _bare_project(tmp_path)

    result = _run(_payload(f"sess-unbound-{subagent_type}", subagent_type=subagent_type), project_dir=project)

    assert result.returncode == 0, result.stderr
    assert f"{subagent_type!r} is in the core pack" in result.stdout


@pytest.mark.parametrize("subagent_type", ["Explore", "claude-code-guide"])
def test_builtin_core_addition_is_allowed_with_a_bound_run(tmp_path, subagent_type):
    project = _new_project(tmp_path)
    run_state = _start_run(project)
    session.bind(project, f"sess-bound-{subagent_type}", run_state.run)

    result = _run(_payload(f"sess-bound-{subagent_type}", subagent_type=subagent_type), project_dir=project)

    assert result.returncode == 0, result.stderr
    assert f"{subagent_type!r} is allowed" in result.stdout


def test_general_purpose_builtin_is_still_blocked(tmp_path):
    project = _bare_project(tmp_path)

    result = _run(_payload("sess-general-purpose", subagent_type="general-purpose"), project_dir=project)

    assert result.returncode == 2
    assert "'general-purpose' is not allowed" in result.stderr


def test_no_bound_run_blocks_a_non_core_agent_and_says_to_start_or_select_a_run(tmp_path):
    project = _bare_project(tmp_path)

    result = _run(_payload("sess-unbound-2", subagent_type="debugger"), project_dir=project)

    assert result.returncode == 2
    assert "no run is bound" in result.stderr
    assert "start or select a run first" in result.stderr


def test_gate_by_judge_is_allowed_even_when_not_on_the_team(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_run(project)
    session.bind(project, "sess-gate-judge", run_state.run)

    result = _run(_payload("sess-gate-judge", subagent_type="code-reviewer"), project_dir=project)

    assert result.returncode == 0, result.stderr
    assert "'code-reviewer' is allowed" in result.stdout


def test_review_exit_criterion_judge_is_allowed_even_when_not_on_the_team(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_run(project)
    session.bind(project, "sess-exit-judge", run_state.run)

    result = _run(_payload("sess-exit-judge", subagent_type="qa-tester"), project_dir=project)

    assert result.returncode == 0, result.stderr
    assert "'qa-tester' is allowed" in result.stdout


def test_dod_judge_is_blocked_before_the_dod_is_due(tmp_path):
    project = _new_project(tmp_path, include_dod=True)
    run_state = _start_run(project, recipe_id="guard-test-dod", gate_passed=False)
    session.bind(project, "sess-dod-not-due", run_state.run)

    result = _run(_payload("sess-dod-not-due", subagent_type="security-master"), project_dir=project)

    assert result.returncode == 2
    assert "'security-master' is not allowed" in result.stderr


def test_dod_judge_is_allowed_once_the_dod_is_due(tmp_path):
    project = _new_project(tmp_path, include_dod=True)
    run_state = _start_run(project, recipe_id="guard-test-dod", gate_passed=True)
    session.bind(project, "sess-dod-due", run_state.run)

    result = _run(_payload("sess-dod-due", subagent_type="security-master"), project_dir=project)

    assert result.returncode == 0, result.stderr
    assert "'security-master' is allowed" in result.stdout


def test_corrupt_run_file_blocks(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_run(project)
    session.bind(project, "sess-corrupt", run_state.run)

    run_path = project / ".ccpr-state" / "runs" / f"{run_state.run}.md"
    run_path.write_text("not a valid run file at all", encoding="utf-8")

    result = _run(_payload("sess-corrupt", subagent_type="debugger"), project_dir=project)

    assert result.returncode == 2
    assert "could not be loaded" in result.stderr


def test_hand_edited_run_file_blocks_via_the_tamper_check(tmp_path):
    """A run file that parses as valid frontmatter but whose content
    doesn't match this engine's own recorded write (nor the last
    git-committed version) is exactly the forged-run-file attack IC-22
    closes: an agent with ordinary filesystem-write access hand-editing
    `phase`/`gate_passed` to widen its own allowed set. `team.py` never
    catches `ccpr.engine.integrity.RunTamperedError` specially -- the
    harness's own catch-all already fails closed on any exception
    `decide()` raises (see hooks/team_guard.py's module docstring), so
    this only needs to prove that actually happens end to end.
    """
    project = _new_project(tmp_path)
    run_state = _start_run(project)
    session.bind(project, "sess-tampered", run_state.run)

    run_path = project / ".ccpr-state" / "runs" / f"{run_state.run}.md"
    tampered = run_path.read_text(encoding="utf-8").replace("gate_passed: false", "gate_passed: true")
    run_path.write_text(tampered, encoding="utf-8")

    result = _run(_payload("sess-tampered", subagent_type="pentester"), project_dir=project)

    assert result.returncode == 2
    assert "failed closed" in result.stderr
    assert "RunTamperedError" in result.stderr


def test_unsafe_session_id_blocks(tmp_path):
    project = _bare_project(tmp_path)

    result = _run(_payload("../unsafe/id", subagent_type="debugger"), project_dir=project)

    assert result.returncode == 2
    assert "unsafe session_id" in result.stderr


def test_missing_subagent_type_blocks(tmp_path):
    project = _bare_project(tmp_path)

    result = _run(_payload("sess-no-subagent-type", tool_input={}), project_dir=project)

    assert result.returncode == 2
    assert "subagent_type" in result.stderr


def test_non_agent_tool_call_is_allowed_explicitly(tmp_path):
    project = _bare_project(tmp_path)

    result = _run(
        _payload("sess-non-agent-tool", tool_name="Bash", tool_input={"command": "echo hi"}),
        project_dir=project,
    )

    assert result.returncode == 0, result.stderr
    assert "not a subagent-launch call" in result.stdout


def test_task_tool_call_without_subagent_type_is_allowed_as_not_a_subagent_launch(tmp_path):
    """`Task` is registered on this guard's matcher alongside `Agent`
    (see hooks/registry.yml) because it isn't confirmed unreachable
    for a subagent launch -- but per the docs it's documented as a
    separate, background-task-management tool, whose payload may
    legitimately carry no `subagent_type` at all. Such a call must be
    allowed through untouched, the same as any other non-subagent tool
    (see test_non_agent_tool_call_is_allowed_explicitly) -- not blocked
    as "missing subagent_type", which would make this guard collaterally
    deny ordinary Task usage project-wide.
    """
    project = _bare_project(tmp_path)

    result = _run(
        _payload("sess-task-no-subagent-type", tool_name="Task", tool_input={"task": "do something"}),
        project_dir=project,
    )

    assert result.returncode == 0, result.stderr
    assert "not a subagent launch" in result.stdout


def test_task_tool_call_with_subagent_type_is_gated_like_an_agent_call(tmp_path):
    """If a `Task` call ever *does* carry `subagent_type`, treat it as
    a genuine subagent launch and apply the same allowed-set logic --
    covers the one scenario under which `Task` is meant to be gated at
    all.
    """
    project = _new_project(tmp_path)
    run_state = _start_run(project)
    session.bind(project, "sess-task-with-subagent-type", run_state.run)

    result = _run(
        _payload("sess-task-with-subagent-type", tool_name="Task", subagent_type="pentester"),
        project_dir=project,
    )

    assert result.returncode == 2
    assert "'pentester' is not allowed" in result.stderr


def test_guard_never_writes_to_the_project_tree(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_run(project)
    session.bind(project, "sess-read-only", run_state.run)

    before = _tree_snapshot(project)

    result = _run(_payload("sess-read-only", subagent_type="debugger"), project_dir=project)
    assert result.returncode == 0, result.stderr

    after = _tree_snapshot(project)
    assert before == after


def _tree_snapshot(root):
    """`{relative_path: (size, mtime_ns, content_hash)}` for every file
    under `root`, including `.git` -- a guard that touched the index,
    a ref, or any tracked/untracked file would show up here.
    """
    snapshot = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            data = path.read_bytes()
            stat = path.stat()
            rel = str(path.relative_to(root))
            snapshot[rel] = (stat.st_size, stat.st_mtime_ns, hashlib.sha256(data).hexdigest())
    return snapshot


def test_guard_call_is_well_within_the_harness_deadline(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_run(project)
    session.bind(project, "sess-timing", run_state.run)

    start = time.monotonic()
    result = _run(_payload("sess-timing", subagent_type="debugger"), project_dir=project)
    elapsed = time.monotonic() - start

    assert result.returncode == 0, result.stderr
    # DEFAULT_DEADLINE_SECONDS is 10s; a guard that resolves the whole
    # recipe tree on every call should stay far below that against a
    # realistic (single-recipe) fixture. No hard assertion beyond
    # "comfortably inside the deadline" -- the real number is reported
    # back, not pinned, since CI/dev-box noise makes a tight bound
    # flaky.
    assert elapsed < 5.0, f"team_guard.py took {elapsed:.3f}s, uncomfortably close to the 10s deadline"


def test_interrupted_close_blocks_with_the_recovery_hint_instead_of_reading_as_unbound(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_run(project)
    session.bind(project, "sess-interrupted", run_state.run)
    run_path = project / ".ccpr-state" / "runs" / f"{run_state.run}.md"
    run_path.rename(run_path.with_name(run_path.name + ".closing.tmp"))

    result = _run(_payload("sess-interrupted", subagent_type="project-guide"), project_dir=project)

    assert result.returncode == 2
    assert "close was interrupted" in result.stderr
