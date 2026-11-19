"""Subprocess-level tests for `ccpr hook session-start`.

Runs `ccpr hook session-start` as a subprocess (see
tests/hooks/context_helpers.py) against real temp git projects, wired
the same way `ccpr init` wires a consuming project -- mirrors
tests/hooks/test_team_guard.py's fixture-building approach. See
tests/test_hook_context.py for the pure/direct-call coverage of the
underlying `ccpr.hooks.context` logic; this module only needs to
prove the hook command wires that logic to stdin/stdout/exit codes
correctly, always exit 0, and never write to the project tree.
"""

from ccpr.paths import data_root
import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from context_helpers import run_context_hook_case  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from _engine_test_helpers import init_repo  # noqa: E402

from ccpr.engine import runs, session  # noqa: E402
from ccpr.resolver import resolve  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

CONTEXT_COVERAGE = {
    "hook": "session-start",
    "cases": {"normal", "degrades_gracefully"},
}

RECIPE_MD = """---
id: guard-test
version: 1
title: Guard Test
summary: fixture recipe for the session-start hook's hook tests.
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
inputs: []
outputs: []
steps:
  - draft
exit:
  - type: manual
    check: "looks fine"
---
Fixture phase.
"""


def _new_project(tmp_path, name="project"):
    project = tmp_path / name
    init_repo(project)
    local = project / ".ccpr-custom"
    (local / "recipes").mkdir(parents=True, exist_ok=True)
    (local / "phases" / "impl-phase").mkdir(parents=True, exist_ok=True)
    (local / "recipes" / "guard-test.md").write_text(RECIPE_MD, encoding="utf-8")
    (local / "phases" / "impl-phase" / "manifest.md").write_text(PHASE_MANIFEST_MD, encoding="utf-8")
    return project


def _payload(session_id, *, source="startup"):
    return json.dumps({"session_id": session_id, "hook_event_name": "SessionStart", "source": source})


def _env(*, project_dir=None):
    env = dict(os.environ)
    if project_dir is None:
        env.pop("CLAUDE_PROJECT_DIR", None)
    else:
        env["CLAUDE_PROJECT_DIR"] = str(project_dir)
    return env


def _run(payload_text, *, project_dir):
    return run_context_hook_case("session-start", payload_text, env=_env(project_dir=project_dir))


def test_normal_payload_shows_the_orchestrator_brief_and_exits_zero(tmp_path):
    project = _new_project(tmp_path)

    result = _run(_payload("sess-1"), project_dir=project)

    assert result.returncode == 0, result.stderr
    context = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "orchestrator" in context.lower()


def test_normal_payload_shows_the_bound_run(tmp_path):
    project = _new_project(tmp_path)
    resolution = resolve(data_root(), project_root=project, config=None)
    run_state = runs.start(resolution, "guard-test", project)
    session.bind(project, "sess-bound", run_state.run)

    result = _run(_payload("sess-bound", source="resume"), project_dir=project)

    assert result.returncode == 0, result.stderr
    context = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
    assert run_state.run in context
    assert "impl-phase" in context


def test_broken_json_stdin_degrades_gracefully_and_exits_zero(tmp_path):
    project = _new_project(tmp_path)

    result = run_context_hook_case("session-start", "not json", env=_env(project_dir=project))

    assert result.returncode == 0, result.stderr
    obj = json.loads(result.stdout)
    assert "session_start unavailable" in obj["systemMessage"]
    assert result.stderr == ""


def test_missing_session_id_degrades_gracefully_and_exits_zero(tmp_path):
    project = _new_project(tmp_path)

    result = run_context_hook_case(
        "session-start", json.dumps({"hook_event_name": "SessionStart"}), env=_env(project_dir=project)
    )

    assert result.returncode == 0, result.stderr
    assert "session_start unavailable" in json.loads(result.stdout)["systemMessage"]


def test_hook_never_writes_to_the_working_tree(tmp_path):
    """The hook does have one legitimate write: `ccpr.engine.inbox.
    mark_seen()` records a last-seen marker under the git *common*
    dir (`.git/ccpr/inbox-last-seen`), deliberately local/never-
    committed state (see that module's docstring) -- not part of the
    project's working tree or its git history. `_tree_snapshot()`
    below excludes `.git` entirely so this test asserts the invariant
    that actually matters: no committed/committable file changes.
    """
    project = _new_project(tmp_path)
    resolution = resolve(data_root(), project_root=project, config=None)
    run_state = runs.start(resolution, "guard-test", project)
    session.bind(project, "sess-read-only", run_state.run)

    before = _tree_snapshot(project)
    result = _run(_payload("sess-read-only"), project_dir=project)
    after = _tree_snapshot(project)

    assert result.returncode == 0, result.stderr
    assert before == after


def _tree_snapshot(root):
    snapshot = {}
    for path in sorted(root.rglob("*")):
        if ".git" in path.relative_to(root).parts:
            continue
        if path.is_file():
            data = path.read_bytes()
            stat = path.stat()
            rel = str(path.relative_to(root))
            snapshot[rel] = (stat.st_size, stat.st_mtime_ns, hashlib.sha256(data).hexdigest())
    return snapshot
