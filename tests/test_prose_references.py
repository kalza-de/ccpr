"""Prose names only what exists: every `ccpr` command a step text or handbook page names in an
inline code span is a command of the CLI, and every relative Markdown link in the docs resolves.

This replaces sentence pins: wording is free, a command or link that no longer exists is not.
ADRs are left out; they are history and may name removed commands and sections.
"""

import re
from pathlib import Path

import pytest

from ccpr import cli, hooknames
from ccpr.commands import config_cmd, inbox_cmd, runs_cmd, sprint_cmd, steps_cmd, workitem_cmd
from ccpr.paths import data_root

REPO_ROOT = Path(__file__).resolve().parent.parent

# `cli._dispatch` handles these before the engine commands.
_DISPATCHED = ("check", "init", "config", "start", "hook")

SUBCOMMANDS = {
    "config": {s.name for s in config_cmd.SUBCOMMANDS},
    "inbox": {s.name for s in inbox_cmd.SUBCOMMANDS},
    "runs": {s.name for s in runs_cmd.SUBCOMMANDS},
    "sprint": {s.name for s in sprint_cmd.SUBCOMMANDS},
    "step": {s.name for s in steps_cmd.STEP_SUBCOMMANDS},
    "item": {s.name for s in workitem_cmd.ITEM_SUBCOMMANDS},
    "milestone": {s.name for s in workitem_cmd.MILESTONE_SUBCOMMANDS},
    "hook": set(hooknames.HOOK_KINDS),
}
COMMANDS = set(cli.ENGINE_COMMANDS) | set(_DISPATCHED)

# Spans that name a command on purpose although it does not exist.
NOT_COMMANDS = {"ccpr update", "ccpr runs close", "ccpr runs upgrade"}

_FENCE = re.compile(r"^(```|~~~).*?^\1", re.M | re.S)
_SPAN = re.compile(r"`(ccpr [^`]+)`")
_WORD = re.compile(r"[a-z][a-z-]*\Z")
_LINK = re.compile(r"\]\(([^)\s]+)\)")


def _prose(path):
    return _FENCE.sub("", path.read_text(encoding="utf-8"))


def _named_commands(text):
    """`(command, subcommand or None)` of each inline span starting with `ccpr `, cut at `&&`."""
    for span in _SPAN.findall(text):
        for part in span.split("&&"):
            words = part.split()
            if len(words) < 2 or words[0] != "ccpr" or not _WORD.match(words[1]):
                continue
            sub = words[2] if len(words) > 2 and _WORD.match(words[2]) else None
            yield " ".join(words[:3]), words[1], sub


def unknown_commands(text):
    found = []
    for named, command, sub in _named_commands(text):
        if any(named.startswith(n) for n in NOT_COMMANDS):
            continue
        if command not in COMMANDS:
            found.append(named)
        elif sub is not None and command in SUBCOMMANDS and sub not in SUBCOMMANDS[command]:
            found.append(named)
    return found


def broken_links(path):
    found = []
    for target in _LINK.findall(_prose(path)):
        if re.match(r"[a-z][a-z+.-]*:", target) or target.startswith("#"):
            continue
        file_part = target.split("#", 1)[0]
        if not (path.parent / file_part).exists():
            found.append(target)
    return found


def _command_texts():
    return sorted(data_root().rglob("*.md")) + sorted((REPO_ROOT / "docs" / "handbook").rglob("*.md"))


def _linked_texts():
    docs = (p for p in (REPO_ROOT / "docs").rglob("*.md") if "adr" not in p.relative_to(REPO_ROOT / "docs").parts)
    return sorted(docs) + [REPO_ROOT / "README.md", REPO_ROOT / "CONTRIBUTING.md"]


def test_every_ccpr_command_a_text_names_exists():
    found = {}
    for path in _command_texts():
        unknown = unknown_commands(_prose(path))
        if unknown:
            found[path.as_posix().rsplit("/src/", 1)[-1]] = unknown
    assert found == {}


def test_every_relative_link_in_the_docs_resolves():
    found = {str(path.relative_to(REPO_ROOT)): broken_links(path) for path in _linked_texts()}
    assert {path: links for path, links in found.items() if links} == {}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("run `ccpr runs land` now", []),
        ("run `ccpr runs frobnicate` now", ["ccpr runs frobnicate"]),
        ("run `ccpr frobnicate` now", ["ccpr frobnicate"]),
        ("`ccpr item add --title x && ccpr item frob`", ["ccpr item frob"]),
        ("`ccpr item <id>` and `ccpr status --json`", []),
        ("there is no `ccpr update`", []),
    ],
)
def test_the_command_check_flags_an_unknown_command_or_subcommand(text, expected):
    assert unknown_commands(text) == expected


def test_the_link_check_flags_a_missing_file_and_skips_urls_and_anchors(tmp_path):
    page = tmp_path / "page.md"
    (tmp_path / "there.md").write_text("x\n", encoding="utf-8")
    page.write_text("[a](there.md#x) [b](missing.md) [c](https://example.org) [d](#top)\n", encoding="utf-8")

    assert broken_links(page) == ["missing.md"]
