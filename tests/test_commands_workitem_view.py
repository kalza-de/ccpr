"""Tests for `ccpr.commands.workitem_view`: the "overdue milestone"/
"open item" rules shared by `ccpr status` and `ccpr roadmap` (IC-17).
"""

from datetime import date

from ccpr.commands.workitem_view import is_open, is_overdue
from ccpr.schema.workitem import Milestone, WorkItem


def _item(state):
    return WorkItem(id="wi-1", title="x", type="task", state=state, priority="low")


def test_open_and_in_progress_items_are_open():
    assert is_open(_item("open"))
    assert is_open(_item("in-progress"))


def test_ready_items_are_still_open_work():
    assert is_open(_item("ready"))


def test_resolved_items_are_still_open_work():
    assert is_open(_item("resolved"))


def test_done_and_wont_do_items_are_not_open():
    assert not is_open(_item("done"))
    assert not is_open(_item("wont-do"))


def test_a_milestone_with_no_target_is_never_overdue():
    milestone = Milestone(name="m1")

    assert not is_overdue(milestone, open_item_count=3, today=date(2026, 9, 25))


def test_a_milestone_with_no_open_items_is_never_overdue_even_if_the_target_passed():
    milestone = Milestone(name="m1", target="2020-01-01")

    assert not is_overdue(milestone, open_item_count=0, today=date(2026, 9, 25))


def test_a_milestone_past_its_target_with_open_items_is_overdue():
    milestone = Milestone(name="m1", target="2020-01-01")

    assert is_overdue(milestone, open_item_count=1, today=date(2026, 9, 25))


def test_a_milestone_due_today_is_not_yet_overdue():
    milestone = Milestone(name="m1", target="2026-09-25")

    assert not is_overdue(milestone, open_item_count=1, today=date(2026, 9, 25))


def test_a_milestone_due_in_the_future_is_not_overdue():
    milestone = Milestone(name="m1", target="2099-01-01")

    assert not is_overdue(milestone, open_item_count=1, today=date(2026, 9, 25))
