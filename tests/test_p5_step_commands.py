"""The `ccpr` commands the p5-sprint steps tell the orchestrator to run must be
real invocations: the real parsers accept them.
"""

from ccpr.paths import data_root
import re
import shlex
from pathlib import Path

import pytest

from ccpr.commands import sprint_cmd, workitem_cmd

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
    text = (data_root() / "phases" / "p5-sprint" / f"{step}.md").read_text(encoding="utf-8")
    spans = [span for span in _CODE_SPAN.findall(text) if span.startswith("ccpr ")]
    return [_PLACEHOLDER.sub("x", span) for span in spans]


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
