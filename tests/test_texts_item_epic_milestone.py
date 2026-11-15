"""The inbox-sight and triage step texts propose an epic and a milestone for a
new work item, and the command in the text carries them only when chosen.

Behaviour of the hint `ccpr item add` prints, and of the listings the texts
name, is pinned in test_commands_workitem_cmd.py (`item add: the hint ...`).
"""

import re

from ccpr.paths import data_root

PHASES = data_root() / "phases"


def _flat(text):
    return " ".join(text.split())


def _numbered_step(path, number):
    text = path.read_text(encoding="utf-8")
    match = re.search(rf"^{number}\. .*?(?=^\d+\. |\Z)", text, re.DOTALL | re.MULTILINE)
    assert match, f"{path}: no step {number}"
    return _flat(match.group(0))


def _change_request_bullet():
    text = (PHASES / "triage" / "reproduce.md").read_text(encoding="utf-8")
    match = re.search(r"^- \*\*`change_request`\*\*.*?(?=^- \*\*`not_reproducible`)", text, re.DOTALL | re.MULTILINE)
    assert match
    return _flat(match.group(0))


SIGHT_2 = lambda: _numbered_step(PHASES / "inbox-sight" / "sight.md", 2)  # noqa: E731
DECIDE = lambda n: _numbered_step(PHASES / "inbox-sight" / "decide.md", n)  # noqa: E731
TRANSFER_1 = lambda: _numbered_step(PHASES / "inbox-sight" / "transfer.md", 1)  # noqa: E731


# -- inbox-sight/sight.md step 2 ------------------------------------------------------------


def test_sight_proposes_an_epic_and_a_milestone_or_none_for_a_work_item():
    text = SIGHT_2()

    assert "For a work item also propose an epic and a milestone, or `none` for either." in text


def test_sight_has_the_orchestrator_choose_them_and_not_project_planner():
    text = SIGHT_2()

    assert "The orchestrator chooses them itself, not `project-planner`," in text
    assert "which has no shell and cuts only title, type and priority." in text


def test_sight_reads_the_open_epics_and_the_unreleased_milestones_from_the_listings():
    text = SIGHT_2()

    assert "It reads the open epics from `ccpr item list --json`" in text
    assert "(`fields.type` is `epic`, `fields.state` is not `done` or `wont-do`)" in text
    assert "and the unreleased milestones from `ccpr milestone list --json` (`released` is false)." in text


def test_sight_proposes_none_for_both_and_asks_nothing_when_there_is_no_choice():
    text = SIGHT_2()

    assert (
        "With no open epic and no unreleased milestone it proposes `none` for both and asks nothing about them." in text
    )


# -- inbox-sight/decide.md ------------------------------------------------------------------


def test_decide_shows_the_epic_and_the_milestone_in_the_proposal():
    text = DECIDE(1)

    assert "For a work item the proposal also shows its epic and its milestone, or `none`." in text


def test_decide_leaves_both_values_to_the_human_who_may_leave_either_empty():
    text = DECIDE(2)

    assert "They also decide a work item's epic and milestone, and may leave either empty." in text


def test_decide_asks_nothing_about_epic_and_milestone_when_there_is_no_choice():
    text = DECIDE(2)

    assert "With no open epic and no unreleased milestone it asks nothing about them." in text


def test_decide_notes_the_epic_and_the_milestone_with_the_decision():
    text = DECIDE(3)

    assert "for a work item type, priority, epic and milestone, the last two possibly empty;" in text
    assert "(" not in text.split("Note each decision (", 1)[1].split(") so the next step", 1)[0]


def test_sight_keeps_the_constitution_rule_clause_in_one_line():
    raw = (PHASES / "inbox-sight" / "sight.md").read_text(encoding="utf-8")

    assert "For a constitution rule propose the sentence" in raw


# -- inbox-sight/transfer.md step 1 ---------------------------------------------------------


def test_transfer_command_shows_both_flags_as_optional():
    text = TRANSFER_1()

    assert (
        '`ccpr item add --type <type> --title "<title>" --priority <priority>'
        ' [--parent <epic-id>] [--milestone "<name>"] --body-file <file>`'
    ) in text


def test_transfer_adds_the_flags_only_when_the_human_chose_them_and_omits_an_empty_one():
    text = TRANSFER_1()

    assert 'The command carries `--parent <epic-id>` and `--milestone "<name>"` when the human chose them' in text
    assert "and omits a flag the human left empty." in text


def test_transfer_parenthetical_directly_follows_the_command_and_the_flag_sentence_comes_after_resolve():
    text = TRANSFER_1()

    assert (
        "--body-file <file>` (the file holds the finding's summary,"
        " location and the entry id). Then `ccpr inbox resolve <entry-id> --ref <item-id>`."
    ) in text
    assert "planning agent" not in text
    assert text.index("`ccpr inbox resolve <entry-id> --ref <item-id>`.") < text.index("The command carries")


# -- triage/reproduce.md, change_request ---------------------------------------------------


def test_reproduce_command_shows_both_flags_as_optional():
    text = _change_request_bullet()

    assert (
        '`ccpr item add --title "<summary>" --type task --priority <priority>'
        ' [--parent <epic-id>] [--milestone "<name>"]`'
    ) in text


def test_reproduce_main_session_proposes_an_epic_and_a_milestone_and_asks_before_creating_the_item():
    text = _change_request_bullet()

    assert "Before creating the item the main session proposes an epic and a milestone, or `none` for either," in text
    assert "and asks the user, who may leave either empty." in text


def test_reproduce_reads_the_open_epics_and_the_unreleased_milestones_from_the_listings():
    text = _change_request_bullet()

    assert "from the open epics (`ccpr item list --json`: `fields.type` is `epic`," in text
    assert "`fields.state` is not `done` or `wont-do`)" in text
    assert "and the unreleased milestones (`ccpr milestone list --json`: `released` is false)," in text


def test_reproduce_proposes_none_for_both_and_asks_nothing_when_there_is_no_choice():
    text = _change_request_bullet()

    assert (
        "With no open epic and no unreleased milestone it proposes `none` for both and asks nothing about them." in text
    )


def test_reproduce_adds_the_flags_only_for_a_value_the_user_chose():
    text = _change_request_bullet()

    assert "It adds `--parent` and `--milestone` only for a value the user chose." in text
