"""`ccpr decide <id> discard-sprint` through the real entry point: what it tells the
human about the kept branch, the finished items and the tracker.
"""

import json
from types import SimpleNamespace

from _cli_engine_test_helpers import run_ccpr
from ccpr.commands import decide_cmd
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


def test_decide_discard_sprint_says_what_was_kept_and_which_items_are_done(tmp_path):
    project_root, decision_id = _p5_with_a_passed_gate(tmp_path)
    sprint_branch = _git_out(project_root, "branch", "--show-current")
    base_tip = _git_out(project_root, "rev-parse", "main")
    item = _item_id(project_root)

    result = run_ccpr(project_root, "decide", decision_id, "discard-sprint")

    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert f"{sprint_branch} was kept; deleting it is up to you" in out
    assert "1 item(s) of the sprint already done in the tracker:" in out and item in out
    assert "with the files provider these items live on " + sprint_branch in out
    assert ".ccpr-state/sprints.yml stays on 'main'" in out
    assert "youtrack" not in out
    assert _git_out(project_root, "branch", "--show-current") == "main"
    assert _git_out(project_root, "rev-parse", "main") == base_tip
    assert _git_out(project_root, "branch", "--list", sprint_branch).strip() != ""


def test_decide_discard_sprint_json_names_the_branch_the_items_and_the_provider(tmp_path):
    project_root, decision_id = _p5_with_a_passed_gate(tmp_path)
    sprint_branch = _git_out(project_root, "branch", "--show-current")
    item = _item_id(project_root)

    result = run_ccpr(project_root, "decide", decision_id, "discard-sprint", "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    discarded = payload["discarded"]
    assert discarded["branch"] == sprint_branch and discarded["base"] == "main"
    assert discarded["branch_kept"] is True
    assert discarded["provider"] == "files"
    assert [entry["id"] for entry in discarded["done_items"]] == [item]
    assert any("sprints.yml" in note for note in discarded["notes"])
    assert not any("stay done in the tracker" in note for note in discarded["notes"])
    assert "sprint_close" in payload and payload["sprint_close"] is None


def test_decide_discard_sprint_with_the_youtrack_provider_says_the_items_stay_done_in_the_tracker():
    discarded = SimpleNamespace(
        sprint="TESTPROJ Sprint 1",
        branch="sprint/TESTPROJ-Sprint-1",
        base="main",
        done_items=[SimpleNamespace(fields=SimpleNamespace(id="TESTPROJ-7", title="finished"))],
    )

    report = decide_cmd.discard_report(discarded, "youtrack")

    text = "\n".join(decide_cmd.discard_lines(report))
    assert (
        "with the youtrack provider these items stay done in the tracker; cleaning them up there is up to you" in text
    )
    assert "TESTPROJ-7" in text
    assert "sprints.yml" not in text
    assert report["provider"] == "youtrack"


def test_decide_discard_sprint_without_finished_items_says_so():
    discarded = SimpleNamespace(sprint="S", branch="sprint/S", base="main", done_items=[])

    report = decide_cmd.discard_report(discarded, "files")

    assert report["done_summary"] == "no item of the sprint is done in the tracker"


def test_decide_discard_sprint_does_not_print_control_characters_of_tracker_text():
    title = "evil\x1b[31m title"
    discarded = SimpleNamespace(
        sprint="S\x1b[0m",
        branch="sprint/S\x1b[0m",
        base="main",
        done_items=[SimpleNamespace(fields=SimpleNamespace(id="X-1", title=title))],
    )

    lines = decide_cmd.discard_lines(decide_cmd.discard_report(discarded, "files"))

    assert "\x1b" not in "\n".join(lines)


def test_decide_on_the_base_branch_names_the_sprint_branch_and_says_to_check_it_out(tmp_path):
    project_root, decision_id = _p5_with_a_passed_gate(tmp_path)
    sprint_branch = _git_out(project_root, "branch", "--show-current")
    _git_out(project_root, "checkout", "-q", "main")

    result = run_ccpr(project_root, "decide", decision_id, "discard-sprint")

    assert result.returncode == 1
    assert f"unknown decision {decision_id!r}" in result.stderr
    assert f"git checkout {sprint_branch}" in result.stderr
    assert _git_out(project_root, "branch", "--show-current") == "main"
