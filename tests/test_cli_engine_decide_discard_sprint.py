"""`ccpr decide <id> discard-sprint` through the real entry point: what it tells the
human about the kept branch, the finished items and the tracker.
"""

import json
from pathlib import Path
from types import SimpleNamespace

from _cli_engine_test_helpers import run_ccpr
from ccpr.commands import decide_cmd
from ccpr.engine.workitems import FilesWorkItemProvider, YouTrackWorkItemProvider
from test_cli_engine_software_project_recipe import (
    _git_out,
    _item_id,
    _judge_p5,
    _make_real_project,
    _prepare_p5_gate,
    _walk_into_p5,
)


def _p5_with_a_passed_gate(tmp_path):
    project_root = _make_real_project(tmp_path)
    _walk_into_p5(project_root)
    _prepare_p5_gate(project_root)
    assert _judge_p5(project_root).returncode == 0
    decision_id = json.loads(run_ccpr(project_root, "status", "--json").stdout)["decisions_open"][0]
    return project_root, decision_id


def _sprint_branch_of(project_root):
    return (
        f"sprint/{json.loads(run_ccpr(project_root, 'sprint', 'list', '--json').stdout)[0]['name'].replace(' ', '-')}"
    )


def test_decide_discard_sprint_says_what_was_kept_and_which_items_are_done(tmp_path):
    project_root, decision_id = _p5_with_a_passed_gate(tmp_path)
    sprint_branch = _sprint_branch_of(project_root)
    sprint_worktree = Path(json.loads(run_ccpr(project_root, "status", "--json").stdout)["sprint_worktree"])
    item = _item_id(project_root)

    result = run_ccpr(project_root, "decide", decision_id, "discard-sprint")

    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert "its worktree was removed and 'main' got only the decision commit" in out
    assert f"{sprint_branch} was kept; deleting it is up to you" in out
    assert "1 item(s) of the sprint already done in the tracker:" in out and item in out
    assert "with the files provider these items are committed on 'main' and keep their state" in out
    assert f"removed worktree {sprint_worktree}" in out and f"kept branch {sprint_branch}" in out
    assert "youtrack" not in out
    assert _git_out(project_root, "branch", "--show-current") == "main"
    assert not sprint_worktree.exists()
    assert _git_out(project_root, "branch", "--list", sprint_branch).strip() != ""


def test_decide_discard_sprint_json_names_the_branch_the_items_the_provider_and_the_worktree(tmp_path):
    project_root, decision_id = _p5_with_a_passed_gate(tmp_path)
    sprint_branch = _sprint_branch_of(project_root)
    item = _item_id(project_root)

    result = run_ccpr(project_root, "decide", decision_id, "discard-sprint", "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    discarded = payload["discarded"]
    assert discarded["branch"] == sprint_branch and discarded["base"] == "main"
    assert discarded["branch_kept"] is True and discarded["worktree"] is True
    assert discarded["provider"] == "files"
    assert [entry["id"] for entry in discarded["done_items"]] == [item]
    assert any("keep their state" in note for note in discarded["notes"])
    assert not any("stay done in the tracker" in note for note in discarded["notes"])
    assert payload["worktree_close"]["worktree_removed"] is True and payload["worktree_close"]["branch_kept"] is True
    assert "sprint_close" in payload and payload["sprint_close"] is None


def test_decide_discard_sprint_with_the_youtrack_provider_says_the_items_stay_done_in_the_tracker():
    discarded = SimpleNamespace(
        sprint="TESTPROJ Sprint 1",
        branch="sprint/TESTPROJ-Sprint-1",
        base="main",
        done_items=[SimpleNamespace(fields=SimpleNamespace(id="TESTPROJ-7", title="finished"))],
    )

    report = decide_cmd.discard_report(discarded, YouTrackWorkItemProvider)

    text = "\n".join(decide_cmd.discard_lines(report))
    assert (
        "with the youtrack provider these items stay done in the tracker; cleaning them up there is up to you" in text
    )
    assert "TESTPROJ-7" in text
    assert "sprints.yml" not in text
    assert report["provider"] == "youtrack"


def test_decide_entry_point_reports_the_youtrack_provider_of_the_config(monkeypatch, capsys):
    from _youtrack_fake import make_config
    from ccpr.schema.config import WorkItemsConfig

    done = SimpleNamespace(fields=SimpleNamespace(id="TESTPROJ-7", title="finished"))
    discarded = SimpleNamespace(
        sprint="TESTPROJ Sprint 1", branch="sprint/TESTPROJ-Sprint-1", base="main", done_items=[done]
    )
    outcome = SimpleNamespace(run_state=None, sprint_close=None, worktree_close=None, discarded=discarded)
    config = SimpleNamespace(work_items=WorkItemsConfig(provider="youtrack", youtrack=make_config()))
    ctx = SimpleNamespace(resolution=None, project_root=Path("."), config=config)
    monkeypatch.setattr(decide_cmd.context, "build_context", lambda project=None: ctx)
    monkeypatch.setattr(decide_cmd.context, "resolve_run_id_for_change", lambda ctx, explicit: "run-1")
    monkeypatch.setattr(decide_cmd.gate_mod, "decide", lambda *args, **kwargs: outcome)
    monkeypatch.setattr(decide_cmd, "_closed_and_phase", lambda *args: (False, "p5"))

    exit_code = decide_cmd.run(["dec-1", "discard-sprint", "--json"])

    assert exit_code == 0
    report = json.loads(capsys.readouterr().out)["discarded"]
    assert report["provider"] == "youtrack"
    assert any("with the youtrack provider these items stay done in the tracker" in note for note in report["notes"])
    assert not any("keep their state" in note for note in report["notes"])


def test_decide_discard_sprint_without_finished_items_says_so():
    discarded = SimpleNamespace(sprint="S", branch="sprint/S", base="main", done_items=[])

    report = decide_cmd.discard_report(discarded, FilesWorkItemProvider)

    assert report["done_summary"] == "no item of the sprint is done in the tracker"


def test_decide_discard_sprint_does_not_print_control_characters_of_tracker_text():
    title = "evil\x1b[31m title"
    discarded = SimpleNamespace(
        sprint="S\x1b[0m",
        branch="sprint/S\x1b[0m",
        base="main",
        done_items=[SimpleNamespace(fields=SimpleNamespace(id="X-1", title=title))],
    )

    lines = decide_cmd.discard_lines(decide_cmd.discard_report(discarded, FilesWorkItemProvider))

    assert "\x1b" not in "\n".join(lines)


def test_the_decision_of_a_sprint_in_its_worktree_is_found_on_the_base_branch(tmp_path):
    project_root, decision_id = _p5_with_a_passed_gate(tmp_path)
    assert _git_out(project_root, "branch", "--show-current") == "main"

    result = run_ccpr(project_root, "decide", decision_id, "discard-sprint")

    assert result.returncode == 0, result.stderr
    assert "unknown decision" not in result.stderr


def _worktree_discard(done_items=()):
    return SimpleNamespace(
        sprint="APP Sprint 1", branch="sprint/APP-Sprint-1", base="main", done_items=list(done_items)
    )


def test_the_discard_of_a_sprint_in_its_worktree_says_the_worktree_went_and_the_items_keep_their_state():
    done = [SimpleNamespace(fields=SimpleNamespace(id="APP-7", title="finished"))]

    report = decide_cmd.discard_report(_worktree_discard(done), FilesWorkItemProvider, worktree=True)

    text = "\n".join(decide_cmd.discard_lines(report))
    assert "sprint APP Sprint 1 discarded: its worktree was removed and 'main' got only the decision commit" in text
    assert "sprint/APP-Sprint-1 was kept; deleting it is up to you" in text
    assert "with the files provider these items are committed on 'main' and keep their state" in text
    assert "reopen what should be built again" in text
    assert "APP-7" in text and "live on" not in text and "sprints.yml" not in text
    assert report["worktree"] is True and report["provider"] == "files"


def test_the_discard_of_a_sprint_in_its_worktree_with_the_youtrack_provider_keeps_the_tracker_note():
    report = decide_cmd.discard_report(_worktree_discard(), YouTrackWorkItemProvider, worktree=True)

    text = "\n".join(decide_cmd.discard_lines(report))
    assert (
        "with the youtrack provider these items stay done in the tracker; cleaning them up there is up to you" in text
    )
    assert "keep their state" not in text


def test_the_discard_of_a_sprint_on_the_main_checkout_keeps_its_report_as_it_was():
    report = decide_cmd.discard_report(_worktree_discard(), FilesWorkItemProvider)

    text = "\n".join(decide_cmd.discard_lines(report))
    assert "'main' is checked out and got no new commit" in text
    assert "these items live on sprint/APP-Sprint-1" in text
    assert report["worktree"] is False
