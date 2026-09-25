"""Tests for `ccpr status`'s work-item section (IC-17): the open items
of the current run's epic, and any overdue milestone among them.

Uses its own fixture ccpr root (`tests/fixtures/engine_cli_workitems/`,
a copy of `tests/fixtures/engine_cli/` with `work_item.mode: optional`
instead of `none`) rather than the shared one every other engine CLI
test module uses -- that shared fixture's `bugfix` playbook forbids a
`--work-item` outright (`mode: none`), and it's also actively edited by
a parallel IC-17 slice, so a second, independent fixture avoids any
overlap.
"""

import json
from pathlib import Path

from _cli_engine_test_helpers import make_project, run_ccpr
from ccpr.commands import status_cmd
from ccpr.engine import workitems as workitems_mod

FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures" / "engine_cli_workitems"


class _ExplodingProvider:
    """A stub `WorkItemProvider` whose every method raises, standing in
    for a provider that's entirely unreachable (a permission-denied
    store, a network-down remote tracker, ...) -- see
    `test_status_shows_a_notice_when_the_provider_is_unreachable()`.
    """

    def get_item(self, item_id):
        raise workitems_mod.WorkItemError("simulated: store unreachable")


def _make_project(tmp_path):
    return make_project(tmp_path, source_root=FIXTURE_ROOT)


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


def test_a_run_whose_work_item_is_not_an_epic_shows_no_work_item_section(tmp_path):
    project_root = _make_project(tmp_path)
    story_id = _add_item(project_root, "--title", "A story", "--type", "story", "--priority", "medium")
    run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", story_id)

    payload = _status_json(project_root)

    assert payload["work_item"] is None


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

    exit_code = status_cmd.run(["--project", str(project_root), "--json"], project_root / ".ccpr")

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["run"]
    assert "error" in payload["work_item"]


def test_status_text_output_mentions_the_epic_and_open_item(tmp_path):
    project_root = _make_project(tmp_path)
    epic_id = _add_item(project_root, "--title", "Epic 1", "--type", "epic", "--priority", "high")
    _add_item(
        project_root, "--title", "Open child", "--type", "task", "--priority", "medium", "--parent", epic_id
    )
    run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", epic_id)

    result = run_ccpr(project_root, "status")

    assert result.returncode == 0, result.stderr
    assert epic_id in result.stdout
    assert "Open child" in result.stdout
