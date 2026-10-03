"""Hard mode of the hooks inside an unattended sprint session (`CCPR_UNATTENDED=1`,
set by `ccpr sprint run` for the sessions it starts; the Bash tool cannot change
the environment of the hook processes): no human can answer an `ask`, so every
human-only action is a plain denial, the main session loses the files only a human
should edit, and an item can only be set `open` or `in-progress` by hand (`done`
comes from `item accept`, `resolved` from `item resolve`, `ready` from a human).
Without the variable nothing changes. Everything goes through the real guard.
"""

from pathlib import Path

import pytest

from ccpr.hooks.state import decide

REPO_ROOT = Path(__file__).resolve().parent.parent
HARD = {"CCPR_UNATTENDED": "1"}


def _decide(project, tool, tool_input, *, env_extra=None, agent_type=None):
    payload = {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input}
    if agent_type is not None:
        payload.update(agent_id="a-1", agent_type=agent_type)
    env = {"CLAUDE_PROJECT_DIR": str(project), **(env_extra or {})}
    return decide(payload, ccpr_root=REPO_ROOT, env=env)


def _bash(project, command, **kwargs):
    return _decide(project, "Bash", {"command": command}, **kwargs)


@pytest.mark.parametrize(
    "path", ["ccpr.config.yml", ".claude/settings.json", ".claude/settings.local.json", ".claude/rules/c.md", ".ccpr-local/n.md"]
)
@pytest.mark.parametrize("tool", ["Write", "Edit"])
def test_the_main_session_may_write_these_files_unless_the_session_is_unattended(tmp_path, tool, path):
    assert _decide(tmp_path, tool, {"file_path": path}).allowed
    assert not _decide(tmp_path, tool, {"file_path": path}, env_extra=HARD).allowed


def test_an_unattended_main_session_may_not_name_those_files_in_bash_either(tmp_path):
    for command in ("echo x >> .ccpr-local/n.md", "sed -i s/a/b/ ccpr.config.yml", "cat .claude/rules/c.md"):
        assert _bash(tmp_path, command).allowed, command
        assert not _bash(tmp_path, command, env_extra=HARD).allowed, command


def test_the_rest_of_the_project_stays_writable_in_an_unattended_session(tmp_path):
    assert _decide(tmp_path, "Write", {"file_path": "docs/project/sprint.md"}, env_extra=HARD).allowed
    assert _bash(tmp_path, "git status", env_extra=HARD).allowed


@pytest.mark.parametrize(
    "command",
    ["ccpr decide d-1 abort", "ccpr runs abandon r-1 --reason x", "ccpr sprint run", ".ccpr/bin/ccpr 'sprint' run"],
)
def test_every_human_only_ask_is_a_plain_denial_in_an_unattended_session(tmp_path, command):
    asked = _bash(tmp_path, command)
    hard = _bash(tmp_path, command, env_extra=HARD)

    assert asked.asks_human and not asked.allowed
    assert not hard.allowed and not hard.asks_human
    assert "unattended" in hard.reason


@pytest.mark.parametrize("state", ["done", "resolved", "ready", "wont-do"])
def test_an_unattended_main_session_may_not_set_these_states_by_hand(tmp_path, state):
    for command in (f"ccpr item set wi-1 --state {state}", f"ccpr item add --title x --type task --priority low --state={state}", f"ccpr item set wi-1 --st '{state}'"):
        assert _bash(tmp_path, command).allowed, command
        result = _bash(tmp_path, command, env_extra=HARD)
        assert not result.allowed and state in result.reason, command


@pytest.mark.parametrize("state", ["open", "in-progress"])
def test_an_unattended_main_session_may_still_set_open_and_in_progress(tmp_path, state):
    assert _bash(tmp_path, f"ccpr item set wi-1 --state {state}", env_extra=HARD).allowed


def test_the_narrow_transitions_stay_available_to_an_unattended_main_session(tmp_path):
    for command in ("ccpr item resolve wi-1", "ccpr item accept wi-1", 'ccpr item reject wi-1 "no"', 'ccpr item ask wi-1 "q"', "ccpr sprint next-item", "ccpr step done build"):
        assert _bash(tmp_path, command, env_extra=HARD).allowed, command


def test_subagent_rules_are_the_same_with_and_without_the_variable(tmp_path):
    for command in ("ccpr item accept wi-1", "ccpr item set wi-1 --state done"):
        assert not _bash(tmp_path, command, agent_type="project-planner").allowed
        assert not _bash(tmp_path, command, agent_type="project-planner", env_extra=HARD).allowed
    assert _bash(tmp_path, 'ccpr item ask wi-1 "q"', agent_type="qa-tester", env_extra=HARD).allowed


def test_only_the_value_one_switches_hard_mode_on(tmp_path):
    for value in ("", "0", "true", "yes"):
        assert _decide(tmp_path, "Write", {"file_path": "ccpr.config.yml"}, env_extra={"CCPR_UNATTENDED": value}).allowed
