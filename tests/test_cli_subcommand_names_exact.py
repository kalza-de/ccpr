"""The hooks match subcommand names literally (`ccpr runs abandon`), so the
parsers must too: a prefix argparse resolved to the real subcommand
(`runs aband`) would run a guarded action without the hook ever seeing its name.
"""

import pytest

from ccpr import cli
from ccpr.hooks import engine_commands

GROUPS = {
    "config": ["detect", "write", "show", "propose-mappings"],
    "inbox": ["ingest", "mark-seen", "resolve"],
    "runs": ["start", "select", "bind", "abandon", "upgrade"],
    "sprint": ["start", "list", "run", "next-item"],
    "item": ["add", "show", "list", "set", "ask", "resolve", "accept", "reject"],
    "milestone": ["add", "list"],
}


def _proper_prefixes(subcommands):
    return sorted(
        {name[:length] for name in subcommands for length in range(1, len(name))} - set(subcommands)
    )


@pytest.mark.parametrize(
    ("group", "prefix"),
    [(group, prefix) for group, names in GROUPS.items() for prefix in _proper_prefixes(names)],
)
def test_an_abbreviated_subcommand_is_a_usage_error(capsys, group, prefix):
    with pytest.raises(SystemExit) as exc_info:
        cli.main([group, prefix])

    assert exc_info.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_every_guarded_subcommand_is_covered_by_the_prefix_test():
    for group, guarded in engine_commands.TRANSITION_SUBCOMMANDS.items():
        assert guarded <= set(GROUPS[group])


@pytest.mark.parametrize("flag", ["--json", "--project=/x", "--"])
def test_options_before_the_subcommand_are_refused(capsys, flag):
    # `ccpr runs --json abandon ...` would run `abandon` without the hook matching `runs abandon`.
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["runs", flag, "abandon", "run-1", "--reason", "x"])

    assert exc_info.value.code == 2
