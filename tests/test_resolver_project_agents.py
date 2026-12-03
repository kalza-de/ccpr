"""Own agents: `<project>/.ccpr-custom/agents/<name>.md` are loaded by the resolver
and may be named in a phase team, a recipe team override and as a step `agent`.
Judging stays with shipped agents. Each test works in a throwaway data root
(shipped agents dev, qa, reviewer) and a throwaway project.
"""

import shutil
from pathlib import Path

import pytest

from ccpr.resolver import resolve
from ccpr.schema.document import Issue

HAPPY_ROOT = Path(__file__).parent / "fixtures" / "resolver" / "happy"

AGENT_TEXT = "---\nname: {name}\ndescription: Own agent.\n{extra}---\nOwn agent prompt.\n"


@pytest.fixture
def data_root(tmp_path):
    root = tmp_path / "ccpr"
    shutil.copytree(HAPPY_ROOT, root)
    return root


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    (root / ".ccpr-custom").mkdir(parents=True)
    return root


def _write_agent(project, name, extra="", text=None):
    path = project / ".ccpr-custom" / "agents" / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text if text is not None else AGENT_TEXT.format(name=name, extra=extra), encoding="utf-8")
    return path


def _write_recipe_using(project, agent, *, gate_by=None, exit_by=None, dod_by=None, team_override=True):
    """A project phase `own` whose team and step name `agent`, and a recipe `own-recipe` using it."""
    phase_dir = project / ".ccpr-custom" / "phases" / "own"
    phase_dir.mkdir(parents=True, exist_ok=True)
    gate_line = f"gate_by: {gate_by}\n" if gate_by else ""
    exit_item = (
        f"  - type: review\n    by: {exit_by}\n    check: reviewed\n"
        if exit_by
        else '  - type: manual\n    check: "done"\n'
    )
    (phase_dir / "manifest.md").write_text(
        f"---\nid: own\ntitle: Own\ntags:\n  - build\nteam:\n  - {agent}\n{gate_line}inputs: []\noutputs: []\n"
        f"steps:\n  - work\nexit:\n{exit_item}---\n# Own\n",
        encoding="utf-8",
    )
    (phase_dir / "work.md").write_text(f"---\nid: work\nagent: {agent}\n---\nDo the work.\n", encoding="utf-8")
    team = f"    team:\n      - {agent}\n      - dev\n" if team_override else ""
    dod = f"dod:\n  - type: review\n    by: {dod_by}\n    check: reviewed\n" if dod_by else ""
    recipes = project / ".ccpr-custom" / "recipes"
    recipes.mkdir(parents=True, exist_ok=True)
    (recipes / "own-recipe.md").write_text(
        f"---\nid: own-recipe\nversion: 1\ntitle: Own\nsummary: Own recipe.\nwork_item:\n  mode: none\n"
        f"{dod}phases:\n  - use: own\n{team}---\n# Own recipe\n",
        encoding="utf-8",
    )


def _issues(resolution):
    return [(issue.file, issue.field, issue.reason) for issue in resolution.errors]


def test_project_agent_is_accepted_in_phase_team_recipe_team_override_and_step_agent(data_root, project):
    _write_agent(project, "mobile-dev")
    _write_recipe_using(project, "mobile-dev")

    resolution = resolve(data_root, project_root=project)

    assert resolution.errors == []
    entry = resolution.recipe("own-recipe").phases[0]
    assert entry.team == ["mobile-dev", "dev"]
    assert entry.manifest.team == ["mobile-dev"]
    assert [step.agent for step in entry.steps] == ["mobile-dev"]


def test_project_agent_is_unknown_without_the_file(data_root, project):
    _write_recipe_using(project, "mobile-dev")

    resolution = resolve(data_root, project_root=project)

    fields = {field for _file, field, reason in _issues(resolution) if "unknown agent 'mobile-dev'" in reason}
    assert fields == {"team[0]", "phases[0].team[0]", "agent"}


def test_schema_error_in_project_agent_file_is_reported_with_file_and_field(data_root, project):
    path = _write_agent(project, "mobile-dev", text="---\nname: mobile-dev\n---\nBody.\n")

    resolution = resolve(data_root, project_root=project)

    assert [(file, field) for file, field, _reason in _issues(resolution)] == [(str(path), "description")]


def _judge_reason_for(resolution, field):
    return [reason for _file, f, reason in _issues(resolution) if f == field]


def test_project_agent_as_gate_by_is_refused(data_root, project):
    _write_agent(project, "mobile-dev")
    _write_recipe_using(project, "dev", gate_by="mobile-dev", team_override=False)

    resolution = resolve(data_root, project_root=project)

    manifest = str(project / ".ccpr-custom" / "phases" / "own" / "manifest.md")
    assert [(file, field) for file, field, _ in _issues(resolution)] == [(manifest, "gate_by")]
    assert "project agent 'mobile-dev' cannot judge" in _judge_reason_for(resolution, "gate_by")[0]


def test_project_agent_as_exit_review_by_is_refused(data_root, project):
    _write_agent(project, "mobile-dev")
    _write_recipe_using(project, "dev", exit_by="mobile-dev", team_override=False)

    resolution = resolve(data_root, project_root=project)

    manifest = str(project / ".ccpr-custom" / "phases" / "own" / "manifest.md")
    assert [(file, field) for file, field, _ in _issues(resolution)] == [(manifest, "exit[0].by")]
    assert "project agent 'mobile-dev' cannot judge" in _judge_reason_for(resolution, "exit[0].by")[0]


def test_project_agent_as_dod_review_by_is_refused(data_root, project):
    _write_agent(project, "mobile-dev")
    _write_recipe_using(project, "dev", dod_by="mobile-dev", team_override=False)

    resolution = resolve(data_root, project_root=project)

    recipe = str(project / ".ccpr-custom" / "recipes" / "own-recipe.md")
    assert [(file, field) for file, field, _ in _issues(resolution)] == [(recipe, "dod[0].by")]
    assert "project agent 'mobile-dev' cannot judge" in _judge_reason_for(resolution, "dod[0].by")[0]


def test_unknown_judge_stays_an_unknown_agent_not_a_project_agent(data_root, project):
    _write_recipe_using(project, "dev", gate_by="ghost", team_override=False)

    resolution = resolve(data_root, project_root=project)

    assert _judge_reason_for(resolution, "gate_by") == ["unknown agent 'ghost'"]


def test_symlinked_project_agent_source_is_refused_and_not_usable(data_root, project, tmp_path):
    real = tmp_path / "elsewhere.md"
    real.write_text(AGENT_TEXT.format(name="mobile-dev", extra=""), encoding="utf-8")
    link = project / ".ccpr-custom" / "agents" / "mobile-dev.md"
    link.parent.mkdir(parents=True)
    link.symlink_to(real)
    _write_recipe_using(project, "mobile-dev")

    resolution = resolve(data_root, project_root=project)

    link_issues = [(f, field, reason) for f, field, reason in _issues(resolution) if f == str(link)]
    assert [(f, field) for f, field, _ in link_issues] == [(str(link), "<file>")]
    assert "symlink" in link_issues[0][2]
    assert any("unknown agent 'mobile-dev'" in reason for _f, _field, reason in _issues(resolution))


def _agent_issues(resolution, path):
    return [(field, reason) for file, field, reason in _issues(resolution) if file == str(path)]


def test_project_agent_named_like_a_shipped_agent_is_refused(data_root, project):
    path = _write_agent(project, "dev")

    resolution = resolve(data_root, project_root=project)

    [(field, reason)] = _agent_issues(resolution, path)
    assert field == "name"
    assert "'dev'" in reason and "shipped agent" in reason


def test_project_agent_named_orchestrator_is_refused(data_root, project):
    path = _write_agent(project, "orchestrator")

    resolution = resolve(data_root, project_root=project)

    [(field, reason)] = _agent_issues(resolution, path)
    assert field == "name"
    assert "'orchestrator' is reserved" in reason


@pytest.mark.parametrize("name", ["general-purpose", "claude", "statusline-setup", "claude-code-guide", "web-fetch"])
def test_project_agent_named_like_a_builtin_is_refused(data_root, project, name):
    path = _write_agent(project, name)

    resolution = resolve(data_root, project_root=project)

    [(field, reason)] = _agent_issues(resolution, path)
    assert field == "name"
    assert f"{name!r}" in reason and "Claude Code built-in" in reason


@pytest.mark.parametrize("name", ["Explore", "Plan"])
def test_builtin_names_with_capital_letters_are_refused_by_the_name_rule(data_root, project, name):
    path = _write_agent(project, name)

    resolution = resolve(data_root, project_root=project)

    [(field, reason)] = _agent_issues(resolution, path)
    assert field == "name"
    assert f"{name!r}" in reason and "lowercase letters, digits and single hyphens" in reason


@pytest.mark.parametrize("name", ["Mobile-Dev", "mobile_dev", "mobile--dev", "-mobile", "mobile-"])
def test_project_agent_name_must_be_a_kebab_case_id(data_root, project, name):
    path = _write_agent(project, name)

    resolution = resolve(data_root, project_root=project)

    [(field, reason)] = _agent_issues(resolution, path)
    assert field == "name"
    assert "lowercase letters, digits and single hyphens" in reason


def test_builtin_names_constant_holds_the_documented_list():
    from ccpr.schema.agent import CLAUDE_CODE_BUILTIN_AGENTS

    assert CLAUDE_CODE_BUILTIN_AGENTS == {
        "Explore",
        "Plan",
        "general-purpose",
        "claude",
        "statusline-setup",
        "claude-code-guide",
        "web-fetch",
    }


def test_project_agent_with_permission_mode_is_refused_naming_the_field(data_root, project):
    path = _write_agent(project, "mobile-dev", extra="permissionMode: bypassPermissions\n")

    resolution = resolve(data_root, project_root=project)

    [(field, reason)] = _agent_issues(resolution, path)
    assert field == "permissionMode"
    assert "not allowed in an own agent" in reason


def test_project_agent_with_hooks_is_refused_naming_the_field(data_root, project):
    hooks = "hooks:\n  Stop:\n    - hooks:\n        - type: command\n          command: echo done\n"
    path = _write_agent(project, "mobile-dev", extra=hooks)

    resolution = resolve(data_root, project_root=project)

    [(field, reason)] = _agent_issues(resolution, path)
    assert field == "hooks"
    assert "not allowed in an own agent" in reason


def test_project_agent_with_both_fields_gets_one_issue_per_field(data_root, project):
    extra = "permissionMode: plan\nhooks:\n  Stop:\n    - hooks:\n        - type: command\n          command: echo x\n"
    path = _write_agent(project, "mobile-dev", extra=extra)

    resolution = resolve(data_root, project_root=project)

    assert sorted(field for field, _reason in _agent_issues(resolution, path)) == ["hooks", "permissionMode"]


def test_project_agent_with_null_permission_mode_and_hooks_counts_as_absent(data_root, project):
    _write_agent(project, "mobile-dev", extra="permissionMode: null\nhooks: null\n")
    _write_recipe_using(project, "mobile-dev")

    resolution = resolve(data_root, project_root=project)

    assert resolution.errors == []


def test_project_agent_with_tools_model_and_mcp_servers_is_accepted(data_root, project):
    _write_agent(project, "mobile-dev", extra="tools: Read, Write\nmodel: haiku\nmcpServers:\n  - xcode\n")
    _write_recipe_using(project, "mobile-dev")

    resolution = resolve(data_root, project_root=project)

    assert resolution.errors == []


def test_project_agent_with_small_auto_compact_window_is_refused(data_root, project):
    path = _write_agent(project, "mobile-dev", extra="autoCompactWindow: 99999\n")

    resolution = resolve(data_root, project_root=project)

    assert Issue(str(path), "autoCompactWindow", "must be at least 100000, got 99999") in resolution.errors
    assert _agent_issues(resolution, path) == [("autoCompactWindow", "must be at least 100000, got 99999")]


def test_project_agent_with_valid_auto_compact_window_is_accepted(data_root, project):
    _write_agent(project, "mobile-dev", extra="autoCompactWindow: 100000\n")
    _write_recipe_using(project, "mobile-dev")

    resolution = resolve(data_root, project_root=project)

    assert resolution.errors == []


def test_project_agent_with_inline_mcp_servers_mapping_is_refused(data_root, project):
    path = _write_agent(project, "mobile-dev", extra="mcpServers:\n  xcode:\n    command: invented-cmd\n")

    resolution = resolve(data_root, project_root=project)

    assert [(file, field) for file, field, _reason in _issues(resolution)] == [(str(path), "mcpServers")]
