"""The table of read-only subcommands (`cli.READ_ONLY_SUBCOMMANDS`) must name
only subcommands the parsers have: a stale name would leave a real subcommand
treated as writing, or a removed one as read-only.
"""

import argparse

import pytest

from ccpr import cli
from ccpr.commands import config_cmd, inbox_cmd, runs_cmd, sprint_cmd, workitem_cmd

# command word -> the parser `ccpr <command>` really parses with.
GROUP_PARSERS = {
    "config": config_cmd.build_parser,
    "inbox": inbox_cmd.build_parser,
    "item": workitem_cmd.build_item_parser,
    "milestone": workitem_cmd.build_milestone_parser,
    "runs": runs_cmd.build_parser,
    "sprint": sprint_cmd.build_parser,
}


def _subcommands(parser):
    (action,) = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    return set(action.choices)


@pytest.mark.parametrize("command", sorted(cli.READ_ONLY_SUBCOMMANDS))
def test_the_git_busy_table_names_only_subcommands_that_exist(command):
    named = cli.READ_ONLY_SUBCOMMANDS[command] - {None}

    assert named <= _subcommands(GROUP_PARSERS[command]())
