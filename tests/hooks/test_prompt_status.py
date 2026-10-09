"""Entry-script-level tests for hooks/context/prompt_status.py.

See tests/hooks/test_session_start.py's module docstring for the
overall approach -- this mirrors it for the UserPromptSubmit hook.
"""

from ccpr.paths import data_root
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from context_helpers import run_context_hook_case  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from _engine_test_helpers import init_repo  # noqa: E402

from ccpr.engine import runs, session  # noqa: E402
from ccpr.hooks.harness import DEFAULT_DEADLINE_SECONDS  # noqa: E402
from ccpr.resolver import resolve  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

CONTEXT_COVERAGE = {
    "entry_script": "prompt_status.py",
    "cases": {"normal", "degrades_gracefully"},
}

RECIPE_MD = """---
id: guard-test
version: 1
title: Guard Test
summary: fixture recipe for the prompt-status hook's entry-script tests.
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
    local = project / ".ccpr-local"
    (local / "recipes").mkdir(parents=True, exist_ok=True)
    (local / "phases" / "impl-phase").mkdir(parents=True, exist_ok=True)
    (local / "recipes" / "guard-test.md").write_text(RECIPE_MD, encoding="utf-8")
    (local / "phases" / "impl-phase" / "manifest.md").write_text(PHASE_MANIFEST_MD, encoding="utf-8")
    return project


def _payload(session_id, *, prompt="do the thing"):
    return json.dumps({"session_id": session_id, "hook_event_name": "UserPromptSubmit", "prompt": prompt})


def _env(*, project_dir=None):
    env = dict(os.environ)
    if project_dir is None:
        env.pop("CLAUDE_PROJECT_DIR", None)
    else:
        env["CLAUDE_PROJECT_DIR"] = str(project_dir)
    return env


def _run(payload_text, *, project_dir):
    return run_context_hook_case("prompt_status.py", payload_text, env=_env(project_dir=project_dir))


def test_normal_payload_shows_the_documented_status_line_format(tmp_path):
    project = _new_project(tmp_path)
    resolution = resolve(data_root(), project_root=project, config=None)
    run_state = runs.start(resolution, "guard-test", project, REPO_ROOT)
    session.bind(project, "sess-bound", run_state.run)

    result = _run(_payload("sess-bound"), project_dir=project)

    assert result.returncode == 0, result.stderr
    line = result.stdout.strip()
    assert line.startswith("[ccpr] guard-test")
    assert "impl-phase" in line
    assert "next:" in line
    assert "team:" in line


def test_no_run_bound_and_none_open_prints_nothing(tmp_path):
    project = _new_project(tmp_path)

    result = _run(_payload("sess-empty"), project_dir=project)

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""


def test_broken_json_stdin_degrades_gracefully_and_exits_zero(tmp_path):
    project = _new_project(tmp_path)

    result = run_context_hook_case("prompt_status.py", "not json", env=_env(project_dir=project))

    assert result.returncode == 0, result.stderr
    assert "unavailable" in result.stdout
    assert result.stderr == ""


def test_missing_session_id_degrades_gracefully_and_exits_zero(tmp_path):
    project = _new_project(tmp_path)

    result = run_context_hook_case(
        "prompt_status.py", json.dumps({"hook_event_name": "UserPromptSubmit"}), env=_env(project_dir=project)
    )

    assert result.returncode == 0, result.stderr
    assert "unavailable" in result.stdout


def test_hook_call_is_well_within_the_deadline(tmp_path):
    project = _new_project(tmp_path)
    resolution = resolve(data_root(), project_root=project, config=None)
    run_state = runs.start(resolution, "guard-test", project, REPO_ROOT)
    session.bind(project, "sess-timing", run_state.run)

    start = time.monotonic()
    result = _run(_payload("sess-timing"), project_dir=project)
    elapsed = time.monotonic() - start

    assert result.returncode == 0, result.stderr
    assert elapsed < DEFAULT_DEADLINE_SECONDS / 2, (
        f"prompt_status.py took {elapsed:.3f}s, uncomfortably close to the {DEFAULT_DEADLINE_SECONDS}s deadline"
    )
