"""Tests for `ccpr roadmap` (`ccpr.commands.roadmap_cmd`), IC-17: a
computed, read-only view of every milestone plus a trailing section for
open items that aren't assigned to one. Calls `roadmap_cmd.run()`
in-process against `--project <tmp_path>`, mirroring
`test_commands_workitem_cmd.py` -- no ccpr copy needed,
this command never touches a run.
"""

import json
import os
import sys
from datetime import date
from pathlib import Path

import pytest

from ccpr.commands import roadmap_cmd, workitem_cmd

from _cli_engine_test_helpers import init_repo

REPO_ROOT = Path(__file__).resolve().parent.parent

_ROOT_BYPASSES_PERMISSION_BITS = hasattr(os, "geteuid") and os.geteuid() == 0
skip_unless_permission_bits_apply = pytest.mark.skipif(
    sys.platform == "win32" or _ROOT_BYPASSES_PERMISSION_BITS,
    reason="POSIX directory permission bits, meaningless on Windows or as root",
)


@pytest.fixture
def project(tmp_path):
    init_repo(tmp_path)
    (tmp_path / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n", encoding="utf-8"
    )
    return tmp_path


def run_roadmap(project, *args, today=None, ccpr_root=REPO_ROOT):
    return roadmap_cmd.run(["--project", str(project), *args], today=today)


def add_item_json(project, *, title, type, priority, state="open", milestone=None, capsys):
    args = ["add", "--title", title, "--type", type, "--priority", priority, "--json", "--project", str(project)]
    if milestone is not None:
        args += ["--milestone", milestone]
    workitem_cmd.run_item(args)
    item = json.loads(capsys.readouterr().out)
    item_id = item["fields"]["id"]
    if state != "open":
        workitem_cmd.run_item(["set", item_id, "--state", state, "--project", str(project)])
        capsys.readouterr()  # discard the "set" command's own text output
    return item_id


def add_milestone(project, name, *, target=None, capsys):
    args = ["add", name, "--project", str(project)]
    if target is not None:
        args += ["--target", target]
    workitem_cmd.run_milestone(args)
    capsys.readouterr()  # discard -- callers that need the id use --json themselves


# -- setup / provider resolution ---------------------------------------------


def test_no_config_is_a_usage_error_naming_the_project_root(tmp_path, capsys):
    init_repo(tmp_path)
    (tmp_path / "sub").mkdir()

    exit_code = roadmap_cmd.run(["--project", str(tmp_path / "sub")])

    assert exit_code == 2
    err = capsys.readouterr().err
    assert "no ccpr.config.yml found" in err
    assert str(tmp_path) in err


def test_youtrack_provider_with_no_mapping_configured_is_an_engine_error(tmp_path, capsys):
    # IC-58: the youtrack provider is implemented, but an instance +
    # project alone isn't enough to construct it -- type/state/priority
    # mapping is required (see YouTrackWorkItemProvider's own
    # docstring), so this is still an engine-level "no usable provider"
    # error, just for a different concrete reason than before IC-58.
    init_repo(tmp_path)
    (tmp_path / "ccpr.config.yml").write_text(
        "version: 1\n"
        "work_items:\n"
        "  provider: youtrack\n"
        "  youtrack:\n"
        "    instance: tracker-1\n"
        "    project: CCP\n"
        "companion_level: phase\n",
        encoding="utf-8",
    )

    exit_code = roadmap_cmd.run(["--project", str(tmp_path)])

    assert exit_code == 1
    assert "type_map" in capsys.readouterr().err


# -- empty state ---------------------------------------------------------------


def test_roadmap_with_nothing_configured_is_still_ok(project, capsys):
    exit_code = run_roadmap(project)

    assert exit_code == 0
    out = capsys.readouterr().out
    assert "0 milestone(s)" in out
    assert "0 open item(s) without a milestone" in out


def test_roadmap_json_with_nothing_configured(project, capsys):
    exit_code = run_roadmap(project, "--json")

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload == {"milestones": [], "unassigned_open_items": []}


# -- milestones + open items ---------------------------------------------------


def test_roadmap_lists_an_open_item_under_its_milestone(project, capsys):
    add_milestone(project, "sprint-1", target="2099-01-01", capsys=capsys)
    add_item_json(project, title="Do the thing", type="task", priority="medium", milestone="sprint-1", capsys=capsys)

    exit_code = run_roadmap(project, "--json")

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload["milestones"]) == 1
    milestone_payload = payload["milestones"][0]
    assert milestone_payload["name"] == "sprint-1"
    assert milestone_payload["target"] == "2099-01-01"
    assert milestone_payload["counts"] == {"open": 1, "done": 0, "wont_do": 0, "total": 1}
    assert [i["title"] for i in milestone_payload["open_items"]] == ["Do the thing"]
    assert payload["unassigned_open_items"] == []


def test_roadmap_json_shows_whether_a_milestone_is_released(project, capsys):
    (project / ".ccpr-state").mkdir(exist_ok=True)
    (project / ".ccpr-state" / "milestones.yml").write_text(
        "milestones:\n  - name: v1\n    released: true\n  - name: v2\n", encoding="utf-8"
    )

    assert run_roadmap(project, "--json") == 0

    released = {m["name"]: m["released"] for m in json.loads(capsys.readouterr().out)["milestones"]}
    assert released == {"v1": True, "v2": False}


def test_roadmap_counts_done_and_wont_do_separately(project, capsys):
    add_milestone(project, "sprint-1", capsys=capsys)
    add_item_json(project, title="A", type="task", priority="low", state="done", milestone="sprint-1", capsys=capsys)
    add_item_json(
        project, title="B", type="task", priority="low", state="wont-do", milestone="sprint-1", capsys=capsys
    )
    add_item_json(project, title="C", type="task", priority="low", milestone="sprint-1", capsys=capsys)

    exit_code = run_roadmap(project, "--json")

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["milestones"][0]["counts"] == {"open": 1, "done": 1, "wont_do": 1, "total": 3}


def test_roadmap_counts_a_resolved_item_as_open_work(project, capsys):
    add_milestone(project, "sprint-1", capsys=capsys)
    add_item_json(
        project, title="A", type="task", priority="low", state="resolved", milestone="sprint-1", capsys=capsys
    )

    exit_code = run_roadmap(project, "--json")

    assert exit_code == 0
    milestone_payload = json.loads(capsys.readouterr().out)["milestones"][0]
    assert milestone_payload["counts"] == {"open": 1, "done": 0, "wont_do": 0, "total": 1}
    assert [i["title"] for i in milestone_payload["open_items"]] == ["A"]


def test_roadmap_counts_a_ready_item_as_open_work(project, capsys):
    add_milestone(project, "sprint-1", capsys=capsys)
    add_item_json(project, title="A", type="task", priority="low", state="ready", milestone="sprint-1", capsys=capsys)

    assert run_roadmap(project, "--json") == 0
    counts = json.loads(capsys.readouterr().out)["milestones"][0]["counts"]
    assert counts == {"open": 1, "done": 0, "wont_do": 0, "total": 1}


def test_roadmap_flags_an_overdue_milestone_with_open_items(project, capsys):
    add_milestone(project, "sprint-past", target="2020-01-01", capsys=capsys)
    add_item_json(
        project, title="Still open", type="task", priority="low", milestone="sprint-past", capsys=capsys
    )

    exit_code = run_roadmap(project, "--json", today=date(2026, 1, 1))

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["milestones"][0]["overdue"] is True


def test_roadmap_does_not_flag_a_past_milestone_with_no_open_items(project, capsys):
    add_milestone(project, "sprint-past", target="2020-01-01", capsys=capsys)
    add_item_json(
        project, title="Finished", type="task", priority="low", state="done", milestone="sprint-past", capsys=capsys
    )

    exit_code = run_roadmap(project, "--json", today=date(2026, 1, 1))

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["milestones"][0]["overdue"] is False


def test_roadmap_does_not_flag_a_milestone_with_no_target(project, capsys):
    add_milestone(project, "sprint-open-ended", capsys=capsys)
    add_item_json(
        project, title="X", type="task", priority="low", milestone="sprint-open-ended", capsys=capsys
    )

    exit_code = run_roadmap(project, "--json", today=date(2099, 1, 1))

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["milestones"][0]["overdue"] is False


# -- items without a milestone -------------------------------------------------


def test_roadmap_lists_open_items_without_a_milestone_in_the_trailing_section(project, capsys):
    add_item_json(project, title="Orphan", type="task", priority="low", capsys=capsys)

    exit_code = run_roadmap(project, "--json")

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["milestones"] == []
    assert [i["title"] for i in payload["unassigned_open_items"]] == ["Orphan"]


def test_roadmap_does_not_list_a_done_item_without_a_milestone(project, capsys):
    add_item_json(project, title="Orphan done", type="task", priority="low", state="done", capsys=capsys)

    exit_code = run_roadmap(project, "--json")

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["unassigned_open_items"] == []


def test_roadmap_text_output_mentions_the_milestone_and_open_item(project, capsys):
    add_milestone(project, "sprint-1", capsys=capsys)
    add_item_json(project, title="Do the thing", type="task", priority="medium", milestone="sprint-1", capsys=capsys)

    exit_code = run_roadmap(project)

    assert exit_code == 0
    out = capsys.readouterr().out
    assert "sprint-1" in out
    assert "Do the thing" in out


def test_roadmap_text_output_includes_the_milestone_description(project, capsys):
    add_milestone(project, "sprint-1", capsys=capsys)
    workitem_cmd.run_milestone(
        ["add", "sprint-2", "--description", "Second sprint", "--project", str(project)]
    )
    capsys.readouterr()

    exit_code = run_roadmap(project)

    assert exit_code == 0
    assert "Second sprint" in capsys.readouterr().out


# -- terminal safety (pentest MEDIUM-002) -------------------------------
#
# See test_commands_workitem_cmd.py's identical section docstring for
# why these are hostile: a milestone name/description and an item
# title are free text from the tracker, not generated by ccpr.

_HOSTILE = "sprint\x1b]0;pwned\x07-1\x1b[2K"


def test_roadmap_text_output_neutralises_a_hostile_milestone_name(project, capsys):
    add_milestone(project, _HOSTILE, capsys=capsys)

    exit_code = run_roadmap(project)

    assert exit_code == 0
    out = capsys.readouterr().out
    assert "\x1b" not in out
    assert "\x07" not in out


def test_roadmap_text_output_neutralises_a_hostile_item_title(project, capsys):
    add_milestone(project, "sprint-1", capsys=capsys)
    add_item_json(project, title=_HOSTILE, type="task", priority="medium", milestone="sprint-1", capsys=capsys)

    exit_code = run_roadmap(project)

    assert exit_code == 0
    out = capsys.readouterr().out
    assert "\x1b" not in out
    assert "\x07" not in out


def test_roadmap_text_output_neutralises_a_hostile_milestone_description(project, capsys):
    workitem_cmd.run_milestone(
        ["add", "sprint-2", "--description", _HOSTILE, "--project", str(project)]
    )
    capsys.readouterr()

    exit_code = run_roadmap(project)

    assert exit_code == 0
    out = capsys.readouterr().out
    assert "\x1b" not in out
    assert "\x07" not in out


def test_roadmap_text_output_neutralises_a_hostile_unassigned_item_title(project, capsys):
    add_item_json(project, title=_HOSTILE, type="task", priority="medium", capsys=capsys)

    exit_code = run_roadmap(project)

    assert exit_code == 0
    out = capsys.readouterr().out
    assert "\x1b" not in out
    assert "\x07" not in out


# -- unreachable store (IC-17 fix pass) --------------------------------------


@skip_unless_permission_bits_apply
def test_roadmap_on_a_permission_denied_store_fails_cleanly(project, capsys):
    state_dir = project / ".ccpr-state"
    (state_dir / "workitems").mkdir(parents=True)
    state_dir.chmod(0o000)
    try:
        exit_code = run_roadmap(project)
    finally:
        state_dir.chmod(0o700)

    err = capsys.readouterr().err
    assert exit_code == 1
    assert "Traceback" not in err
