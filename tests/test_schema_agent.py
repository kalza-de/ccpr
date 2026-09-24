"""Tests for the Claude Code subagent frontmatter schema.

Field inventory verified against the official Claude Code docs at
https://code.claude.com/docs/en/sub-agents.md (frontmatter reference
section) -- see the source-of-truth comment in ccpr.schema.agent.
"""

from ccpr.schema.agent import Agent, AgentHooks, HookCommand, HookMatcher
from ccpr.schema.loader import load_dataclass

VALID = {
    "name": "senior-developer",
    "description": "Implements features and bug fixes following TDD.",
}


def test_minimal_agent_loads_without_issues():
    instance, issues = load_dataclass(VALID, Agent)

    assert issues == []
    assert instance.name == "senior-developer"
    assert instance.tools is None


def test_tools_accepts_a_comma_separated_string():
    data = {**VALID, "tools": "Read, Write, Edit"}

    instance, issues = load_dataclass(data, Agent)

    assert issues == []
    assert instance.tools == "Read, Write, Edit"


def test_tools_accepts_a_yaml_list():
    data = {**VALID, "tools": ["Read", "Write", "Edit"]}

    instance, issues = load_dataclass(data, Agent)

    assert issues == []
    assert instance.tools == ["Read", "Write", "Edit"]


def test_permission_mode_rejects_unknown_value():
    data = {**VALID, "permissionMode": "godMode"}

    instance, issues = load_dataclass(data, Agent)

    assert instance is None
    assert any(i.field_path == "permissionMode" for i in issues)


def test_permission_mode_accepts_bypass_permissions():
    data = {**VALID, "permissionMode": "bypassPermissions"}

    instance, issues = load_dataclass(data, Agent)

    assert issues == []


def test_memory_accepts_documented_scopes():
    for scope in ("user", "project", "local"):
        instance, issues = load_dataclass({**VALID, "memory": scope}, Agent)
        assert issues == []
        assert instance.memory == scope


def test_memory_rejects_unknown_scope():
    data = {**VALID, "memory": "global"}

    instance, issues = load_dataclass(data, Agent)

    assert instance is None
    assert any(i.field_path == "memory" for i in issues)


def test_hooks_structure_loads():
    data = {
        **VALID,
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Bash|Edit|Write",
                    "hooks": [{"type": "command", "command": "./scripts/validate.sh"}],
                }
            ],
            "Stop": [{"hooks": [{"type": "command", "command": "./scripts/cleanup.sh"}]}],
        },
    }

    instance, issues = load_dataclass(data, Agent)

    assert issues == []
    assert instance.hooks == AgentHooks(
        PreToolUse=[
            HookMatcher(
                matcher="Bash|Edit|Write",
                hooks=[HookCommand(type="command", command="./scripts/validate.sh")],
            )
        ],
        Stop=[HookMatcher(matcher=None, hooks=[HookCommand(type="command", command="./scripts/cleanup.sh")])],
    )


def test_unknown_hook_command_type_is_rejected():
    data = {
        **VALID,
        "hooks": {"Stop": [{"hooks": [{"type": "script", "command": "x"}]}]},
    }

    instance, issues = load_dataclass(data, Agent)

    assert instance is None
    assert any("hooks" in i.field_path for i in issues)


def test_effort_and_isolation_and_color_are_optional_literals():
    data = {**VALID, "effort": "high", "isolation": "worktree", "color": "purple"}

    instance, issues = load_dataclass(data, Agent)

    assert issues == []
    assert instance.effort == "high"


def test_max_turns_rejects_bool():
    data = {**VALID, "maxTurns": True}

    instance, issues = load_dataclass(data, Agent)

    assert instance is None
    assert any(i.field_path == "maxTurns" for i in issues)
