"""A subcommand argparse knows must be known to the hooks, and the other way
round: the hooks match subcommand names as text, so a subcommand added to a
parser alone would silently escape their rules.
"""

import argparse

import pytest

from ccpr import cli
from ccpr.commands import config_cmd, inbox_cmd, runs_cmd, sprint_cmd, steps_cmd, workitem_cmd
from ccpr.hooks import engine_commands, state

# command word -> the parser `ccpr <command>` really parses with.
GROUP_PARSERS = {
    "config": config_cmd.build_parser,
    "inbox": inbox_cmd.build_parser,
    "item": workitem_cmd.build_item_parser,
    "milestone": workitem_cmd.build_milestone_parser,
    "runs": runs_cmd.build_parser,
    "sprint": sprint_cmd.build_parser,
    "step": steps_cmd.build_step_parser,
}


def _subcommands(parser):
    (action,) = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    return set(action.choices)


def _hook_known_subcommands(command):
    return engine_commands.TRANSITION_SUBCOMMANDS.get(command, frozenset()) | engine_commands.READ_ONLY_SUBCOMMANDS.get(
        command, frozenset()
    )


def test_every_command_with_subcommands_has_a_parser_in_this_test():
    with_subcommands = (
        set(engine_commands.TRANSITION_SUBCOMMANDS)
        | engine_commands.WORK_ITEM_COMMANDS
        | {"config", "step"}
    )

    assert with_subcommands == set(GROUP_PARSERS)


@pytest.mark.parametrize("command", sorted(set(GROUP_PARSERS) & set(engine_commands.TRANSITION_SUBCOMMANDS)))
def test_each_subcommand_of_a_partly_guarded_command_is_a_transition_or_read_only(command):
    parser_side = _subcommands(GROUP_PARSERS[command]())

    assert parser_side == _hook_known_subcommands(command)


@pytest.mark.parametrize("command", sorted(engine_commands.TRANSITION_SUBCOMMANDS))
def test_transition_and_read_only_subcommands_do_not_overlap(command):
    transitions = engine_commands.TRANSITION_SUBCOMMANDS[command]
    read_only = engine_commands.READ_ONLY_SUBCOMMANDS.get(command, frozenset())

    assert not transitions & read_only


def test_a_command_that_is_a_transition_as_a_whole_covers_all_its_subcommands():
    assert "step" in engine_commands.TRANSITION_COMMANDS
    assert _subcommands(steps_cmd.build_step_parser()) == {"done"}, (
        "a new `ccpr step` subcommand must be classified in the hooks (engine_commands / state) first"
    )


GUARDED_BY_STATE = {
    "item": (
        state.WORK_ITEM_MUTATIONS["item"] | state.WORK_ITEM_DEVELOPER["item"] | state.WORK_ITEM_MAIN_ONLY["item"],
        state.WORK_ITEM_READ_ONLY["item"] | state.WORK_ITEM_OPEN["item"],
    ),
    "milestone": (state.WORK_ITEM_MUTATIONS["milestone"], state.WORK_ITEM_READ_ONLY["milestone"]),
    "config": (state.CONFIG_WRITES, state.CONFIG_READ_ONLY),
}


@pytest.mark.parametrize("command", sorted(GUARDED_BY_STATE))
def test_each_subcommand_of_item_milestone_and_config_is_either_guarded_or_read_only(command):
    guarded, read_only = GUARDED_BY_STATE[command]

    assert not guarded & read_only
    assert _subcommands(GROUP_PARSERS[command]()) == guarded | read_only


def test_the_hook_sets_name_no_command_the_cli_lacks():
    commands = (
        set(engine_commands.TRANSITION_SUBCOMMANDS)
        | set(engine_commands.READ_ONLY_SUBCOMMANDS)
        | engine_commands.WORK_ITEM_COMMANDS
        | engine_commands.TRANSITION_COMMANDS
        | engine_commands.READ_ONLY_COMMANDS
    )

    assert commands <= set(cli.ENGINE_COMMANDS)
    assert "config" not in cli.ENGINE_COMMANDS


@pytest.mark.parametrize("command", sorted(cli.READ_ONLY_SUBCOMMANDS))
def test_the_git_busy_table_names_only_subcommands_that_exist(command):
    named = cli.READ_ONLY_SUBCOMMANDS[command] - {None}

    assert named <= _subcommands(GROUP_PARSERS[command]())


def test_the_work_item_role_sets_do_not_overlap():
    sets = [
        state.WORK_ITEM_MUTATIONS["item"],
        state.WORK_ITEM_DEVELOPER["item"],
        state.WORK_ITEM_MAIN_ONLY["item"],
        state.WORK_ITEM_OPEN["item"],
        state.WORK_ITEM_READ_ONLY["item"],
    ]

    assert sum(len(s) for s in sets) == len(frozenset().union(*sets))
