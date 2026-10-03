"""Who may run the narrow work-item commands, through the real state guard
(`ccpr.hooks.state.decide()`): a test of the command alone proves nothing about
which role may run it.

    ask      every role           resolve        senior-developer, main session
    accept / reject  main session only (the orchestrator carries out the acceptance verdict)
    `--state <anything but open>` on item add|set   main session only
"""

from pathlib import Path

import pytest

from ccpr.hooks.state import decide

REPO_ROOT = Path(__file__).resolve().parent.parent
MAIN = None
AGENTS = ("senior-developer", "qa-tester", "code-reviewer", "debugger", "project-planner", "konzeptor")


def _allowed(tmp_path, command, agent_type):
    body = {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}}
    if agent_type is not None:
        body.update(agent_id="agent-1", agent_type=agent_type)
    return decide(body, ccpr_root=REPO_ROOT, env={"CLAUDE_PROJECT_DIR": str(tmp_path)})


@pytest.mark.parametrize("agent_type", [MAIN, *AGENTS])
def test_every_role_may_ask(tmp_path, agent_type):
    assert _allowed(tmp_path, 'ccpr item ask wi-1 "Which table?"', agent_type).allowed


@pytest.mark.parametrize("agent_type", [MAIN, "senior-developer"])
def test_the_developer_and_the_main_session_may_resolve(tmp_path, agent_type):
    assert _allowed(tmp_path, "ccpr item resolve wi-1", agent_type).allowed


@pytest.mark.parametrize("agent_type", ["qa-tester", "code-reviewer", "debugger", "project-planner", "konzeptor"])
def test_other_roles_may_not_resolve(tmp_path, agent_type):
    result = _allowed(tmp_path, "ccpr item resolve wi-1", agent_type)

    assert not result.allowed
    assert "senior-developer" in result.reason


@pytest.mark.parametrize("verb", ["accept wi-1", 'reject wi-1 "No."'])
@pytest.mark.parametrize("agent_type", AGENTS)
def test_no_subagent_may_accept_or_reject(tmp_path, verb, agent_type):
    result = _allowed(tmp_path, f"ccpr item {verb}", agent_type)

    assert not result.allowed
    assert "main session" in result.reason


@pytest.mark.parametrize("verb", ["accept wi-1", 'reject wi-1 "No."'])
def test_the_main_session_may_accept_and_reject(tmp_path, verb):
    assert _allowed(tmp_path, f"ccpr item {verb}", MAIN).allowed


DISGUISED = [
    "ccpr 'item' accept wi-1",
    "ccpr item 'accept' wi-1",
    "ccpr item acc\\ept wi-1",
    'ccpr i""tem accept wi-1',
    "ccpr item${IFS}accept wi-1",
    "ccpr item $'accept' wi-1",
    "true;ccpr item accept wi-1",
    ".ccpr/bin/ccpr item accept wi-1",
]


@pytest.mark.parametrize("command", DISGUISED)
def test_a_disguised_accept_is_denied_for_every_subagent(tmp_path, command):
    assert not _allowed(tmp_path, command, "project-planner").allowed
    assert not _allowed(tmp_path, command, "senior-developer").allowed


@pytest.mark.parametrize("command", DISGUISED)
def test_a_disguised_accept_stays_allowed_for_the_main_session(tmp_path, command):
    assert _allowed(tmp_path, command, MAIN).allowed


READY_SPELLINGS = [
    "ccpr item set wi-1 --state ready",
    "ccpr item set wi-1 --state=ready",
    "ccpr item set wi-1 --state 'ready'",
    'ccpr item set wi-1 --state "ready"',
    "ccpr item set wi-1 --st ready",
    "ccpr item set wi-1 --stat=ready",
    "ccpr item add --title x --type task --priority low --state ready",
    "ccpr item add --title x --type task --priority low --state=ready",
    "ccpr item 'set' wi-1 --state ready",
    "ccpr item set wi-1 --state READY",
]


@pytest.mark.parametrize("command", READY_SPELLINGS)
@pytest.mark.parametrize("agent_type", ["project-planner", "konzeptor"])
def test_not_even_a_planning_agent_may_set_ready(tmp_path, command, agent_type):
    result = _allowed(tmp_path, command, agent_type)

    assert not result.allowed
    assert "ready" in result.reason and "main session" in result.reason


@pytest.mark.parametrize("command", READY_SPELLINGS)
def test_the_main_session_may_set_ready(tmp_path, command):
    assert _allowed(tmp_path, command, MAIN).allowed


@pytest.mark.parametrize("state", ["in-progress", "resolved", "done", "wont-do", "bogus"])
@pytest.mark.parametrize("agent_type", ["project-planner", "konzeptor"])
def test_a_planning_agent_may_give_no_state_but_open(tmp_path, state, agent_type):
    for command in (
        f"ccpr item set wi-1 --state {state}",
        f"ccpr item add --title x --type task --priority low --state={state}",
        f"ccpr item set wi-1 --st '{state}'",
    ):
        result = _allowed(tmp_path, command, agent_type)
        assert not result.allowed, command
        assert state in result.reason


@pytest.mark.parametrize("command", ["ccpr item set wi-1 --state open", "ccpr item set wi-1 --stat=OPEN"])
def test_a_planning_agent_may_still_reopen_an_item(tmp_path, command):
    assert _allowed(tmp_path, command, "project-planner").allowed


@pytest.mark.parametrize("state", ["open", "ready", "in-progress", "resolved", "done", "wont-do"])
def test_the_main_session_may_set_every_state(tmp_path, state):
    assert _allowed(tmp_path, f"ccpr item set wi-1 --state {state}", MAIN).allowed


def test_a_planning_agent_may_still_add_and_set_without_a_state_flag(tmp_path):
    assert _allowed(tmp_path, "ccpr item add --title ready --type task --priority low", "project-planner").allowed
    assert _allowed(tmp_path, "ccpr item set wi-1 --title 'ready to go'", "project-planner").allowed


@pytest.mark.parametrize("tool_name", ["Write", "Edit"])
@pytest.mark.parametrize("agent_type", [MAIN, "project-planner", "senior-developer"])
def test_no_tool_may_write_the_item_file_directly(tmp_path, tool_name, agent_type):
    body = {
        "session_id": "s",
        "hook_event_name": "PreToolUse",
        "tool_name": tool_name,
        "tool_input": {"file_path": ".ccpr-state/workitems/wi-1.md", "content": "x", "old_string": "a", "new_string": "b"},
    }
    if agent_type is not None:
        body.update(agent_id="agent-1", agent_type=agent_type)

    assert not decide(body, ccpr_root=REPO_ROOT, env={"CLAUDE_PROJECT_DIR": str(tmp_path)}).allowed


@pytest.mark.parametrize("agent_type", [MAIN, "project-planner", "senior-developer"])
def test_bash_may_not_edit_the_item_file_even_through_a_glob_of_the_state_dir(tmp_path, agent_type):
    assert not _allowed(tmp_path, "sed -i 's/state: open/state: ready/' .ccpr-state/workitems/*.md", agent_type).allowed


@pytest.mark.parametrize("agent_type", [MAIN, *AGENTS])
def test_every_role_may_ask_which_item_is_next(tmp_path, agent_type):
    assert _allowed(tmp_path, "ccpr sprint next-item --json", agent_type).allowed


def test_starting_a_sprint_stays_the_main_sessions(tmp_path):
    assert not _allowed(tmp_path, "ccpr sprint start", "senior-developer").allowed


@pytest.mark.parametrize("agent_type", AGENTS)
def test_no_subagent_may_run_the_sprint_runner(tmp_path, agent_type):
    for command in ("ccpr sprint run", "ccpr 'sprint' 'run' --timeout 5", "ccpr sprint ru''n"):
        assert not _allowed(tmp_path, command, agent_type).allowed, command


def test_the_main_session_may_not_run_the_sprint_runner_either_it_belongs_in_a_terminal(tmp_path):
    for command in ("ccpr sprint run", ".ccpr/bin/ccpr sprint run --timeout 60", "ccpr 'sprint' run", "ccpr sprint r''un"):
        result = _allowed(tmp_path, command, MAIN)
        assert not result.allowed and not result.asks_human, command
        assert "terminal" in result.reason
