"""The help of a command group is generated from the subcommands it really
dispatches to, so an agent reading `ccpr <group> --help` sees all of them.
"""

import re

import pytest

from ccpr import cli

GROUP_SUBCOMMANDS = {
    "config": ["detect", "write", "credentials", "show", "propose-mappings"],
    "inbox": ["ingest", "mark-seen", "note", "resolve"],
    "runs": ["start", "select", "bind", "abandon", "measure"],
    "sprint": ["start", "list"],
    "item": ["add", "show", "list", "set"],
    "milestone": ["add", "list", "release"],
}


def _help_of(capsys, *argv):
    with pytest.raises(SystemExit) as exc_info:
        cli.main(list(argv))
    assert exc_info.value.code == 0
    return capsys.readouterr().out


@pytest.mark.parametrize("group", GROUP_SUBCOMMANDS)
def test_group_help_lists_every_subcommand_with_a_description(capsys, group):
    out = _help_of(capsys, group, "--help")

    for subcommand in GROUP_SUBCOMMANDS[group]:
        # argparse puts a name wider than its column on a line of its own
        assert re.search(rf"^ {{4}}{re.escape(subcommand)}(?: {{2,}}|\n +)\S", out, re.MULTILINE), (subcommand, out)


@pytest.mark.parametrize("group", ["inbox", "runs"])
def test_group_help_of_a_command_with_a_default_listing_still_shows_the_listing_flags(capsys, group):
    out = _help_of(capsys, group, "--help")

    assert "--json" in out
    assert "--project" in out


def test_inbox_resolve_help_says_the_engine_records_and_commits_the_decision(capsys):
    out = _help_of(capsys, "inbox", "resolve", "--help")

    assert "committed by the engine" in " ".join(out.split())
    assert "--ref" in out
    assert "--reject" in out


def test_inbox_help_says_a_listed_entry_is_closed_with_resolve(capsys):
    out = _help_of(capsys, "inbox", "--help")

    assert "resolve" in out
    assert "committed by the engine" in " ".join(out.split())


def test_no_message_sends_the_user_to_a_bare_group_command():
    # `ccpr config` alone is a usage error: a message must name the subcommand.
    from pathlib import Path

    scripts = Path(__file__).resolve().parent.parent / "src" / "ccpr"
    offenders = [
        f"{path.relative_to(scripts)}:{number}"
        for path in scripts.rglob("*.py")
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if re.search(r"(?:run|see) `ccpr (?:config|item|milestone|sprint|step)`", line)
    ]

    assert offenders == []


def test_sprint_run_help_does_not_advertise_a_json_flag_it_ignores(capsys):
    out = _help_of(capsys, "sprint", "run", "--help")

    assert "--json" not in out
    assert "--project" in out
    assert "--run" in out
    assert "--timeout" in out
