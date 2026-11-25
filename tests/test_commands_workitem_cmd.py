"""Tests for `ccpr item add|show|list|set` and `ccpr milestone add|list`
(`ccpr.commands.workitem_cmd`). Calls `run_item()`/`run_milestone()`
in-process against `--project <tmp_path>`, mirroring
`test_commands_config_cmd.py` -- no ccpr copy needed,
these commands never touch a run.
"""

import dataclasses
import json
import os
import sys

import pytest

from _claiming_test_helpers import AssigneeProvider
from _sprint_test_helpers import add_sprint
from ccpr.commands import workitem_cmd
from ccpr.engine import workitems

from _cli_engine_test_helpers import init_repo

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


def run_item(project, subcommand, *args):
    return workitem_cmd.run_item([subcommand, "--project", str(project), *args])


def run_milestone(project, subcommand, *args):
    return workitem_cmd.run_milestone([subcommand, "--project", str(project), *args])


# -- setup / provider resolution -----------------------------------------


def test_no_config_is_a_usage_error_naming_the_project_root(tmp_path, capsys):
    init_repo(tmp_path)
    (tmp_path / "sub").mkdir()

    exit_code = workitem_cmd.run_item(["list", "--project", str(tmp_path / "sub")])

    assert exit_code == 2
    err = capsys.readouterr().err
    assert "no ccpr.config.yml found" in err
    assert str(tmp_path) in err


def test_item_set_setup_error_is_reported_before_the_nothing_to_update_check(tmp_path, capsys):
    # _setup() must run in the same relative position as every sibling
    # subcommand (right after argument parsing, before any field-flag
    # validation) -- otherwise the more fundamental "no config" problem
    # would be masked by the less useful "nothing to update" one.
    init_repo(tmp_path)
    exit_code = workitem_cmd.run_item(["set", "wi-a1b2c3", "--project", str(tmp_path)])

    assert exit_code == 2
    err = capsys.readouterr().err
    assert "ccpr.config.yml" in err
    assert "nothing to update" not in err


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
        "    project: DEMO\n"
        "companion_level: phase\n",
        encoding="utf-8",
    )

    exit_code = workitem_cmd.run_item(["list", "--project", str(tmp_path)])

    assert exit_code == 1
    assert "type_map" in capsys.readouterr().err


def test_unknown_item_subcommand_is_a_usage_error(project, capsys):
    with pytest.raises(SystemExit) as exc_info:
        run_item(project, "bogus")

    assert exc_info.value.code == 2
    assert "'bogus'" in capsys.readouterr().err


def test_unknown_milestone_subcommand_is_a_usage_error(project, capsys):
    with pytest.raises(SystemExit) as exc_info:
        run_milestone(project, "bogus")

    assert exc_info.value.code == 2


# -- item add ---------------------------------------------------------------


def test_item_add_creates_and_prints_the_item(project, capsys):
    exit_code = run_item(project, "add", "--title", "Add login form", "--type", "story", "--priority", "medium")

    assert exit_code == 0
    out = capsys.readouterr().out
    assert "Add login form" in out
    assert "wi-" in out


def test_item_add_json_output_is_parseable(project, capsys):
    exit_code = run_item(project, "add", "--title", "Fix crash", "--type", "bug", "--priority", "high", "--json")

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["fields"]["title"] == "Fix crash"
    assert payload["fields"]["type"] == "bug"


def test_item_add_with_body_file(project, tmp_path, capsys):
    body_file = tmp_path / "body.md"
    body_file.write_text("Steps to reproduce.\n", encoding="utf-8")

    exit_code = run_item(
        project, "add", "--title", "X", "--type", "task", "--priority", "low", "--body-file", str(body_file)
    )

    assert exit_code == 0
    assert "Steps to reproduce." in capsys.readouterr().out


def test_item_add_body_file_missing_is_a_usage_error(project, tmp_path, capsys):
    exit_code = run_item(
        project,
        "add",
        "--title",
        "X",
        "--type",
        "task",
        "--priority",
        "low",
        "--body-file",
        str(tmp_path / "does-not-exist.md"),
    )

    assert exit_code == 2
    assert "--body-file" in capsys.readouterr().err


def test_item_add_body_file_refuses_a_fifo(project, tmp_path, capsys):
    fifo_path = tmp_path / "body.fifo"
    os.mkfifo(fifo_path)

    exit_code = run_item(
        project, "add", "--title", "X", "--type", "task", "--priority", "low", "--body-file", str(fifo_path)
    )

    assert exit_code == 2
    assert "not a regular file" in capsys.readouterr().err


def test_item_add_body_file_over_the_size_cap_is_a_usage_error(project, tmp_path, capsys):
    body_file = tmp_path / "body.md"
    body_file.write_bytes(b"x" * (workitem_cmd._MAX_BODY_FILE_SIZE + 1))

    exit_code = run_item(
        project, "add", "--title", "X", "--type", "task", "--priority", "low", "--body-file", str(body_file)
    )

    assert exit_code == 2
    assert "cap" in capsys.readouterr().err


def test_item_add_body_file_at_exactly_the_size_cap_is_accepted(project, tmp_path, capsys):
    body_file = tmp_path / "body.md"
    body_file.write_bytes(b"x" * workitem_cmd._MAX_BODY_FILE_SIZE)

    exit_code = run_item(
        project, "add", "--title", "X", "--type", "task", "--priority", "low", "--body-file", str(body_file)
    )

    assert exit_code == 0


def test_item_add_body_file_refuses_a_symlink(project, tmp_path, capsys):
    real = tmp_path / "real.md"
    real.write_text("Steps to reproduce.\n", encoding="utf-8")
    link = tmp_path / "body.md"
    link.symlink_to(real)

    exit_code = run_item(
        project, "add", "--title", "X", "--type", "task", "--priority", "low", "--body-file", str(link)
    )

    assert exit_code == 2
    assert capsys.readouterr().err  # some clean usage-error message, no traceback


def _add_item(project, capsys, *extra):
    exit_code = run_item(project, "add", "--title", "A", "--type", "task", "--priority", "low", "--json", *extra)
    assert exit_code == 0
    return json.loads(capsys.readouterr().out)


def _item_count(project, capsys):
    assert run_item(project, "list", "--json") == 0
    return len(json.loads(capsys.readouterr().out))


def _spy_on_provider_write(monkeypatch, method_name):
    from unittest import mock

    from ccpr.engine.workitems.files import FilesWorkItemProvider

    spy = mock.Mock(name=method_name)
    monkeypatch.setattr(FilesWorkItemProvider, method_name, spy)
    return spy


@pytest.mark.parametrize("content", ["", " \n\t\n"], ids=["zero-byte", "whitespace-only"])
def test_item_set_empty_body_file_is_a_usage_error_and_keeps_the_body(project, tmp_path, capsys, content, monkeypatch):
    real = tmp_path / "real.md"
    real.write_text("Real body", encoding="utf-8")
    item_id = _add_item(project, capsys, "--body-file", str(real))["fields"]["id"]
    empty = tmp_path / "empty.md"
    empty.write_text(content, encoding="utf-8")
    update_item = _spy_on_provider_write(monkeypatch, "update_item")

    exit_code = run_item(project, "set", item_id, "--body-file", str(empty))

    update_item.assert_not_called()
    assert exit_code == workitem_cmd.context.EXIT_USAGE_ERROR
    err = capsys.readouterr().err
    assert f"--body-file {empty}: file is empty -- nothing written" in err
    assert run_item(project, "show", item_id, "--json") == 0
    assert json.loads(capsys.readouterr().out)["body"] == "Real body"


@pytest.mark.parametrize("content", ["", " \n\t\n"], ids=["zero-byte", "whitespace-only"])
def test_item_set_empty_body_file_with_other_fields_writes_nothing(project, tmp_path, capsys, content, monkeypatch):
    real = tmp_path / "real.md"
    real.write_text("Real body", encoding="utf-8")
    item = _add_item(project, capsys, "--body-file", str(real))
    item_id = item["fields"]["id"]
    empty = tmp_path / "empty.md"
    empty.write_text(content, encoding="utf-8")
    update_item = _spy_on_provider_write(monkeypatch, "update_item")

    exit_code = run_item(project, "set", item_id, "--title", "New title", "--body-file", str(empty))

    update_item.assert_not_called()
    assert exit_code == workitem_cmd.context.EXIT_USAGE_ERROR
    err = capsys.readouterr().err
    assert f"--body-file {empty}: file is empty -- nothing written" in err
    assert run_item(project, "show", item_id, "--json") == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["fields"]["title"] == "A"
    assert shown["body"] == "Real body"


@pytest.mark.parametrize("content", ["", " \n\t\n"], ids=["zero-byte", "whitespace-only"])
def test_item_add_empty_body_file_is_a_usage_error_and_creates_nothing(project, tmp_path, capsys, content, monkeypatch):
    empty = tmp_path / "empty.md"
    empty.write_text(content, encoding="utf-8")
    create_item = _spy_on_provider_write(monkeypatch, "create_item")

    exit_code = run_item(
        project, "add", "--title", "X", "--type", "task", "--priority", "low", "--body-file", str(empty)
    )

    create_item.assert_not_called()
    assert exit_code == workitem_cmd.context.EXIT_USAGE_ERROR
    err = capsys.readouterr().err
    assert f"--body-file {empty}: file is empty -- nothing created" in err
    assert "nothing written" not in err
    assert _item_count(project, capsys) == 0


def test_item_add_without_body_file_still_creates_an_empty_body_item(project, capsys):
    payload = _add_item(project, capsys)

    assert payload["body"] == ""


def test_item_add_rejects_unknown_type_at_the_flag(project, capsys):
    # argparse's own usage error (invalid choice) exits the process
    # directly, the same way every other engine command's parse_args()
    # does -- not caught/converted to a return value anywhere in this
    # codebase (see e.g. ccpr.commands.inbox_cmd).
    with pytest.raises(SystemExit) as exc_info:
        run_item(project, "add", "--title", "X", "--type", "feature", "--priority", "low")

    assert exc_info.value.code == 2


def test_item_add_with_a_dangling_parent_is_an_engine_error(project, capsys):
    exit_code = run_item(project, "add", "--title", "X", "--type", "task", "--priority", "low", "--parent", "wi-000000")

    assert exit_code == 1
    assert "wi-000000" in capsys.readouterr().err


# -- item show ----------------------------------------------------------


def test_item_show_unknown_id_is_an_engine_error(project, capsys):
    exit_code = run_item(project, "show", "wi-missing")

    assert exit_code == 1
    assert "wi-missing" in capsys.readouterr().err


def test_item_show_prints_the_created_item(project, capsys):
    run_item(project, "add", "--title", "X", "--type", "task", "--priority", "low", "--json")
    item_id = json.loads(capsys.readouterr().out)["fields"]["id"]

    exit_code = run_item(project, "show", item_id)

    assert exit_code == 0
    assert item_id in capsys.readouterr().out


# -- item list ------------------------------------------------------------


def test_item_list_on_empty_store(project, capsys):
    exit_code = run_item(project, "list")

    assert exit_code == 0
    assert "0 item(s)" in capsys.readouterr().out


def test_item_list_filters_by_state(project, capsys):
    run_item(project, "add", "--title", "A", "--type", "task", "--priority", "low")
    capsys.readouterr()

    run_item(project, "list", "--state", "done")

    assert "0 item(s)" in capsys.readouterr().out


def test_item_list_filters_by_milestone(project, capsys):
    run_milestone(project, "add", "v1")
    run_milestone(project, "add", "v2")
    capsys.readouterr()
    in_v1 = _add_item(project, capsys, "--milestone", "v1")["fields"]["id"]
    _add_item(project, capsys, "--milestone", "v2")

    assert run_item(project, "list", "--milestone", "v1", "--json") == 0

    assert [item["fields"]["id"] for item in json.loads(capsys.readouterr().out)] == [in_v1]


# -- item set -------------------------------------------------------------


def test_item_set_with_no_flags_is_a_usage_error(project, capsys):
    run_item(project, "add", "--title", "A", "--type", "task", "--priority", "low", "--json")
    item_id = json.loads(capsys.readouterr().out)["fields"]["id"]

    exit_code = run_item(project, "set", item_id)

    assert exit_code == 2
    assert "nothing to update" in capsys.readouterr().err


def test_item_set_updates_state(project, capsys):
    run_item(project, "add", "--title", "A", "--type", "task", "--priority", "low", "--json")
    item_id = json.loads(capsys.readouterr().out)["fields"]["id"]

    exit_code = run_item(project, "set", item_id, "--state", "in-progress", "--json")

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["fields"]["state"] == "in-progress"


def test_item_set_accepts_the_resolved_state(project, capsys):
    run_item(project, "add", "--title", "A", "--type", "task", "--priority", "low", "--json")
    item_id = json.loads(capsys.readouterr().out)["fields"]["id"]

    exit_code = run_item(project, "set", item_id, "--state", "resolved", "--json")

    assert exit_code == 0
    assert json.loads(capsys.readouterr().out)["fields"]["state"] == "resolved"


def test_item_set_accepts_the_ready_state(project, capsys):
    run_item(project, "add", "--title", "A", "--type", "task", "--priority", "low", "--json")
    item_id = json.loads(capsys.readouterr().out)["fields"]["id"]

    assert run_item(project, "set", item_id, "--state", "ready", "--json") == 0
    assert json.loads(capsys.readouterr().out)["fields"]["state"] == "ready"


def test_item_set_clear_parent(project, capsys):
    run_item(project, "add", "--title", "Epic", "--type", "epic", "--priority", "medium", "--json")
    epic_id = json.loads(capsys.readouterr().out)["fields"]["id"]
    run_item(
        project, "add", "--title", "Story", "--type", "story", "--priority", "medium", "--parent", epic_id, "--json"
    )
    story_id = json.loads(capsys.readouterr().out)["fields"]["id"]

    exit_code = run_item(project, "set", story_id, "--clear-parent", "--json")

    assert exit_code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["fields"]["parent"] is None


def test_item_set_parent_and_clear_parent_together_is_a_usage_error(project, capsys):
    exit_code = run_item(project, "set", "wi-anything", "--parent", "wi-000000", "--clear-parent")

    assert exit_code == 2


# -- depends_on -----------------------------------------------------------


def _add_item_id(project, capsys, *args):
    run_item(project, "add", "--title", "T", "--type", "task", "--priority", "low", "--json", *args)
    return json.loads(capsys.readouterr().out)["fields"]["id"]


def test_item_add_takes_repeatable_depends_on_flags(project, capsys):
    first = _add_item_id(project, capsys)
    second = _add_item_id(project, capsys)

    third = _add_item_id(project, capsys, "--depends-on", first, "--depends-on", second)

    run_item(project, "show", third, "--json")
    assert json.loads(capsys.readouterr().out)["fields"]["depends_on"] == [first, second]


def test_item_set_depends_on_replaces_the_whole_list_and_clear_depends_on_empties_it(project, capsys):
    first = _add_item_id(project, capsys)
    second = _add_item_id(project, capsys)
    third = _add_item_id(project, capsys, "--depends-on", first)

    assert run_item(project, "set", third, "--depends-on", second, "--json") == 0
    assert json.loads(capsys.readouterr().out)["fields"]["depends_on"] == [second]

    assert run_item(project, "set", third, "--clear-depends-on", "--json") == 0
    assert json.loads(capsys.readouterr().out)["fields"]["depends_on"] == []


def test_item_set_depends_on_and_clear_depends_on_together_is_a_usage_error(project):
    assert run_item(project, "set", "wi-anything", "--depends-on", "wi-000000", "--clear-depends-on") == 2


def test_item_set_a_dependency_cycle_is_an_engine_error(project, capsys):
    first = _add_item_id(project, capsys)
    second = _add_item_id(project, capsys, "--depends-on", first)

    exit_code = run_item(project, "set", first, "--depends-on", second)

    assert exit_code == 1
    assert "cycle" in capsys.readouterr().err


def test_item_show_and_list_display_the_dependencies(project, capsys):
    first = _add_item_id(project, capsys)
    second = _add_item_id(project, capsys, "--depends-on", first)

    run_item(project, "show", second)
    assert f"depends on: {first}" in capsys.readouterr().out

    run_item(project, "list")
    assert f"depends-on={first}" in capsys.readouterr().out


# -- terminal safety (pentest MEDIUM-002) ---------------------------------
#
# A work item's fields are free text controlled by whoever can create
# it on the tracker, not by this CLI's operator -- a hostile title/
# body containing a raw OSC/CSI escape sequence must never reach
# stdout verbatim when it's displayed. `\x1b]0;pwned\x07` (an OSC
# terminal-title spoof) and `\x1b[2K` (a CSI erase-current-line) are
# representative of both escape families (OSC terminated by BEL, CSI
# terminated by a letter).

_HOSTILE_TITLE = "Fix login\x1b]0;pwned\x07 bug\x1b[2K"


def test_item_add_neutralises_a_hostile_title(project, capsys):
    exit_code = run_item(project, "add", "--title", _HOSTILE_TITLE, "--type", "bug", "--priority", "high")

    assert exit_code == 0
    out = capsys.readouterr().out
    assert "\x1b" not in out
    assert "\x07" not in out
    assert "\\x1b" in out


def test_item_show_neutralises_a_hostile_title(project, capsys):
    run_item(project, "add", "--title", _HOSTILE_TITLE, "--type", "bug", "--priority", "high", "--json")
    item_id = json.loads(capsys.readouterr().out)["fields"]["id"]

    exit_code = run_item(project, "show", item_id)

    assert exit_code == 0
    out = capsys.readouterr().out
    assert "\x1b" not in out
    assert "\x07" not in out


def test_item_list_summary_line_neutralises_a_hostile_title(project, capsys):
    run_item(project, "add", "--title", _HOSTILE_TITLE, "--type", "bug", "--priority", "high")
    capsys.readouterr()

    exit_code = run_item(project, "list")

    assert exit_code == 0
    out = capsys.readouterr().out
    assert "\x1b" not in out
    assert "\x07" not in out


def test_item_add_neutralises_a_hostile_source(project, capsys):
    exit_code = run_item(
        project, "add", "--title", "X", "--type", "task", "--priority", "low", "--source", "\x1b[2Kfaked"
    )

    assert exit_code == 0
    assert "\x1b" not in capsys.readouterr().out


def test_item_add_body_keeps_newlines_but_neutralises_escape_sequences(project, tmp_path, capsys):
    body_file = tmp_path / "body.md"
    body_file.write_text("Line one\n\x1b]0;pwned\x07Line two\n", encoding="utf-8")

    exit_code = run_item(
        project, "add", "--title", "X", "--type", "task", "--priority", "low", "--body-file", str(body_file)
    )

    assert exit_code == 0
    out = capsys.readouterr().out
    assert "\x1b" not in out
    assert "\x07" not in out
    assert "Line one" in out
    assert "Line two" in out
    assert out.count("\n") > 1  # the body's own line breaks survive


def test_item_show_sanitizes_hostile_fix_version_names_in_the_error(project, capsys, monkeypatch):
    # Round 3 HIGH finding, concrete trigger: ccpr.engine.workitems.
    # youtrack._read_milestone() joins raw Fix-version names into a
    # WorkItemValidationError with no !r when an issue has more than
    # one -- a hostile Fix-version name reached "ccpr item show"'s
    # stderr unescaped via the plain print(f"...: error: {exc}") this
    # command used before every error print went through
    # context.print_error().
    from ccpr.engine.workitems.youtrack import YouTrackWorkItemProvider
    from ccpr.schema.config import YouTrackConfig

    def stub_request(url, *, token, method="GET", body=None, timeout=10):
        return {
            "idReadable": "TEST-1",
            "summary": "X",
            "description": "",
            "customFields": [
                {"name": "Type", "value": {"name": "Story"}},
                {"name": "State", "value": {"name": "Open"}},
                {"name": "Priority", "value": {"name": "Normal"}},
                {
                    "name": "Fix versions",
                    "value": [
                        {"name": "Sprint 1\x1b]0;pwned\x07"},
                        {"name": "Sprint 2\x1b[2K"},
                    ],
                },
            ],
            "links": [],
        }

    config = YouTrackConfig(
        instance="tracker-1",
        project="0-0",
        type_map={"epic": "Epic", "story": "Story", "bug": "Bug", "task": "Task"},
        state_map={"open": "Open", "in-progress": "In Progress", "done": "Fixed", "wont-do": "Won't fix"},
        priority_map={"critical": "Critical", "high": "High", "medium": "Normal", "low": "Low"},
    )
    provider = YouTrackWorkItemProvider(project, config, token="t", request_json=stub_request)
    monkeypatch.setattr(workitem_cmd.workitems, "get_provider", lambda *a, **k: provider)

    exit_code = run_item(project, "show", "TEST-1")

    assert exit_code != 0
    err = capsys.readouterr().err
    assert "\x1b" not in err
    assert "\x07" not in err


# -- milestone add / list ------------------------------------------------


def test_milestone_add_and_list(project, capsys):
    exit_code = run_milestone(project, "add", "Sprint 24", "--target", "2026-09-30")
    assert exit_code == 0
    capsys.readouterr()

    exit_code = run_milestone(project, "list")

    assert exit_code == 0
    assert "Sprint 24" in capsys.readouterr().out


def test_milestone_add_duplicate_is_an_engine_error(project, capsys):
    run_milestone(project, "add", "Sprint 24")
    capsys.readouterr()

    exit_code = run_milestone(project, "add", "Sprint 24")

    assert exit_code == 1
    assert "Sprint 24" in capsys.readouterr().err


def test_milestone_list_marks_a_released_milestone_and_json_has_the_key(project, capsys):
    (project / ".ccpr-state").mkdir(exist_ok=True)
    (project / ".ccpr-state" / "milestones.yml").write_text(
        "milestones:\n  - name: v1\n    released: true\n  - name: v2\n", encoding="utf-8"
    )

    assert run_milestone(project, "list") == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[1:] == ["  v1 [released]", "  v2"]

    assert run_milestone(project, "list", "--json") == 0
    by_name = {m["name"]: m for m in json.loads(capsys.readouterr().out)}
    assert by_name["v1"]["released"] is True
    assert by_name["v2"]["released"] is False


def test_milestone_release_marks_it_released_in_list(project, capsys):
    run_milestone(project, "add", "v1")
    capsys.readouterr()

    exit_code = run_milestone(project, "release", "v1")

    assert exit_code == 0
    assert capsys.readouterr().out == "v1 [released]\n"
    run_milestone(project, "list")
    assert capsys.readouterr().out.splitlines()[1:] == ["  v1 [released]"]


def test_milestone_release_json_prints_the_milestone(project, capsys):
    run_milestone(project, "add", "v1", "--target", "2030-01-01")
    capsys.readouterr()

    exit_code = run_milestone(project, "release", "v1", "--json")

    assert exit_code == 0
    assert json.loads(capsys.readouterr().out) == {
        "name": "v1",
        "target": "2030-01-01",
        "description": None,
        "released": True,
    }


def test_milestone_release_of_an_unknown_milestone_is_an_engine_error_and_writes_nothing(project, capsys):
    run_milestone(project, "add", "v1")
    capsys.readouterr()
    path = project / ".ccpr-state" / "milestones.yml"
    before = path.read_text(encoding="utf-8")

    exit_code = run_milestone(project, "release", "v9")

    assert exit_code == 1
    assert "unknown milestone 'v9'" in capsys.readouterr().err
    assert path.read_text(encoding="utf-8") == before


def test_milestone_release_of_a_released_milestone_is_an_engine_error_and_writes_nothing(project, capsys):
    run_milestone(project, "add", "v1")
    run_milestone(project, "release", "v1")
    capsys.readouterr()
    path = project / ".ccpr-state" / "milestones.yml"
    before = path.read_text(encoding="utf-8")

    exit_code = run_milestone(project, "release", "v1")

    assert exit_code == 1
    assert "milestone 'v1' is already released" in capsys.readouterr().err
    assert path.read_text(encoding="utf-8") == before


def test_milestone_release_with_youtrack_in_human_mode_exits_1_names_the_tracker_and_sends_no_request(
    project, capsys, monkeypatch
):
    from ccpr.engine.workitems.youtrack import YouTrackWorkItemProvider
    from ccpr.schema.config import YouTrackConfig

    requests = []

    def stub_request(url, *, token, method="GET", body=None, timeout=10):
        requests.append((method, url))
        return {}

    config = YouTrackConfig(
        instance="tracker-1",
        project="0-0",
        type_map={"epic": "Epic", "story": "Story", "bug": "Bug", "task": "Task"},
        state_map={"open": "Open", "in-progress": "In Progress", "done": "Fixed", "wont-do": "Won't fix"},
        priority_map={"critical": "Critical", "high": "High", "medium": "Normal", "low": "Low"},
        milestone_mode="human",
    )
    provider = YouTrackWorkItemProvider(project, config, token="t", request_json=stub_request)
    monkeypatch.setattr(workitem_cmd.workitems, "get_provider", lambda *a, **k: provider)

    exit_code = run_milestone(project, "release", "v1")

    assert exit_code == 1
    err = capsys.readouterr().err
    assert "milestone_mode: human" in err
    assert "mark the 'Fix versions' value as released directly in the tracker instead" in err
    assert requests == []


def test_milestone_release_is_not_a_read_only_command():
    from ccpr import cli

    assert "release" not in cli.READ_ONLY_SUBCOMMANDS["milestone"]


def test_milestone_list_on_empty_store(project, capsys):
    exit_code = run_milestone(project, "list")

    assert exit_code == 0
    assert "0 milestone(s)" in capsys.readouterr().out


# -- unreachable store (IC-17 fix pass) --------------------------------------


@skip_unless_permission_bits_apply
def test_item_list_on_a_permission_denied_store_fails_cleanly(project, capsys):
    state_dir = project / ".ccpr-state"
    (state_dir / "workitems").mkdir(parents=True)
    state_dir.chmod(0o000)
    try:
        exit_code = run_item(project, "list")
    finally:
        state_dir.chmod(0o700)

    err = capsys.readouterr().err
    assert exit_code == 1
    assert "Traceback" not in err


# -- sprints ---------------------------------------------------------------


def _add_task(project, *extra):
    exit_code = run_item(project, "add", "--title", "T", "--type", "task", "--priority", "low", "--json", *extra)
    return exit_code


def _new_sprint(project, name):
    from ccpr.engine.workitems.files import FilesWorkItemProvider

    add_sprint(FilesWorkItemProvider(project), name)


def test_item_add_with_a_known_sprint_stores_it(project, capsys):
    _new_sprint(project, "APP Sprint 1")

    exit_code = _add_task(project, "--sprint", "APP Sprint 1")

    assert exit_code == 0
    assert json.loads(capsys.readouterr().out)["fields"]["sprint"] == "APP Sprint 1"


def test_item_add_with_an_unknown_sprint_is_an_engine_error(project, capsys):
    exit_code = _add_task(project, "--sprint", "APP Sprint 9")

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "unknown sprint" in captured.err
    assert "Traceback" not in captured.err


def test_item_set_sprint_assigns_and_clear_sprint_removes_it(project, capsys):
    _new_sprint(project, "APP Sprint 1")
    _add_task(project)
    item_id = json.loads(capsys.readouterr().out)["fields"]["id"]

    assigned = run_item(project, "set", item_id, "--sprint", "APP Sprint 1", "--json")
    assigned_fields = json.loads(capsys.readouterr().out)["fields"]
    cleared = run_item(project, "set", item_id, "--clear-sprint", "--json")
    cleared_fields = json.loads(capsys.readouterr().out)["fields"]

    assert (assigned, cleared) == (0, 0)
    assert assigned_fields["sprint"] == "APP Sprint 1"
    assert cleared_fields["sprint"] is None


def test_item_set_with_an_unknown_sprint_is_an_engine_error(project, capsys):
    _add_task(project)
    item_id = json.loads(capsys.readouterr().out)["fields"]["id"]

    exit_code = run_item(project, "set", item_id, "--sprint", "APP Sprint 9")

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "unknown sprint" in captured.err


def test_item_set_sprint_and_clear_sprint_are_mutually_exclusive(project, capsys):
    exit_code = run_item(project, "set", "wi-a1b2c3", "--sprint", "APP Sprint 1", "--clear-sprint")

    assert exit_code == 2
    assert "mutually exclusive" in capsys.readouterr().err


def test_item_list_filters_by_sprint(project, capsys):
    _new_sprint(project, "APP Sprint 1")
    _new_sprint(project, "APP Sprint 2")
    _add_task(project, "--sprint", "APP Sprint 1")
    in_one = json.loads(capsys.readouterr().out)["fields"]["id"]
    _add_task(project, "--sprint", "APP Sprint 2")
    capsys.readouterr()
    _add_task(project)
    capsys.readouterr()

    exit_code = run_item(project, "list", "--sprint", "APP Sprint 1", "--json")

    assert exit_code == 0
    assert [i["fields"]["id"] for i in json.loads(capsys.readouterr().out)] == [in_one]


def test_item_show_and_list_print_the_sprint(project, capsys):
    _new_sprint(project, "APP Sprint 1")
    _add_task(project, "--sprint", "APP Sprint 1")
    item_id = json.loads(capsys.readouterr().out)["fields"]["id"]

    run_item(project, "show", item_id)
    shown = capsys.readouterr().out
    run_item(project, "list")
    listed = capsys.readouterr().out

    assert "sprint: APP Sprint 1" in shown
    assert "sprint=APP Sprint 1" in listed


def test_item_add_with_an_unknown_dependency_is_an_engine_error_naming_it(project, capsys):
    exit_code = run_item(
        project, "add", "--title", "X", "--type", "task", "--priority", "low", "--depends-on", "wi-000000"
    )

    assert exit_code == 1
    err = capsys.readouterr().err
    assert "unknown work item 'wi-000000'" in err and "other projects" in err


# -- ask / resolve / accept / reject ----------------------------------------


def _sprint_item(project, capsys, state):
    from ccpr.engine.workitems.files import FilesWorkItemProvider

    provider = FilesWorkItemProvider(project)
    add_sprint(provider, "T Sprint 1")
    item = provider.create_item(title="S", type="story", priority="low", state=state, sprint="T Sprint 1", body="B.\n")
    return item.fields.id


def test_item_ask_records_the_question_and_reopens_the_item(project, capsys):
    item_id = _sprint_item(project, capsys, "in-progress")

    assert run_item(project, "ask", item_id, "Which table?", "--json") == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["fields"]["state"] == "open"
    assert "## Open Questions" in payload["body"] and "Which table?" in payload["body"]


def test_item_ask_on_an_item_without_a_sprint_is_an_engine_error(project, capsys):
    run_item(project, "add", "--title", "A", "--type", "task", "--priority", "low", "--json")
    item_id = json.loads(capsys.readouterr().out)["fields"]["id"]

    assert run_item(project, "ask", item_id, "Why?") == 1
    assert "sprint" in capsys.readouterr().err


def test_item_ask_with_an_empty_question_is_an_engine_error(project, capsys):
    item_id = _sprint_item(project, capsys, "open")

    assert run_item(project, "ask", item_id, "  ") == 1


def test_item_note_appends_the_note_and_keeps_the_state(project, capsys):
    item_id = _sprint_item(project, capsys, "done")

    assert run_item(project, "note", item_id, "Points 1 and 4 superseded.", "--json") == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["fields"]["state"] == "done"
    assert payload["body"].startswith("B.\n\n- ")
    assert payload["body"].endswith(": Points 1 and 4 superseded.\n")


def test_item_note_prints_the_item_without_json(project, capsys):
    item_id = _sprint_item(project, capsys, "open")

    assert run_item(project, "note", item_id, "Remaining: point 2.") == 0
    assert "Remaining: point 2." in capsys.readouterr().out


def test_item_note_with_an_empty_text_is_an_engine_error_and_writes_nothing(project, capsys):
    from ccpr.engine.workitems.files import FilesWorkItemProvider

    item_id = _sprint_item(project, capsys, "open")

    assert run_item(project, "note", item_id, "  ") == 1
    assert FilesWorkItemProvider(project).get_item(item_id).body == "B.\n"


def test_item_note_on_an_unknown_item_is_an_engine_error(project, capsys):
    assert run_item(project, "note", "wi-000000", "Hi.") == 1
    assert "no work item" in capsys.readouterr().err


@pytest.mark.parametrize("subcommand", ["note", "ask"])
def test_item_note_and_ask_on_an_item_that_changes_on_every_read_fail_and_name_the_item(
    project, capsys, monkeypatch, subcommand
):
    from ccpr.engine import workitems
    from ccpr.engine.workitems.files import FilesWorkItemProvider
    from test_engine_itemflow import ChangingProvider

    item_id = _sprint_item(project, capsys, "in-progress")
    monkeypatch.setattr(
        workitems, "get_provider", lambda *a, **kw: ChangingProvider(FilesWorkItemProvider(project), times=None)
    )

    assert run_item(project, subcommand, item_id, "Late text.") == 1

    err = capsys.readouterr().err
    assert item_id in err
    assert "kept changing" in err
    assert "run the command again" in err
    assert "Late text." not in FilesWorkItemProvider(project).get_item(item_id).body


def test_item_resolve_accept_and_reject_walk_the_acceptance_path(project, capsys):
    item_id = _sprint_item(project, capsys, "in-progress")

    assert run_item(project, "resolve", item_id, "--json") == 0
    assert json.loads(capsys.readouterr().out)["fields"]["state"] == "resolved"

    assert run_item(project, "reject", item_id, "Criterion 2 fails.", "--json") == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["fields"]["state"] == "in-progress"
    assert "## Acceptance Log" in payload["body"] and "Criterion 2 fails." in payload["body"]

    run_item(project, "resolve", item_id)
    capsys.readouterr()
    assert run_item(project, "accept", item_id, "--json") == 0
    assert json.loads(capsys.readouterr().out)["fields"]["state"] == "done"


def test_item_resolve_from_the_wrong_state_is_an_engine_error(project, capsys):
    item_id = _sprint_item(project, capsys, "open")

    assert run_item(project, "resolve", item_id) == 1
    assert "in-progress" in capsys.readouterr().err


# -- item add: the hint for a missing epic / milestone ------------------------

HINT_PREFIX = "ccpr item add: hint: "


def _add_seed(project, capsys, *flags, title="Seed", type="task"):
    exit_code = run_item(project, "add", "--title", title, "--type", type, "--priority", "medium", "--json", *flags)
    assert exit_code == 0
    return json.loads(capsys.readouterr().out)["fields"]["id"]


def _add_epic(project, capsys, state="open"):
    return _add_seed(project, capsys, "--state", state, title="An epic", type="epic")


def _add_milestone(project, capsys, name, released=False):
    assert run_milestone(project, "add", name) == 0
    if released:
        assert run_milestone(project, "release", name) == 0
    capsys.readouterr()


def _add_plain(project, capsys, *flags, type="task"):
    """The new item's id and the whole stderr of `item add`."""
    exit_code = run_item(project, "add", "--title", "New one", "--type", type, "--priority", "low", "--json", *flags)
    assert exit_code == 0
    captured = capsys.readouterr()
    return json.loads(captured.out)["fields"]["id"], captured.err


def test_item_add_hint_names_both_fields_when_an_open_epic_and_an_unreleased_milestone_exist(project, capsys):
    _add_epic(project, capsys)
    _add_milestone(project, capsys, "0.6.0")

    new_id, err = _add_plain(project, capsys)

    assert err == (
        f"{HINT_PREFIX}{new_id} has no epic and no milestone; set them with "
        f"`ccpr item set {new_id} --parent <epic-id> --milestone <name>`\n"
    )


def test_item_add_hint_names_only_the_epic_when_no_milestone_is_unreleased(project, capsys):
    _add_epic(project, capsys)

    new_id, err = _add_plain(project, capsys)

    assert err == f"{HINT_PREFIX}{new_id} has no epic; set one with `ccpr item set {new_id} --parent <epic-id>`\n"


def test_item_add_hint_names_only_the_milestone_when_no_epic_is_open(project, capsys):
    _add_milestone(project, capsys, "0.6.0")

    new_id, err = _add_plain(project, capsys)

    assert err == (
        f"{HINT_PREFIX}{new_id} has no milestone; set one with `ccpr item set {new_id} --milestone <name>`\n"
    )


@pytest.mark.parametrize("epic_state", [None, "done", "wont-do"])
def test_item_add_hint_does_not_name_an_epic_when_none_is_open(project, capsys, epic_state):
    if epic_state is not None:
        _add_epic(project, capsys, state=epic_state)
    _add_milestone(project, capsys, "0.6.0")

    new_id, err = _add_plain(project, capsys)

    assert "epic" not in err
    assert "--parent" not in err
    assert "--milestone <name>" in err


def test_item_add_hint_does_not_name_a_milestone_when_only_a_released_one_exists(project, capsys):
    _add_epic(project, capsys)
    _add_milestone(project, capsys, "0.5.0", released=True)

    new_id, err = _add_plain(project, capsys)

    assert "milestone" not in err
    assert "--parent <epic-id>" in err


def test_item_add_prints_no_hint_when_there_is_neither_an_open_epic_nor_an_unreleased_milestone(project, capsys):
    _add_milestone(project, capsys, "0.5.0", released=True)

    new_id, err = _add_plain(project, capsys)

    assert err == ""


def test_item_add_with_a_parent_does_not_name_the_epic_and_does_not_read_the_items(project, capsys, monkeypatch):
    epic_id = _add_epic(project, capsys)
    _add_milestone(project, capsys, "0.6.0")
    listings = _spy_on_listings(monkeypatch)

    new_id, err = _add_plain(project, capsys, "--parent", epic_id)

    assert err == f"{HINT_PREFIX}{new_id} has no milestone; set one with `ccpr item set {new_id} --milestone <name>`\n"
    assert listings == ["list_milestones"]


def test_item_add_with_a_milestone_does_not_name_the_milestone_and_does_not_read_the_milestones(
    project, capsys, monkeypatch
):
    _add_epic(project, capsys)
    _add_milestone(project, capsys, "0.6.0")
    listings = _spy_on_listings(monkeypatch)

    new_id, err = _add_plain(project, capsys, "--milestone", "0.6.0")

    assert err == f"{HINT_PREFIX}{new_id} has no epic; set one with `ccpr item set {new_id} --parent <epic-id>`\n"
    assert listings == ["list_items"]


def test_item_add_with_both_fields_prints_no_hint_and_reads_nothing(project, capsys, monkeypatch):
    epic_id = _add_epic(project, capsys)
    _add_milestone(project, capsys, "0.6.0")
    listings = _spy_on_listings(monkeypatch)

    new_id, err = _add_plain(project, capsys, "--parent", epic_id, "--milestone", "0.6.0")

    assert err == ""
    assert listings == []


def test_item_add_of_an_epic_prints_no_hint_and_reads_nothing(project, capsys, monkeypatch):
    _add_epic(project, capsys)
    _add_milestone(project, capsys, "0.6.0")
    listings = _spy_on_listings(monkeypatch)

    new_id, err = _add_plain(project, capsys, type="epic")

    assert err == ""
    assert listings == []


def test_item_add_json_stdout_is_only_the_item_and_the_hint_goes_to_stderr(project, capsys):
    _add_epic(project, capsys)
    _add_milestone(project, capsys, "0.6.0")

    assert run_item(project, "add", "--title", "Same", "--type", "task", "--priority", "low", "--json") == 0
    added = capsys.readouterr()
    new_id = json.loads(added.out)["fields"]["id"]
    assert run_item(project, "show", new_id, "--json") == 0
    shown = capsys.readouterr()

    assert added.err.startswith(HINT_PREFIX)
    assert json.loads(added.out) == json.loads(shown.out)
    assert added.out == shown.out


def test_item_add_plain_stdout_is_unchanged_by_the_hint(project, capsys):
    _add_epic(project, capsys)

    assert run_item(project, "add", "--title", "Plain", "--type", "task", "--priority", "low") == 0
    captured = capsys.readouterr()

    assert captured.err.startswith(HINT_PREFIX)
    assert HINT_PREFIX not in captured.out
    assert captured.out.startswith("wi-")


def test_item_add_with_a_failing_item_listing_still_succeeds_without_a_hint(project, capsys, monkeypatch):
    from ccpr.engine.workitems.files import FilesWorkItemProvider

    _add_epic(project, capsys)
    _add_milestone(project, capsys, "0.6.0")

    def broken(self, **kwargs):
        raise RuntimeError("tracker unreachable")

    with monkeypatch.context() as m:
        m.setattr(FilesWorkItemProvider, "list_items", broken)
        exit_code = run_item(project, "add", "--title", "Kept", "--type", "task", "--priority", "low", "--json")

    assert exit_code == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    created = json.loads(captured.out)["fields"]
    assert created["title"] == "Kept"
    assert run_item(project, "show", created["id"]) == 0


def test_item_add_with_a_failing_milestone_listing_still_succeeds_without_a_hint(project, capsys, monkeypatch):
    from ccpr.engine.workitems.files import FilesWorkItemProvider

    _add_epic(project, capsys)
    _add_milestone(project, capsys, "0.6.0")

    def broken(self):
        raise RuntimeError("tracker unreachable")

    with monkeypatch.context() as m:
        m.setattr(FilesWorkItemProvider, "list_milestones", broken)
        exit_code = run_item(project, "add", "--title", "Kept", "--type", "task", "--priority", "low", "--json")

    assert exit_code == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    created = json.loads(captured.out)["fields"]
    assert created["title"] == "Kept"
    assert run_item(project, "show", created["id"]) == 0


class _BrokenPipeStderr:
    def write(self, text):
        raise BrokenPipeError("stderr pipe closed")

    def flush(self):
        raise BrokenPipeError("stderr pipe closed")


def _closed_stderr():
    import io

    stream = io.StringIO()
    stream.close()
    return stream


@pytest.mark.parametrize("make_stderr", [_BrokenPipeStderr, _closed_stderr], ids=["broken-pipe", "closed-stream"])
def test_item_add_whose_hint_cannot_be_printed_still_succeeds_with_the_item_created(
    project, capsys, monkeypatch, make_stderr
):
    _add_epic(project, capsys)
    _add_milestone(project, capsys, "0.6.0")
    with monkeypatch.context() as m:
        m.setattr(sys, "stderr", make_stderr())
        exit_code = run_item(project, "add", "--title", "Kept", "--type", "task", "--priority", "low", "--json")

    assert exit_code == 0
    created = json.loads(capsys.readouterr().out)["fields"]
    assert created["title"] == "Kept"
    assert run_item(project, "show", created["id"]) == 0


def test_item_add_hint_sanitizes_the_new_id(project, capsys, monkeypatch):
    _add_epic(project, capsys)
    from ccpr.engine.workitems.files import FilesWorkItemProvider

    real = FilesWorkItemProvider.create_item

    def hostile(self, **kwargs):
        item = real(self, **kwargs)
        item.fields.id = "wi-1\x1b[2K"
        return item

    monkeypatch.setattr(FilesWorkItemProvider, "create_item", hostile)

    assert run_item(project, "add", "--title", "T", "--type", "task", "--priority", "low") == 0

    assert "\x1b" not in capsys.readouterr().err


def test_item_add_hint_way_out_sets_the_epic_and_the_milestone(project, capsys):
    import shlex
    import re

    from ccpr import cli

    epic_id = _add_epic(project, capsys)
    _add_milestone(project, capsys, "0.6.0")
    new_id, err = _add_plain(project, capsys)
    command = re.search(r"`([^`]+)`", err).group(1)
    words = shlex.split(command.replace("<epic-id>", epic_id).replace("<name>", "0.6.0"))
    assert words[:3] == ["ccpr", "item", "set"]

    exit_code = cli.main([*words[1:], "--project", str(project)])

    assert exit_code == 0
    capsys.readouterr()
    assert run_item(project, "show", new_id, "--json") == 0
    fields = json.loads(capsys.readouterr().out)["fields"]
    assert fields["parent"] == epic_id
    assert fields["milestone"] == "0.6.0"


def _spy_on_listings(monkeypatch):
    from ccpr.engine.workitems.files import FilesWorkItemProvider

    calls = []
    real_items, real_milestones = FilesWorkItemProvider.list_items, FilesWorkItemProvider.list_milestones

    def spy_items(self, **kwargs):
        calls.append("list_items")
        return real_items(self, **kwargs)

    def spy_milestones(self):
        calls.append("list_milestones")
        return real_milestones(self)

    monkeypatch.setattr(FilesWorkItemProvider, "list_items", spy_items)
    monkeypatch.setattr(FilesWorkItemProvider, "list_milestones", spy_milestones)
    return calls


# -- item add: the hint and the providers ---------------------------------------


def _youtrack_project_and_tracker(project, monkeypatch):
    from ccpr.engine.workitems.youtrack import YouTrackWorkItemProvider
    from _youtrack_fake import _FakeYouTrack, make_config

    tracker = _FakeYouTrack()
    provider = YouTrackWorkItemProvider(project, make_config(), token=tracker.token, request_json=tracker)
    monkeypatch.setattr(workitem_cmd.workitems, "get_provider", lambda *a, **k: provider)
    return provider, tracker


def _youtrack_project(project, monkeypatch):
    return _youtrack_project_and_tracker(project, monkeypatch)[0]


def test_item_add_without_epic_or_milestone_is_created_under_the_files_provider(project, capsys):
    new_id, err = _add_plain(project, capsys)

    assert err == ""
    assert run_item(project, "show", new_id) == 0


def test_item_add_without_epic_or_milestone_is_created_under_the_youtrack_provider(project, capsys, monkeypatch):
    _youtrack_project(project, monkeypatch)

    new_id, err = _add_plain(project, capsys)

    assert err == ""
    assert run_item(project, "show", new_id) == 0


def test_item_add_hint_under_the_youtrack_provider_names_both_fields(project, capsys, monkeypatch):
    provider = _youtrack_project(project, monkeypatch)
    provider.create_item(title="An epic", type="epic", priority="medium")
    provider.create_milestone("0.6.0")

    new_id, err = _add_plain(project, capsys)

    assert err == (
        f"{HINT_PREFIX}{new_id} has no epic and no milestone; set them with "
        f"`ccpr item set {new_id} --parent <epic-id> --milestone <name>`\n"
    )
    assert run_item(project, "show", new_id) == 0


@pytest.mark.parametrize(
    "basic_fields",
    [
        pytest.param({"type_name": "Bug-ish"}, id="tracker-value-without-a-mapping"),
        pytest.param({"versions": ["0.5.0", "0.6.0"]}, id="two-fix-versions"),
    ],
)
def test_item_add_under_the_youtrack_provider_with_an_unreadable_issue_is_created_without_a_hint(
    project, capsys, monkeypatch, basic_fields
):
    from _youtrack_fake import _basic_fields

    provider, tracker = _youtrack_project_and_tracker(project, monkeypatch)
    tracker.seed_issue("TEST-900", summary="Defective", **_basic_fields(**basic_fields))
    provider.create_milestone("0.6.0")
    created_before = set(tracker.issues)

    exit_code = run_item(project, "add", "--title", "Kept", "--type", "task", "--priority", "low", "--json")

    assert exit_code == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    created = json.loads(captured.out)["fields"]
    assert created["title"] == "Kept"
    assert set(tracker.issues) - created_before == {created["id"]}


@pytest.mark.parametrize(
    "basic_fields, cause",
    [
        pytest.param({"type_name": "Bug-ish"}, "has no ccpr mapping for tracker Type value 'Bug-ish'", id="no-mapping"),
        pytest.param(
            {"versions": ["0.5.0", "0.6.0"]}, "has more than one value in 'Fix versions'", id="two-fix-versions"
        ),
    ],
)
def test_item_list_under_the_youtrack_provider_fails_and_names_the_unreadable_issue(
    project, capsys, monkeypatch, basic_fields, cause
):
    from _youtrack_fake import _basic_fields

    _, tracker = _youtrack_project_and_tracker(project, monkeypatch)
    tracker.seed_issue("TEST-900", summary="Defective", **_basic_fields(**basic_fields))

    exit_code = run_item(project, "list")

    assert exit_code != 0
    captured = capsys.readouterr()
    assert "'TEST-900'" in captured.err
    assert cause in captured.err


# ------------------------------------------------- assignee in item show/list (IC-396)


class _ListingAssigneeProvider(AssigneeProvider):
    """The shared double only applies assignees in `get_item`; `list_items` needs them too."""

    def list_items(self, **filters):
        return [
            dataclasses.replace(item, assignee=self.assignees.get(item.fields.id))
            for item in super().list_items(**filters)
        ]


@pytest.fixture
def tracker(project, monkeypatch):
    provider = _ListingAssigneeProvider(project)
    monkeypatch.setattr(workitems, "get_provider", lambda project_root, config, **_: provider)
    return provider


def _add_tracked_item(tracker, *, assignee=None):
    item_id = tracker.create_item(title="an item", type="bug", priority="medium").fields.id
    if assignee is not None:
        tracker.assignees[item_id] = assignee
    return item_id


def test_item_show_prints_the_assignee_when_set(project, tracker, capsys):
    item_id = _add_tracked_item(tracker, assignee="jdoe")

    assert run_item(project, "show", item_id) == 0

    assert "  assignee: jdoe\n" in capsys.readouterr().out


def test_item_show_prints_nothing_about_assignee_when_unassigned(project, capsys):
    run_item(project, "add", "--title", "an item", "--type", "bug", "--priority", "medium", "--json")
    item_id = json.loads(capsys.readouterr().out)["fields"]["id"]

    assert run_item(project, "show", item_id) == 0

    assert "assignee" not in capsys.readouterr().out


@pytest.mark.parametrize("assignee", ["jdoe", None])
def test_item_show_json_carries_assignee_key(project, tracker, capsys, assignee):
    item_id = _add_tracked_item(tracker, assignee=assignee)

    assert run_item(project, "show", item_id, "--json") == 0

    payload = json.loads(capsys.readouterr().out)
    assert payload["assignee"] == assignee


def test_item_list_json_carries_assignee_key(project, tracker, capsys):
    assigned = _add_tracked_item(tracker, assignee="jdoe")
    unassigned = _add_tracked_item(tracker)

    assert run_item(project, "list", "--json") == 0

    by_id = {entry["fields"]["id"]: entry for entry in json.loads(capsys.readouterr().out)}
    assert by_id[assigned]["assignee"] == "jdoe"
    assert by_id[unassigned]["assignee"] is None


def test_item_list_summary_line_shows_assignee_when_set(project, tracker, capsys):
    assigned = _add_tracked_item(tracker, assignee="jdoe")
    unassigned = _add_tracked_item(tracker)

    assert run_item(project, "list") == 0

    lines = {line.split()[0]: line for line in capsys.readouterr().out.splitlines()[1:]}
    assert "assignee=jdoe" in lines[assigned]
    assert "assignee" not in lines[unassigned]


@pytest.mark.parametrize("subcommand", ["show", "list"])
def test_item_show_and_list_sanitize_a_hostile_assignee(project, tracker, capsys, subcommand):
    item_id = _add_tracked_item(tracker, assignee="evil\x1b[31mred")
    args = [item_id] if subcommand == "show" else []

    assert run_item(project, subcommand, *args) == 0

    out = capsys.readouterr().out
    assert "\x1b" not in out
    assert "assignee" in out
