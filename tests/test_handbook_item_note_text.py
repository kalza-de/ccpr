"""Pins the `ccpr item note` section of docs/handbook/commands.md. The behaviour
behind each claim is tested in test_engine_itemflow.py (test_note_*) and
test_commands_workitem_cmd.py (test_item_note_*).
"""


def test_the_item_note_limit_is_the_engine_limit():
    from ccpr.engine import itemflow

    assert itemflow.MAX_TEXT_LENGTH == 2000
