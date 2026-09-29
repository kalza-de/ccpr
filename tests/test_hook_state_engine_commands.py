"""State guard, Bash rule for engine commands: a subagent never triggers a run
transition; the main session does, but a human-only action asks the human.
Rationale: docs/adr/0001-write-protection-layers.md.
"""

from pathlib import Path

import pytest

from ccpr.cli import ENGINE_COMMANDS
from ccpr.hooks import engine_commands
from ccpr.hooks.state import decide

REPO_ROOT = Path(__file__).resolve().parent.parent


def _bash(command, *, agent_type=None):
    body = {
        "session_id": "sess-1",
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": command},
    }
    if agent_type is not None:
        body["agent_id"] = "agent-1"
        body["agent_type"] = agent_type
    return body


def _decide(command, *, agent_type=None, project_root="/nonexistent-project"):
    return decide(
        _bash(command, agent_type=agent_type), ccpr_root=REPO_ROOT, env={"CLAUDE_PROJECT_DIR": str(project_root)}
    )


TRANSITIONS = [
    "ccpr gate",
    "ccpr gate --json",
    "ccpr gate --judge 'exit[0]=pass:ok'",
    "ccpr step done s1",
    "ccpr outcome retry",
    "ccpr decide gate-1 retry",
    "ccpr runs start bugfix",
    "ccpr runs select run-1",
    "ccpr inbox mark-seen",
]

READ_ONLY = [
    "ccpr status",
    "ccpr status --json",
    "ccpr next --json",
    "ccpr roadmap",
    "ccpr runs",
    "ccpr runs --json",
    "ccpr inbox",
    "ccpr inbox --all",
    "ccpr check",
    "ccpr config show",
    "ccpr item list",
    "ccpr --version",
    "echo gate is a word",
    "git status && ls",
]


@pytest.mark.parametrize("command", TRANSITIONS)
def test_a_subagent_may_not_run_an_engine_transition(command):
    result = _decide(command, agent_type="senior-developer")

    assert not result.allowed
    assert not result.asks_human
    assert "main session" in result.reason


@pytest.mark.parametrize("command", READ_ONLY)
def test_a_subagent_may_run_read_only_engine_commands(command):
    result = _decide(command, agent_type="senior-developer")

    assert result.allowed, result.reason


@pytest.mark.parametrize(
    "command",
    [
        ".ccpr/bin/ccpr gate --judge 'dod[1]=pass:x'",
        "cd repo && ccpr step done s1",
        "ls; ccpr outcome retry",
        "true | ccpr decide d1 abort",
        "false || ccpr runs start bugfix",
        "sh -c 'ccpr gate'",
        "(ccpr gate)",
        "echo `ccpr gate`",
        "CCPR GATE",
        "ccpr   inbox\tmark-seen",
        "ccpr \\\ngate",
    ],
)
def test_a_subagent_transition_is_caught_behind_wrappers_and_separators(command):
    result = _decide(command, agent_type="debugger")

    assert not result.allowed
    assert "main session" in result.reason


def test_a_planning_agent_is_denied_transitions_too():
    result = _decide("ccpr gate", agent_type="project-planner")

    assert not result.allowed


def test_a_planning_agent_may_still_mutate_work_items():
    result = _decide("ccpr item add --title x --type task --priority low", agent_type="project-planner")

    assert result.allowed


def test_every_engine_command_is_classified():
    groups = [
        engine_commands.TRANSITION_COMMANDS,
        set(engine_commands.TRANSITION_SUBCOMMANDS),
        engine_commands.READ_ONLY_COMMANDS,
        engine_commands.WORK_ITEM_COMMANDS,
    ]

    assert set().union(*groups) == set(ENGINE_COMMANDS)
    assert sum(len(g) for g in groups) == len(ENGINE_COMMANDS)
