"""A guard that blocks because `ccpr.config.yml` is present but invalid must say
so: name the file and the validation error, not just "recipe could not be
resolved". An absent config stays a plain "no config" (not an error).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _engine_test_helpers import init_repo  # noqa: E402

import pytest  # noqa: E402

from ccpr.engine import runs, session  # noqa: E402
from ccpr.hooks import mcp, team  # noqa: E402
from ccpr.resolver import resolve  # noqa: E402
from ccpr.schema.check import CONFIG_FILENAME  # noqa: E402
from ccpr.schema.config import ProjectConfig, WorkItemsConfig  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent

RECIPE_MD = """---
id: shared-recipe
version: 1
title: Shared Recipe
summary: a recipe that only exists through the config's recipe_sources.
work_item:
  mode: none
phases:
  - use: shared-phase
---
Fixture recipe.
"""

PHASE_MD = """---
id: shared-phase
title: Shared Phase
tags: []
team: [debugger]
inputs: []
outputs: []
steps: []
exit:
  - type: manual
    check: done
---
Fixture phase.
"""

INVALID_CONFIG = "version: 1\nbogus_field: true\n"


def _project_with_a_run_from_a_shared_recipe_source(tmp_path):
    project = init_repo(tmp_path / "project")
    shared = project / "shared"
    (shared / "recipes").mkdir(parents=True)
    (shared / "phases" / "shared-phase").mkdir(parents=True)
    (shared / "recipes" / "shared-recipe.md").write_text(RECIPE_MD, encoding="utf-8")
    (shared / "phases" / "shared-phase" / "manifest.md").write_text(PHASE_MD, encoding="utf-8")

    config = ProjectConfig(
        version=1,
        work_items=WorkItemsConfig(provider="files"),
        companion_level="phase",
        recipe_sources=["shared"],
        commands={"tests": "true"},
    )
    resolution = resolve(REPO_ROOT, project_root=project, config=config)
    assert resolution.errors == [], resolution.errors
    run_state = runs.start(resolution, "shared-recipe", project, REPO_ROOT)
    session.bind(project, "sess-invalid-config", run_state.run)
    return project


def _payload(project, tool_name, tool_input):
    return {
        "session_id": "sess-invalid-config",
        "hook_event_name": "PreToolUse",
        "tool_name": tool_name,
        "tool_input": tool_input,
        "cwd": str(project),
    }


GUARDS = [
    pytest.param(team.decide, "Agent", {"subagent_type": "debugger"}, id="team"),
    pytest.param(mcp.decide, "mcp__srv__tool", {}, id="mcp"),
]


@pytest.mark.parametrize(("decide", "tool_name", "tool_input"), GUARDS)
def test_guard_blocks_naming_the_invalid_config_and_its_error(tmp_path, decide, tool_name, tool_input):
    project = _project_with_a_run_from_a_shared_recipe_source(tmp_path)
    (project / CONFIG_FILENAME).write_text(INVALID_CONFIG, encoding="utf-8")

    result = decide(_payload(project, tool_name, tool_input), ccpr_root=REPO_ROOT, env={})

    assert not result.allowed
    assert CONFIG_FILENAME in result.reason
    assert "bogus_field" in result.reason


@pytest.mark.parametrize(("decide", "tool_name", "tool_input"), GUARDS)
def test_guard_without_any_config_blocks_without_blaming_a_config_file(tmp_path, decide, tool_name, tool_input):
    project = _project_with_a_run_from_a_shared_recipe_source(tmp_path)

    result = decide(_payload(project, tool_name, tool_input), ccpr_root=REPO_ROOT, env={})

    assert not result.allowed
    assert "could not be resolved" in result.reason
    assert CONFIG_FILENAME not in result.reason
