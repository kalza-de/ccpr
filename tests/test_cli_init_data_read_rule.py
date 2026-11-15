"""`ccpr init` allows reading the ccpr data directory (step documents) in the user-local
`.claude/settings.local.json`, read-only, and in no committed file.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

from ccpr.install.run import run_init
from ccpr.paths import data_root

from _cli_engine_test_helpers import ccpr_argv, ccpr_env, git, init_repo

CCPR_ENV = ccpr_env(Path(__file__).resolve().parent.parent / "src")


def _project(tmp_path):
    return init_repo(tmp_path / "project")


def _local(project):
    return project / ".claude" / "settings.local.json"


def _permissions(project):
    return json.loads(_local(project).read_text(encoding="utf-8"))["permissions"]


def _rule(path):
    return f"Read(/{path}/**)"


def _run_cli(project):
    return subprocess.run(
        ccpr_argv("init", "--project", str(project), "--non-interactive"),
        capture_output=True,
        text=True,
        env=CCPR_ENV,
    )


def test_init_allows_reading_the_data_directory_and_says_so(tmp_path):
    project = _project(tmp_path)

    result = _run_cli(project)

    assert result.returncode == 0, result.stderr
    rule = _rule(os.path.realpath(data_root()))
    assert rule.startswith("Read(//")
    assert _permissions(project)["allow"] == [rule]
    assert f"settings.local.json: added {rule} to permissions.allow" in result.stdout


def test_the_data_directory_is_read_only_and_not_an_additional_directory(tmp_path):
    project = _project(tmp_path)

    _run_cli(project)

    permissions = _permissions(project)
    assert permissions["additionalDirectories"] == [str((tmp_path / "project.worktrees").resolve())]
    assert all(entry.startswith("Read(") for entry in permissions["allow"])


def test_a_second_init_leaves_the_file_as_it_is_and_says_the_rule_was_already_there(tmp_path):
    project = _project(tmp_path)
    _run_cli(project)
    before = _local(project).read_bytes()

    result = _run_cli(project)

    assert result.returncode == 0, result.stderr
    assert _local(project).read_bytes() == before
    rule = _rule(os.path.realpath(data_root()))
    assert f"settings.local.json: {rule} is already in permissions.allow" in result.stdout


def test_the_rule_is_in_no_file_init_writes_for_commit(tmp_path):
    project = _project(tmp_path)
    _run_cli(project)
    git(project, "add", "-A")

    committed = [name for name in git(project, "ls-files").split() if name != ".claude/settings.local.json"]
    assert ".claude/settings.json" in committed
    for name in committed:
        text = (project / name).read_text(encoding="utf-8", errors="replace")
        assert str(os.path.realpath(data_root())) not in text, name


def test_a_data_root_reached_through_a_symlink_gets_a_rule_for_the_link_and_one_for_its_target(tmp_path):
    project = _project(tmp_path)
    link = tmp_path / "link-to-data"
    link.symlink_to(os.path.realpath(data_root()))

    outcome = run_init(project=project, data_root=link, non_interactive=True)

    assert outcome.exit_code == 0, outcome.errors
    assert _permissions(project)["allow"] == [_rule(os.path.realpath(data_root())), _rule(link)]
    assert sum("to permissions.allow" in line for line in outcome.messages) == 2


def test_a_data_root_inside_the_project_gets_no_rule(tmp_path):
    project = _project(tmp_path)
    inside = project / "vendored-data"
    shutil.copytree(data_root(), inside)

    outcome = run_init(project=project, data_root=inside, non_interactive=True)

    assert outcome.exit_code == 0, outcome.errors
    assert "allow" not in _permissions(project)
    assert not any("permissions.allow" in line for line in outcome.messages)


def test_a_settings_local_file_with_an_allow_that_is_not_an_array_makes_init_fail_and_its_allow_is_left_as_it_was(
    tmp_path,
):
    project = _project(tmp_path)
    _local(project).parent.mkdir()
    _local(project).write_bytes(b'{"permissions": {"allow": "x"}}')

    result = _run_cli(project)

    assert result.returncode == 1
    assert str(_local(project)) in result.stderr and "permissions.allow: expected a JSON array" in result.stderr
    assert _permissions(project)["allow"] == "x"
