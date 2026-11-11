"""Pins the handbook text for the `ccpr item add` hint and for the epic and
milestone the inbox-triage and bugfix recipes propose. Each claim names the
behaviour test that backs it (all in test_commands_workitem_cmd.py):

- the three hint lines, one line on stderr:
  test_item_add_hint_names_both_fields_when_an_open_epic_and_an_unreleased_milestone_exist
  test_item_add_hint_names_only_the_epic_when_no_milestone_is_unreleased
  test_item_add_hint_names_only_the_milestone_when_no_epic_is_open
  (the lines below are also run against a real `item add`, see the tests here)
- an epic is named only with no `--parent` and an open epic (not `done`, not `wont-do`):
  test_item_add_hint_does_not_name_an_epic_when_none_is_open
  test_item_add_with_a_parent_does_not_name_the_epic_and_does_not_read_the_items
- a milestone is named only with no `--milestone` and an unreleased milestone:
  test_item_add_hint_does_not_name_a_milestone_when_only_a_released_one_exists
  test_item_add_with_a_milestone_does_not_name_the_milestone_and_does_not_read_the_milestones
- no hint without a choice, none for an epic:
  test_item_add_prints_no_hint_when_there_is_neither_an_open_epic_nor_an_unreleased_milestone
  test_item_add_of_an_epic_prints_no_hint_and_reads_nothing
- exit code and stdout unchanged:
  test_item_add_json_stdout_is_only_the_item_and_the_hint_goes_to_stderr
  test_item_add_plain_stdout_is_unchanged_by_the_hint
- a failed read, or a hint line that cannot be printed, drops the hint silently, the item stays created, exit 0:
  test_item_add_with_a_failing_item_listing_still_succeeds_without_a_hint
  test_item_add_with_a_failing_milestone_listing_still_succeeds_without_a_hint
  test_item_add_whose_hint_cannot_be_printed_still_succeeds_with_the_item_created
  test_item_add_under_the_youtrack_provider_with_an_unreadable_issue_is_created_without_a_hint
- `ccpr item list` fails on a defective issue and names it (no mapping, two Fix versions):
  test_item_list_under_the_youtrack_provider_fails_and_names_the_unreadable_issue
- the way out works as printed:
  test_item_add_hint_way_out_sets_the_epic_and_the_milestone
The recipe rows are backed by the step-text pins in test_texts_item_epic_milestone.py.
"""

import json
import re
from pathlib import Path

from ccpr.commands import workitem_cmd

from _cli_engine_test_helpers import init_repo

DOCS = Path(__file__).resolve().parent.parent / "docs" / "handbook"


def _flat(text):
    return " ".join(text.split())


def _item_add_section():
    text = (DOCS / "commands.md").read_text(encoding="utf-8")
    start = text.index("### `ccpr item add`")
    return text[start : text.index("### `ccpr item show`", start)]


def _paragraph(section, marker):
    paragraphs = [p for p in section.split("\n\n") if marker in p]
    assert len(paragraphs) == 1, marker
    return _flat(paragraphs[0])


def _table_row(path, first_cell):
    rows = [
        line
        for line in (DOCS / path).read_text(encoding="utf-8").splitlines()
        if line.startswith("| ") and line.split("|")[1].strip() == first_cell
    ]
    assert len(rows) == 1, first_cell
    return _flat(rows[0])


# -- commands.md, ccpr item add ---------------------------------------------------------------


def test_item_add_names_the_hint_as_one_stderr_line_after_the_create():
    text = _paragraph(_item_add_section(), "hint line on stderr")

    assert (
        "When the new item is not an epic, `item add` prints at most one hint line on stderr after it created the item."
        in text
    )
    assert "The hint names the new item's id and the `ccpr item set` command that sets what is missing:" in text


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


def test_item_add_hint_names_a_field_only_where_there_is_something_to_choose():
    text = _paragraph(_item_add_section(), "is named only if")

    assert "The epic is named only if `--parent` was not given and an open epic exists" in text
    assert "(type `epic`, state not `done` or `wont-do`);" in text
    assert "the milestone only if `--milestone` was not given and an unreleased milestone exists." in text


def test_item_add_hint_never_appears_without_a_choice_or_for_an_epic():
    text = _paragraph(_item_add_section(), "never sees the hint")

    assert "A project with no open epic and no unreleased milestone never sees the hint," in text
    assert "and a new item of type `epic` never gets one." in text


def test_item_add_hint_leaves_exit_code_and_stdout_alone():
    text = _paragraph(_item_add_section(), "changes neither the exit code")

    assert "The hint changes neither the exit code nor stdout, plain or `--json`." in text


def test_item_add_hint_is_dropped_silently_when_it_cannot_be_read_or_printed():
    text = _paragraph(_item_add_section(), "dropped silently")

    assert "If reading the items or milestones fails, or the hint line cannot be printed," in text
    assert "the hint is dropped silently:" in text
    assert "the item stays created and the command exits `0`." in text


def test_item_add_hint_names_item_list_as_where_a_defective_item_shows_up():
    text = _paragraph(_item_add_section(), "defective item")

    assert "A defective item (a tracker value with no mapping, or more than one value in the milestone field)" in text
    assert "shows up in `ccpr item list`, which fails and names it." in text


# -- recipes/inbox-triage.md ------------------------------------------------------------------


def test_inbox_triage_sight_row_has_the_orchestrator_propose_an_epic_and_a_milestone():
    row = _table_row("recipes/inbox-triage.md", "`sight`")

    assert "For a work item the orchestrator also proposes an epic and a milestone, or `none`," in row
    assert "from the open epics and the unreleased milestones; `project-planner` does not." in row
    assert "With neither an open epic nor an unreleased milestone it proposes `none` and asks nothing." in row


def test_inbox_triage_decide_row_leaves_epic_and_milestone_to_the_human():
    row = _table_row("recipes/inbox-triage.md", "`decide`")

    assert "For a work item it also shows the epic and the milestone." in row
    assert "You decide both and may leave either empty." in row
    assert "With neither an open epic nor an unreleased milestone you are not asked about them." in row


def test_inbox_triage_transfer_row_passes_only_the_chosen_values_to_item_add():
    row = _table_row("recipes/inbox-triage.md", "`transfer`")

    assert "`ccpr item add` gets `--parent` and `--milestone` only for a value you chose." in row


def test_inbox_triage_work_item_target_row_shows_both_flags_as_optional():
    row = _table_row("recipes/inbox-triage.md", "Work item")

    assert "`ccpr item add` (type, title, priority, `--parent` and `--milestone` if you chose them, a body with" in row


# -- recipes/bugfix.md ------------------------------------------------------------------------


def test_bugfix_change_request_row_asks_for_an_epic_and_a_milestone_before_the_item_is_created():
    row = _table_row("recipes/bugfix.md", "`change_request`")

    assert "first proposes an epic and a milestone and asks you, and you may leave either empty;" in row
    assert (
        "then creates a work item for it (`ccpr item add`, type `task`, with the epic and milestone you chose)" in row
    )
