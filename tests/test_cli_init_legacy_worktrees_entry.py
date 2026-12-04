"""`ccpr init` writes no `permissions.additionalDirectories` entry into the user-local
`.claude/settings.local.json` and removes the one an older ccpr wrote for the sibling worktrees directory.
"""

import json
import subprocess
from pathlib import Path

import pytest

from _cli_engine_test_helpers import ccpr_argv, ccpr_env, init_repo

CCPR_ENV = ccpr_env(Path(__file__).resolve().parent.parent / "src")


def run_ccpr(project, *args):
    return subprocess.run(
        ccpr_argv(args[0], "--project", str(project), *args[1:]), capture_output=True, text=True, env=CCPR_ENV
    )


def _project(tmp_path):
    return init_repo(tmp_path / "project")


def _local(project):
    return project / ".claude" / "settings.local.json"


def _legacy(project):
    resolved = project.resolve()
    return str(resolved.parent / f"{resolved.name}.worktrees")


def _read(project):
    return json.loads(_local(project).read_text(encoding="utf-8"))


def test_init_writes_no_additional_directory_and_says_nothing_about_one(tmp_path):
    project = _project(tmp_path)

    result = run_ccpr(project, "init", "--non-interactive")

    assert result.returncode == 0, result.stderr
    assert "additionalDirectories" not in _read(project)["permissions"]
    assert "additionalDirectories" not in result.stdout


def test_init_removes_the_entry_for_the_old_sibling_directory_and_says_so(tmp_path):
    project = _project(tmp_path)
    _local(project).parent.mkdir()
    _local(project).write_text(
        json.dumps({"permissions": {"additionalDirectories": [_legacy(project)]}}), encoding="utf-8"
    )

    result = run_ccpr(project, "init", "--non-interactive")

    assert result.returncode == 0, result.stderr
    assert _read(project)["permissions"]["additionalDirectories"] == []
    removed = [line for line in result.stdout.splitlines() if "removed" in line and "additionalDirectories" in line]
    assert removed == [
        f"settings.local.json: removed {_legacy(project)} from permissions.additionalDirectories "
        "(worktrees now live in .ccpr-worktrees/ inside the project)"
    ]


def test_init_removes_the_entry_when_the_old_directory_is_a_symlink_written_in_its_real_form(tmp_path):
    project = _project(tmp_path)
    real = tmp_path / "real-worktrees"
    real.mkdir()
    (tmp_path / "project.worktrees").symlink_to(real)
    _local(project).parent.mkdir()
    _local(project).write_text(json.dumps({"permissions": {"additionalDirectories": [str(real)]}}), encoding="utf-8")

    result = run_ccpr(project, "init", "--non-interactive")

    assert result.returncode == 0, result.stderr
    assert _read(project)["permissions"]["additionalDirectories"] == []


def test_init_keeps_every_other_entry_key_and_value_of_an_existing_file(tmp_path):
    project = _project(tmp_path)
    _local(project).parent.mkdir()
    existing = {
        "env": {"A": "1"},
        "permissions": {
            "defaultMode": "auto",
            "additionalDirectories": ["/other", _legacy(project) + "-two", _legacy(project), "/another"],
        },
    }
    _local(project).write_text(json.dumps(existing), encoding="utf-8")

    result = run_ccpr(project, "init", "--non-interactive")

    assert result.returncode == 0, result.stderr
    written = _read(project)
    assert written["env"] == {"A": "1"}
    assert written["permissions"]["defaultMode"] == "auto"
    assert written["permissions"]["additionalDirectories"] == ["/other", _legacy(project) + "-two", "/another"]


def test_a_directory_next_to_the_project_with_another_name_is_not_ours_and_stays(tmp_path):
    project = _project(tmp_path)
    foreign = str((tmp_path / "other.worktrees").resolve())
    _local(project).parent.mkdir()
    _local(project).write_text(json.dumps({"permissions": {"additionalDirectories": [foreign]}}), encoding="utf-8")

    result = run_ccpr(project, "init", "--non-interactive")

    assert result.returncode == 0, result.stderr
    assert _read(project)["permissions"]["additionalDirectories"] == [foreign]
    assert "from permissions.additionalDirectories" not in result.stdout


def test_a_second_init_removes_nothing_and_says_nothing(tmp_path):
    project = _project(tmp_path)
    _local(project).parent.mkdir()
    _local(project).write_text(
        json.dumps({"permissions": {"additionalDirectories": [_legacy(project)]}}), encoding="utf-8"
    )
    run_ccpr(project, "init", "--non-interactive")
    before = _local(project).read_bytes()

    result = run_ccpr(project, "init", "--non-interactive")

    assert result.returncode == 0, result.stderr
    assert _local(project).read_bytes() == before
    assert "additionalDirectories" not in result.stdout


def test_a_settings_local_file_that_is_not_json_makes_init_fail_naming_it_and_leaves_it(tmp_path):
    project = _project(tmp_path)
    _local(project).parent.mkdir()
    _local(project).write_text("{not json", encoding="utf-8")

    result = run_ccpr(project, "init", "--non-interactive")

    assert result.returncode == 1
    assert str(_local(project)) in result.stderr and "invalid JSON" in result.stderr
    assert _local(project).read_text(encoding="utf-8") == "{not json"


def test_a_settings_local_file_that_is_a_symlink_makes_init_fail_and_its_target_is_left_alone(tmp_path):
    project = _project(tmp_path)
    target = tmp_path / "elsewhere.json"
    target.write_text("{}", encoding="utf-8")
    _local(project).parent.mkdir()
    _local(project).symlink_to(target)

    result = run_ccpr(project, "init", "--non-interactive")

    assert result.returncode == 1
    assert "symlink" in result.stderr
    assert target.read_text(encoding="utf-8") == "{}"


@pytest.mark.parametrize(
    "raw",
    [b"[]", b'{"permissions": []}', b'{"permissions": {"additionalDirectories": "x"}}', b"\xff\xfe"],
    ids=["not-an-object", "permissions-not-an-object", "directories-not-an-array", "not-utf8"],
)
def test_a_settings_local_file_init_cannot_merge_into_makes_it_exit_one_naming_it_and_writes_nothing(tmp_path, raw):
    project = _project(tmp_path)
    _local(project).parent.mkdir()
    _local(project).write_bytes(raw)

    result = run_ccpr(project, "init", "--non-interactive")

    assert result.returncode == 1
    assert str(_local(project)) in result.stderr
    assert _local(project).read_bytes() == raw
