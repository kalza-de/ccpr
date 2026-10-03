"""The `ccpr` commands the p5-sprint steps tell the orchestrator to run must be
real invocations (the real parsers accept them) and get past the state guard as
the main session would run them; the ones the steps mention for subagents must
stay denied to them.
"""

import re
import shlex
from pathlib import Path

import pytest

from ccpr.commands import sprint_cmd, workitem_cmd
from ccpr.hooks.state import decide

REPO_ROOT = Path(__file__).resolve().parent.parent
STEPS = ["build", "start", "close-stories"]
_CODE_SPAN = re.compile(r"`([^`\n]+)`")
_PLACEHOLDER = re.compile(r"<[^>\n]+>")
_PARSERS = {"item": workitem_cmd.build_item_parser, "sprint": sprint_cmd.build_parser}
_VERBS = {
    "item": {s.name for s in workitem_cmd.ITEM_SUBCOMMANDS},
    "sprint": {s.name for s in sprint_cmd.SUBCOMMANDS},
}


def _ccpr_commands(step):
    text = (REPO_ROOT / "phases" / "p5-sprint" / f"{step}.md").read_text(encoding="utf-8")
    spans = [span for span in _CODE_SPAN.findall(text) if span.startswith("ccpr ")]
    return [_PLACEHOLDER.sub("x", span) for span in spans]


def _guard(command, agent_type=None):
    payload = {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}}
    if agent_type is not None:
        payload.update(agent_id="agent-1", agent_type=agent_type)
    return decide(payload, ccpr_root=REPO_ROOT, env={"CLAUDE_PROJECT_DIR": str(REPO_ROOT / "tests")})


@pytest.mark.parametrize("step", STEPS)
def test_every_ccpr_command_of_a_step_is_one_the_cli_parses(step):
    commands = _ccpr_commands(step)
    assert commands, step
    for command in commands:
        words = shlex.split(command)
        if words[1] in _PARSERS:
            assert words[2] in _VERBS[words[1]], command
            if len(words) > 3:  # a bare verb is prose; a full invocation must parse
                _PARSERS[words[1]]().parse_args(words[2:])


@pytest.mark.parametrize("step", STEPS)
def test_every_ccpr_command_of_a_step_gets_past_the_guard_in_the_main_session(step):
    denied = [(c, _guard(c).reason) for c in _ccpr_commands(step) if not _guard(c).allowed]

    assert denied == []


def test_the_state_changing_commands_of_build_stay_denied_to_the_roles_that_must_not_run_them():
    for command in ("ccpr item accept x", 'ccpr item reject x "no"', "ccpr item set x --state ready", "ccpr sprint start"):
        for agent in ("senior-developer", "code-reviewer", "qa-tester", "project-planner"):
            assert not _guard(command, agent).allowed, (command, agent)
    assert _guard("ccpr item resolve x", "senior-developer").allowed
    assert _guard('ccpr item ask x "q"', "qa-tester").allowed
    assert _guard("ccpr sprint next-item", "qa-tester").allowed
