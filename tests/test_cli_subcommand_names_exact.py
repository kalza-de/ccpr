"""The ask rules match subcommand names literally (`ccpr runs abandon`), so the
parsers must too: a prefix argparse resolved to the real subcommand
(`runs aband`) would run a guarded action without a rule seeing its name.
"""

import pytest

from ccpr import cli

GROUPS = {
    "config": ["detect", "write", "credentials", "show", "propose-mappings", "pin-version", "permission-mode"],
    "inbox": ["ingest", "mark-seen", "note", "resolve"],
    "runs": ["start", "select", "bind", "abandon", "measure"],
    "sprint": ["start", "list", "run", "next-item"],
    "item": ["add", "show", "list", "set", "ask", "note", "resolve", "accept", "reject"],
    "milestone": ["add", "list", "release"],
}


def _proper_prefixes(subcommands):
    return sorted({name[:length] for name in subcommands for length in range(1, len(name))} - set(subcommands))


@pytest.mark.parametrize(
    ("group", "prefix"),
    [(group, prefix) for group, names in GROUPS.items() for prefix in _proper_prefixes(names)],
)
def test_an_abbreviated_subcommand_is_a_usage_error(capsys, group, prefix):
    with pytest.raises(SystemExit) as exc_info:
        cli.main([group, prefix])

    assert exc_info.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


@pytest.mark.parametrize("flag", ["--json", "--project=/x", "--"])
@pytest.mark.parametrize(
    ("group", "subcommand", "arguments"),
    [
        ("runs", "abandon", ["run-1", "--reason", "x"]),
        ("config", "pin-version", ["0.4.0"]),
        ("config", "permission-mode", ["auto"]),
    ],
)
def test_options_before_the_subcommand_are_refused(flag, group, subcommand, arguments):
    # `ccpr runs --json abandon ...` would run `abandon` without the rules matching `runs abandon`.
    with pytest.raises(SystemExit) as exc_info:
        cli.main([group, flag, subcommand, *arguments])

    assert exc_info.value.code == 2
