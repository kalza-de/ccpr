"""Tests for `ccpr status`'s work-item section (IC-17): the open items
of the current run's epic, and any overdue milestone among them.

Uses the same shared fixture ccpr root every other engine CLI test
module uses (`tests/fixtures/engine_cli/`, via `make_project()`'s own
default): its `bugfix` recipe's `work_item.mode` is `optional`, so a
run started against it may (but need not) carry a `--work-item`. An
earlier version of this module kept its own duplicate fixture tree
while a parallel IC-17 slice was still editing this shared one; that
slice has since landed, so the duplicate was folded back in here.
"""

import json
from datetime import date
from types import SimpleNamespace

import pytest

from _claiming_test_helpers import AssigneeProvider
from _cli_engine_test_helpers import DEFAULT_CONFIG, make_project, run_ccpr, use_copy_data
from ccpr.commands import runs_cmd, status_cmd
from ccpr.engine import workitems as workitems_mod
from ccpr.engine.workitems.provider import Item
from ccpr.schema.workitem import Milestone, WorkItem


class _CountingListItemsProvider:
    """A stub `WorkItemProvider` recording every `list_items()` call --
    used to prove `_overdue_milestones()` (IC-71) no longer calls
    `list_items(milestone=name)` once per distinct milestone among the
    epic's open items. `list_milestones()`/`list_items()` themselves
    filter project-wide over `items`, exactly like a real provider.
    """

    def __init__(self, *, milestones, items):
        self._milestones = milestones
        self._items = items
        self.list_items_calls = []

    def list_milestones(self):
        return self._milestones

    def list_items(self, *, epic=None, milestone=None, state=None):
        self.list_items_calls.append({"epic": epic, "milestone": milestone, "state": state})
        items = self._items
        if epic is not None:
            items = [i for i in items if i.fields.parent == epic]
        if milestone is not None:
            items = [i for i in items if i.fields.milestone == milestone]
        if state is not None:
            items = [i for i in items if i.fields.state == state]
        return items


def _item(item_id, *, milestone, state="open"):
    return Item(
        fields=WorkItem(id=item_id, title=item_id, type="task", state=state, priority="medium", milestone=milestone),
        body="",
    )


def test_overdue_milestones_calls_list_items_at_most_once_regardless_of_milestone_count():
    # Three distinct milestones among the epic's open items used to
    # mean three separate provider.list_items(milestone=name) calls --
    # _overdue_milestones() must now stay at (at most) one list_items()
    # call no matter how many distinct milestones are involved.
    milestones = [
        Milestone(name="m1", target="2000-01-01"),  # overdue: past + still open
        Milestone(name="m2", target="2000-01-01"),  # overdue: past + still open
        Milestone(name="m3", target="2099-01-01"),  # not overdue: future target
    ]
    all_items = [_item("wi-1", milestone="m1"), _item("wi-2", milestone="m2"), _item("wi-3", milestone="m3")]
    provider = _CountingListItemsProvider(milestones=milestones, items=all_items)

    overdue = status_cmd._overdue_milestones(provider, all_items, today=date(2026, 1, 1))

    assert {m["name"] for m in overdue} == {"m1", "m2"}
    assert len(provider.list_items_calls) <= 1


class _ExplodingProvider:
    """A stub `WorkItemProvider` whose every method raises, standing in
    for a provider that's entirely unreachable (a permission-denied
    store, a network-down remote tracker, ...) -- see
    `test_status_shows_a_notice_when_the_provider_is_unreachable()`.
    """

    def get_item(self, item_id):
        raise workitems_mod.WorkItemError("simulated: store unreachable")


def _make_project(tmp_path):
    return make_project(tmp_path)


def _add_item(project_root, *args):
    result = run_ccpr(project_root, "item", "add", "--json", *args)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["fields"]["id"]


def _set_item_state(project_root, item_id, state):
    result = run_ccpr(project_root, "item", "set", item_id, "--state", state, "--json")
    assert result.returncode == 0, result.stderr


def _add_milestone(project_root, name, *args):
    result = run_ccpr(project_root, "milestone", "add", name, "--json", *args)
    assert result.returncode == 0, result.stderr


def _status_json(project_root):
    result = run_ccpr(project_root, "status", "--json")
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_a_run_with_no_work_item_shows_no_work_item_section(tmp_path):
    project_root = _make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")

    payload = _status_json(project_root)

    assert payload["work_item"] is None


def test_a_run_whose_work_item_is_not_an_epic_shows_the_item_in_json(tmp_path):
    project_root = _make_project(tmp_path)
    story_id = _add_item(project_root, "--title", "A story", "--type", "story", "--priority", "medium")
    run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", story_id)

    payload = _status_json(project_root)

    assert payload["work_item"] == {"id": story_id, "title": "A story", "type": "story", "state": "in-progress"}


def test_a_run_whose_work_item_is_a_bug_shows_the_item_in_json(tmp_path):
    project_root = _make_project(tmp_path)
    bug_id = _add_item(project_root, "--title", "A bug", "--type", "bug", "--priority", "high")
    run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", bug_id)

    payload = _status_json(project_root)

    assert payload["work_item"] == {"id": bug_id, "title": "A bug", "type": "bug", "state": "in-progress"}


def test_a_run_whose_work_item_is_not_an_epic_shows_a_work_item_line_in_text(tmp_path):
    project_root = _make_project(tmp_path)
    story_id = _add_item(project_root, "--title", "A story", "--type", "story", "--priority", "medium")
    run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", story_id)

    result = run_ccpr(project_root, "status")

    assert result.returncode == 0, result.stderr
    assert f"work item: {story_id} A story (in-progress)" in result.stdout.splitlines()
    assert "epic:" not in result.stdout


def test_the_mirror_notice_comes_with_the_item_fields_of_a_non_epic_item(tmp_path):
    project_root = _make_project(tmp_path)
    bug_id = _add_item(project_root, "--title", "A bug", "--type", "bug", "--priority", "high")
    run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", bug_id)
    _set_item_state(project_root, bug_id, "open")

    payload = _status_json(project_root)

    view = payload["work_item"]
    assert {key: view[key] for key in ("id", "title", "type", "state")} == {
        "id": bug_id,
        "title": "A bug",
        "type": "bug",
        "state": "open",
    }
    assert f"work item {bug_id} is open, not in-progress" in view["mirror_notice"]
    text = run_ccpr(project_root, "status").stdout
    assert f"work item: {bug_id} A bug (open)" in text.splitlines()
    assert "not in-progress" in text


def test_epic_run_shows_its_open_items_and_excludes_done_ones(tmp_path):
    project_root = _make_project(tmp_path)
    epic_id = _add_item(project_root, "--title", "Epic 1", "--type", "epic", "--priority", "high")
    open_id = _add_item(
        project_root, "--title", "Open child", "--type", "task", "--priority", "medium", "--parent", epic_id
    )
    done_id = _add_item(
        project_root, "--title", "Done child", "--type", "task", "--priority", "low", "--parent", epic_id
    )
    _set_item_state(project_root, done_id, "done")
    run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", epic_id)

    payload = _status_json(project_root)

    assert payload["work_item"]["epic"] == epic_id
    open_ids = [item["id"] for item in payload["work_item"]["open_items"]]
    assert open_ids == [open_id]


def test_epic_run_flags_an_overdue_milestone_among_its_open_items(tmp_path):
    project_root = _make_project(tmp_path)
    epic_id = _add_item(project_root, "--title", "Epic 1", "--type", "epic", "--priority", "high")
    _add_milestone(project_root, "sprint-past", "--target", "2000-01-01")
    _add_item(
        project_root,
        "--title",
        "Still open",
        "--type",
        "task",
        "--priority",
        "medium",
        "--parent",
        epic_id,
        "--milestone",
        "sprint-past",
    )
    run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", epic_id)

    payload = _status_json(project_root)

    overdue_names = [m["name"] for m in payload["work_item"]["overdue_milestones"]]
    assert overdue_names == ["sprint-past"]


def test_epic_run_does_not_flag_a_past_milestone_whose_items_are_all_done(tmp_path):
    project_root = _make_project(tmp_path)
    epic_id = _add_item(project_root, "--title", "Epic 1", "--type", "epic", "--priority", "high")
    _add_milestone(project_root, "sprint-past", "--target", "2000-01-01")
    child_id = _add_item(
        project_root,
        "--title",
        "Finished",
        "--type",
        "task",
        "--priority",
        "medium",
        "--parent",
        epic_id,
        "--milestone",
        "sprint-past",
    )
    _set_item_state(project_root, child_id, "done")
    run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", epic_id)

    payload = _status_json(project_root)

    assert payload["work_item"]["overdue_milestones"] == []


def test_epic_run_does_not_flag_a_milestone_due_in_the_future(tmp_path):
    project_root = _make_project(tmp_path)
    epic_id = _add_item(project_root, "--title", "Epic 1", "--type", "epic", "--priority", "high")
    _add_milestone(project_root, "sprint-future", "--target", "2099-01-01")
    _add_item(
        project_root,
        "--title",
        "Still open",
        "--type",
        "task",
        "--priority",
        "medium",
        "--parent",
        epic_id,
        "--milestone",
        "sprint-future",
    )
    run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", epic_id)

    payload = _status_json(project_root)

    assert payload["work_item"]["overdue_milestones"] == []


def test_status_survives_a_corrupted_work_item_store(tmp_path):
    # A hand-edit that breaks the work-item store's own schema must
    # still let `ccpr status` render the run part -- status is a
    # read-only view over the run, never a place that can be crashed by
    # an unrelated store's contents.
    project_root = _make_project(tmp_path)
    epic_id = _add_item(project_root, "--title", "Epic 1", "--type", "epic", "--priority", "high")
    run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", epic_id)
    epic_path = project_root / ".ccpr-state" / "workitems" / f"{epic_id}.md"
    epic_path.write_text("---\nnot: valid work item frontmatter\n---\n", encoding="utf-8")

    result = run_ccpr(project_root, "status", "--json")

    assert result.returncode == 0, result.stderr
    assert "Traceback" not in result.stderr
    payload = json.loads(result.stdout)
    assert payload["run"]
    assert "error" in payload["work_item"]


def test_status_distinguishes_a_deleted_work_item_from_an_unavailable_provider(tmp_path):
    """Regression (IC-17 fix pass, L5): `_work_item_view()` used to
    catch `workitems.WorkItemNotFoundError` under the same broad
    `workitems.WorkItemError` handler as a genuinely unreachable
    provider, so `ccpr status` reported "work item: unavailable
    (no work item wi-...)" for a run whose item was simply deleted --
    misleading, since the tracker itself is perfectly reachable.
    """
    project_root = _make_project(tmp_path)
    epic_id = _add_item(project_root, "--title", "Epic 1", "--type", "epic", "--priority", "high")
    run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", epic_id)
    (project_root / ".ccpr-state" / "workitems" / f"{epic_id}.md").unlink()

    payload = _status_json(project_root)

    assert payload["work_item"] == {"not_found": epic_id}

    text_result = run_ccpr(project_root, "status")
    assert f"work item: {epic_id} not found" in text_result.stdout


def test_status_shows_a_notice_when_the_provider_is_unreachable(tmp_path, capsys, monkeypatch):
    # A real permission-denied `.ccpr-state` can't be used to exercise
    # this in a subprocess test: `.ccpr-state/workitems` and
    # `.ccpr-state/runs` are siblings under the same `.ccpr-state`
    # root, so making the work-item store unreachable via directory
    # permissions makes the *run* file unreachable first (a separate,
    # pre-existing gap in `ccpr.engine.runs`'s own use of
    # `ccpr.paths.verify_dir_chain()`, out of this fix's scope) --
    # `ccpr status` would then fail before ever reaching the work-item
    # code this test means to exercise. A stub provider raising
    # `WorkItemError` isolates exactly the scenario `_work_item_view()`
    # must handle, independent of that unrelated gap and of OS
    # permission semantics.
    project_root = _make_project(tmp_path)
    epic_id = _add_item(project_root, "--title", "Epic 1", "--type", "epic", "--priority", "high")
    run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", epic_id)
    monkeypatch.setattr(workitems_mod, "get_provider", lambda *args, **kwargs: _ExplodingProvider())

    exit_code = status_cmd.run(["--project", str(project_root), "--json"])

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["run"]
    assert "error" in payload["work_item"]


def test_status_text_output_mentions_the_epic_and_open_item(tmp_path):
    project_root = _make_project(tmp_path)
    epic_id = _add_item(project_root, "--title", "Epic 1", "--type", "epic", "--priority", "high")
    _add_item(project_root, "--title", "Open child", "--type", "task", "--priority", "medium", "--parent", epic_id)
    run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", epic_id)

    result = run_ccpr(project_root, "status")

    assert result.returncode == 0, result.stderr
    assert epic_id in result.stdout
    assert "Open child" in result.stdout


# -- terminal safety (pentest MEDIUM-002) --------------------------------
#
# An epic/item title and a milestone name are free text a work-item
# provider read from the tracker, not generated by ccpr -- see
# test_commands_workitem_cmd.py's identical section docstring.

_HOSTILE = "Epic\x1b]0;pwned\x07 1\x1b[2K"


def test_status_text_output_neutralises_a_hostile_epic_title(tmp_path):
    project_root = _make_project(tmp_path)
    epic_id = _add_item(project_root, "--title", _HOSTILE, "--type", "epic", "--priority", "high")
    run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", epic_id)

    result = run_ccpr(project_root, "status")

    assert result.returncode == 0, result.stderr
    assert "\x1b" not in result.stdout
    assert "\x07" not in result.stdout


def test_status_text_output_neutralises_a_hostile_open_item_title(tmp_path):
    project_root = _make_project(tmp_path)
    epic_id = _add_item(project_root, "--title", "Epic 1", "--type", "epic", "--priority", "high")
    _add_item(project_root, "--title", _HOSTILE, "--type", "task", "--priority", "medium", "--parent", epic_id)
    run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", epic_id)

    result = run_ccpr(project_root, "status")

    assert result.returncode == 0, result.stderr
    assert "\x1b" not in result.stdout
    assert "\x07" not in result.stdout


def test_status_text_output_neutralises_a_hostile_overdue_milestone_name(tmp_path):
    project_root = _make_project(tmp_path)
    epic_id = _add_item(project_root, "--title", "Epic 1", "--type", "epic", "--priority", "high")
    _add_milestone(project_root, _HOSTILE, "--target", "2000-01-01")
    _add_item(
        project_root,
        "--title",
        "Still open",
        "--type",
        "task",
        "--priority",
        "medium",
        "--parent",
        epic_id,
        "--milestone",
        _HOSTILE,
    )
    run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", epic_id)

    result = run_ccpr(project_root, "status")

    assert result.returncode == 0, result.stderr
    assert "\x1b" not in result.stdout
    assert "\x07" not in result.stdout


def test_status_text_output_neutralises_a_hostile_provider_error(tmp_path, capsys, monkeypatch):
    project_root = _make_project(tmp_path)
    epic_id = _add_item(project_root, "--title", "Epic 1", "--type", "epic", "--priority", "high")
    run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", epic_id)

    class _HostileExplodingProvider(_ExplodingProvider):
        def get_item(self, item_id):
            raise workitems_mod.WorkItemError(f"simulated: {_HOSTILE}")

    monkeypatch.setattr(workitems_mod, "get_provider", lambda *args, **kwargs: _HostileExplodingProvider())

    exit_code = status_cmd.run(["--project", str(project_root)])

    assert exit_code == 0
    out = capsys.readouterr().out
    assert "\x1b" not in out
    assert "\x07" not in out


def test_status_text_output_neutralises_a_control_character_in_the_state_of_a_non_epic_item(
    tmp_path, capsys, monkeypatch
):
    project_root = _make_project(tmp_path)
    story_id = _add_item(project_root, "--title", "A story", "--type", "story", "--priority", "medium")
    run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", story_id)
    view = {"id": story_id, "title": "A story", "type": "story", "state": "in-progress\x1b[2K\x07"}
    monkeypatch.setattr(status_cmd, "_work_item_view", lambda *args, **kwargs: view)

    exit_code = status_cmd.run(["--project", str(project_root)])

    assert exit_code == 0
    out = capsys.readouterr().out
    assert f"work item: {story_id} A story (in-progress\\x1b[2K\\x07)" in out.splitlines()
    assert "\x1b" not in out
    assert "\x07" not in out


# -- ownership: the work item of an open run is assigned to someone else ------------------------------------
# In-process, against a tracker double with assignees and a known acting login.


@pytest.fixture
def owned(tmp_path, monkeypatch):
    """`(root, provider)`: a project whose `bugfix` run (in a worktree) was started by the acting login `me`."""
    root = make_project(tmp_path, config=DEFAULT_CONFIG + '  setup: "true"\n')
    provider = AssigneeProvider(root)
    monkeypatch.setattr(workitems_mod, "get_provider", lambda project_root, config, **_: provider)
    return root, provider


def _start_run_on(root, provider, *, type="bug"):
    item = provider.create_item(title="an item", type=type, priority="medium", state="open").fields.id
    assert runs_cmd.run(["start", "bugfix", "--project", str(root), "--work-item", item]) == 0
    return item


def _status(root, capsys, *flags):
    capsys.readouterr()
    assert status_cmd.run(["--project", str(root), *flags]) == 0
    return capsys.readouterr().out


def _run_id(root):
    return next(p.stem for p in (root / ".ccpr-state" / "runs").iterdir() if p.suffix == ".md")


def test_status_warns_when_item_assigned_to_someone_else(owned, capsys):
    root, provider = owned
    item = _start_run_on(root, provider)
    provider.assignees[item] = "olli"

    payload = json.loads(_status(root, capsys, "--json"))
    text = _status(root, capsys)

    warning = payload["work_item"]["ownership_warning"]
    assert f"work item {item} is assigned to olli, not to you" in warning
    assert f"`ccpr runs take-over {_run_id(root)}`" in warning
    assert warning in text.splitlines()


def test_the_way_out_the_warning_names_clears_it(owned, capsys):
    root, provider = owned
    item = _start_run_on(root, provider)
    provider.assignees[item] = "olli"
    warning = json.loads(_status(root, capsys, "--json"))["work_item"]["ownership_warning"]
    command = next(part for index, part in enumerate(warning.split("`")) if index % 2 == 1)

    assert runs_cmd.run([*command.split()[2:], "--project", str(root)]) == 0

    assert "ownership_warning" not in json.loads(_status(root, capsys, "--json"))["work_item"]
    assert provider.get_item(item).assignee == "me"


def test_no_warning_for_own_assignee_case_insensitive(owned, capsys):
    root, provider = owned
    item = _start_run_on(root, provider)
    provider.assignees[item] = "ME"

    assert "ownership_warning" not in json.loads(_status(root, capsys, "--json"))["work_item"]


def test_no_warning_when_unassigned(owned, capsys):
    root, provider = owned
    item = _start_run_on(root, provider)
    del provider.assignees[item]

    assert "ownership_warning" not in json.loads(_status(root, capsys, "--json"))["work_item"]


def test_no_warning_when_login_unknown(owned, capsys):
    root, provider = owned
    item = _start_run_on(root, provider)
    provider.assignees[item] = "olli"
    provider.login = None

    assert "ownership_warning" not in json.loads(_status(root, capsys, "--json"))["work_item"]


def test_a_login_the_tracker_cannot_read_gives_no_warning_and_no_crash(owned, capsys, monkeypatch):
    root, provider = owned
    item = _start_run_on(root, provider)
    provider.assignees[item] = "olli"

    def unreadable():
        raise workitems_mod.WorkItemError("bad credentials file")

    monkeypatch.setattr(provider, "acting_login", unreadable)

    assert "ownership_warning" not in json.loads(_status(root, capsys, "--json"))["work_item"]


def test_no_warning_with_files_provider(tmp_path, capsys):
    root = _make_project(tmp_path)
    item = _add_item(root, "--title", "A bug", "--type", "bug", "--priority", "high")
    run_ccpr(root, "runs", "start", "bugfix", "--work-item", item)

    assert "ownership_warning" not in _status_json(root)["work_item"]


def test_no_ownership_warning_on_tracker_error(owned, capsys, monkeypatch):
    root, provider = owned
    item = _start_run_on(root, provider)
    provider.assignees[item] = "olli"

    def unreachable(item_id):
        raise workitems_mod.WorkItemError("simulated: store unreachable")

    monkeypatch.setattr(provider, "get_item", unreachable)

    payload = json.loads(_status(root, capsys, "--json"))

    assert payload["work_item"] == {"error": "simulated: store unreachable"}


def test_warning_is_sanitized(owned, capsys):
    root, provider = owned
    item = _start_run_on(root, provider)
    provider.assignees[item] = "olli\x1b[2K\x07"

    text = _status(root, capsys)

    assert "\x1b" not in text and "\x07" not in text
    assert "is assigned to olli\\x1b[2K\\x07, not to you" in text


def test_epic_view_carries_warning(owned, capsys, monkeypatch):
    root, provider = owned
    use_copy_data(monkeypatch, root)  # the fixture recipe `bugfix` also takes an epic
    item = _start_run_on(root, provider, type="epic")
    provider.assignees[item] = "olli"

    payload = json.loads(_status(root, capsys, "--json"))
    text = _status(root, capsys)

    assert f"work item {item} is assigned to olli" in payload["work_item"]["ownership_warning"]
    assert any(line.startswith(f"work item {item} is assigned to olli") for line in text.splitlines())


def test_closed_run_has_no_warning(owned, capsys):
    root, provider = owned
    item = _start_run_on(root, provider)
    run_id = _run_id(root)
    provider.assignees[item] = "olli"
    assert runs_cmd.run(["abandon", run_id, "--reason", "test", "--project", str(root)]) == 0

    out = json.loads(_status(root, capsys, "--run", run_id, "--json"))

    assert out["status"] == "closed"
    assert "ownership_warning" not in out["work_item"]


def test_ownership_warning_is_none_for_a_closed_run_even_when_the_login_is_known():
    item = SimpleNamespace(assignee="olli", fields=SimpleNamespace(id="X-1"))

    assert status_cmd._ownership_warning(SimpleNamespace(status="closed", run="r1"), item, "me") is None
    assert status_cmd._ownership_warning(SimpleNamespace(status="open", run="r1"), item, "me") is not None
