"""`ccpr init` permits the worktrees directory in the user-local `.claude/settings.local.json`,
and in no committed file.
"""

import json
import subprocess
from pathlib import Path

import pytest

from ccpr.engine.worktrees import worktrees_dir

from _cli_engine_test_helpers import ccpr_argv, ccpr_env, git, init_repo

CCPR_ENV = ccpr_env(Path(__file__).resolve().parent.parent / "src")


def run_ccpr(project, *args):
    return subprocess.run(
        ccpr_argv(args[0], "--project", str(project), *args[1:]), capture_output=True, text=True, env=CCPR_ENV
    )


def _project(tmp_path):
    return init_repo(tmp_path / "project")


def _local(project):
    return project / ".claude" / "settings.local.json"


def _directories(project):
    return json.loads(_local(project).read_text(encoding="utf-8"))["permissions"]["additionalDirectories"]


def test_init_creates_settings_local_json_with_the_worktrees_directory_and_says_so(tmp_path):
    project = _project(tmp_path)

    result = run_ccpr(project, "init", "--non-interactive")

    assert result.returncode == 0, result.stderr
    assert _directories(project) == [str(worktrees_dir(project))]
    assert f"settings.local.json: added {worktrees_dir(project)} to permissions.additionalDirectories" in result.stdout


def test_the_directory_is_the_absolute_sibling_of_the_project(tmp_path):
    project = _project(tmp_path)

    run_ccpr(project, "init", "--non-interactive")

    (entry,) = _directories(project)
    assert entry == str((tmp_path / "project.worktrees").resolve())


def test_a_second_init_leaves_the_file_as_it_is_and_says_the_directory_was_already_there(tmp_path):
    project = _project(tmp_path)
    run_ccpr(project, "init", "--non-interactive")
    before = _local(project).read_bytes()

    result = run_ccpr(project, "init", "--non-interactive")

    assert result.returncode == 0, result.stderr
    assert _local(project).read_bytes() == before
    assert f"settings.local.json: {worktrees_dir(project)} is already in permissions.additionalDirectories" in (
        result.stdout
    )


def test_init_keeps_every_other_key_and_entry_of_an_existing_file(tmp_path):
    project = _project(tmp_path)
    _local(project).parent.mkdir()
    existing = {"env": {"A": "1"}, "permissions": {"defaultMode": "auto", "additionalDirectories": ["/other"]}}
    _local(project).write_text(json.dumps(existing), encoding="utf-8")

    result = run_ccpr(project, "init", "--non-interactive")

    assert result.returncode == 0, result.stderr
    written = json.loads(_local(project).read_text(encoding="utf-8"))
    assert written["env"] == {"A": "1"}
    assert written["permissions"]["defaultMode"] == "auto"
    assert written["permissions"]["additionalDirectories"] == ["/other", str(worktrees_dir(project))]


def test_the_directory_is_in_no_file_init_writes_for_commit(tmp_path):
    project = _project(tmp_path)
    run_ccpr(project, "init", "--non-interactive")
    git(project, "add", "-A")

    committed_candidates = [name for name in git(project, "ls-files").split() if name != ".claude/settings.local.json"]
    assert ".claude/settings.json" in committed_candidates
    for name in committed_candidates:
        text = (project / name).read_text(encoding="utf-8", errors="replace")
        assert str(worktrees_dir(project)) not in text, name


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
