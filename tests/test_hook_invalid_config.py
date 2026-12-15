"""A guard that blocks because `ccpr.config.yml` is present but invalid must say
so: name the file and the validation error, not just "recipe could not be
resolved". An absent config stays a plain "no config" (not an error).
"""

from ccpr.paths import data_root
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _engine_test_helpers import git, init_repo  # noqa: E402

import pytest  # noqa: E402

from ccpr.engine import runs, session  # noqa: E402
from ccpr.hooks import team  # noqa: E402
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
INVALID_DATE_CONFIG = "version: 1\nextra: 2026-13-45\n"
DEEP_NESTING_CONFIG = "version: 1\nextra: " + "[" * 1000 + "]" * 1000 + "\n"

INVALID_CONFIGS = [
    pytest.param(INVALID_CONFIG, "bogus_field", id="unknown-field"),
    pytest.param(INVALID_DATE_CONFIG, "invalid YAML: month must be in 1..12", id="invalid-date"),
    pytest.param(DEEP_NESTING_CONFIG, "invalid YAML: maximum recursion depth exceeded", id="deep-nesting"),
]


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
    resolution = resolve(data_root(), project_root=project, config=config)
    assert resolution.errors == [], resolution.errors
    run_state = runs.start(resolution, "shared-recipe", project)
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
]


@pytest.mark.parametrize(("config_text", "expected_error"), INVALID_CONFIGS)
@pytest.mark.parametrize(("decide", "tool_name", "tool_input"), GUARDS)
def test_guard_blocks_naming_the_invalid_config_and_its_error(
    tmp_path, decide, tool_name, tool_input, config_text, expected_error
):
    project = _project_with_a_run_from_a_shared_recipe_source(tmp_path)
    (project / CONFIG_FILENAME).write_text(config_text, encoding="utf-8")

    result = decide(_payload(project, tool_name, tool_input), data_root=data_root(), env={})

    assert not result.allowed
    assert CONFIG_FILENAME in result.reason
    assert expected_error in result.reason


@pytest.mark.parametrize(("decide", "tool_name", "tool_input"), GUARDS)
def test_guard_without_any_config_blocks_without_blaming_a_config_file(tmp_path, decide, tool_name, tool_input):
    project = _project_with_a_run_from_a_shared_recipe_source(tmp_path)

    result = decide(_payload(project, tool_name, tool_input), data_root=data_root(), env={})

    assert not result.allowed
    assert "could not be resolved" in result.reason
    assert CONFIG_FILENAME not in result.reason


@pytest.mark.parametrize(("config_text", "expected_error"), INVALID_CONFIGS[1:])
def test_team_guard_over_a_packaged_recipe_blocks_every_agent_when_config_turns_invalid(
    tmp_path, config_text, expected_error
):
    project = init_repo(tmp_path / "project")
    git(project, "commit", "-q", "--allow-empty", "-m", "initial")  # the bugfix run builds in a worktree off a commit
    config = ProjectConfig(
        version=1,
        work_items=WorkItemsConfig(provider="files"),
        companion_level="phase",
        commands={"tests": "true"},
    )
    resolution = resolve(data_root(), project_root=project, config=config)
    assert resolution.errors == [], resolution.errors
    run_state = runs.start(resolution, "bugfix", project)
    session.bind(project, "sess-invalid-config", run_state.run)
    (project / CONFIG_FILENAME).write_text(config_text, encoding="utf-8")
    payload = lambda agent: _payload(project, "Agent", {"subagent_type": agent})  # noqa: E731

    in_team = team.decide(payload("debugger"), data_root=data_root(), env={})
    core_pack = team.decide(payload("project-guide"), data_root=data_root(), env={})

    for decision in (in_team, core_pack):
        assert not decision.allowed
        assert CONFIG_FILENAME in decision.reason
        assert expected_error in decision.reason
