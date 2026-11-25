"""The hint lines `ccpr item add` prints are the ones the handbook shows."""

import json
import re
from pathlib import Path

from ccpr.commands import workitem_cmd

from _cli_engine_test_helpers import init_repo

DOCS = Path(__file__).resolve().parent.parent / "docs" / "handbook"


def _item_add_section():
    text = (DOCS / "commands.md").read_text(encoding="utf-8")
    start = text.index("### `ccpr item add`")
    return text[start : text.index("### `ccpr item show`", start)]


# -- commands.md, ccpr item add ---------------------------------------------------------------


def test_item_add_hint_lines_are_the_ones_the_command_prints(tmp_path, capsys):
    init_repo(tmp_path)
    config = "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n"
    (tmp_path / "ccpr.config.yml").write_text(config, encoding="utf-8")
    project = ["--project", str(tmp_path)]
    workitem_cmd.run_item(["add", "--title", "E", "--type", "epic", "--priority", "low", "--json", *project])
    epic_id = json.loads(capsys.readouterr().out)["fields"]["id"]
    workitem_cmd.run_milestone(["add", "0.6.0", *project])
    capsys.readouterr()

    def hint_with(*flags):
        add = ["add", "--title", "T", "--type", "task", "--priority", "low", *flags, *project]
        assert workitem_cmd.run_item(add) == 0
        err = capsys.readouterr().err.strip()
        assert err.count("\n") == 0
        return re.sub(r"wi-[0-9a-f]{6}", "<id>", err)

    section = _item_add_section()
    for printed in (hint_with(), hint_with("--milestone", "0.6.0"), hint_with("--parent", epic_id)):
        assert printed.startswith("ccpr item add: hint: <id> has no ")
        assert printed in section


# -- recipes/inbox-triage.md ------------------------------------------------------------------


# -- recipes/bugfix.md ------------------------------------------------------------------------
