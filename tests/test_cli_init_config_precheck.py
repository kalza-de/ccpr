"""`ccpr init` refuses an existing `ccpr.config.yml` that is not a valid config
before it writes anything, through the real CLI entry point."""

import os
import subprocess
from pathlib import Path

import pytest

from _cli_engine_test_helpers import DEFAULT_CONFIG, ccpr_argv, ccpr_env, git, init_repo

REPO_ROOT = Path(__file__).resolve().parent.parent
CCPR_ENV = ccpr_env(REPO_ROOT / "src")
HINT = "nothing was written except a git init accepted in this run; repair ccpr.config.yml and run ccpr init again"
WRITTEN_BY_INIT = (".ccpr-state", ".ccpr-custom", ".claude", ".gitattributes")


def _run_init(project):
    return subprocess.run(
        ccpr_argv("init", "--project", str(project), "--non-interactive"),
        capture_output=True,
        text=True,
        env=CCPR_ENV,
    )


def _project(tmp_path):
    project = init_repo(tmp_path / "project")
    (project / ".gitignore").write_text("*.log\n", encoding="utf-8")
    git(project, "add", ".gitignore")
    git(project, "commit", "-q", "-m", "base")
    return project


def _assert_nothing_written(project, head_before):
    for name in WRITTEN_BY_INIT:
        assert not (project / name).exists(), name
    assert (project / ".gitignore").read_text(encoding="utf-8") == "*.log\n"
    assert git(project, "rev-parse", "HEAD") == head_before


def _assert_refused(result, project, head_before):
    assert result.returncode == 1, result.stderr
    assert "invalid ccpr.config.yml:" in result.stderr
    assert HINT in result.stderr.splitlines()[-1]
    _assert_nothing_written(project, head_before)


def test_a_config_that_is_a_directory_stops_init_before_anything_is_written(tmp_path):
    project = _project(tmp_path)
    (project / "ccpr.config.yml").mkdir()
    head_before = git(project, "rev-parse", "HEAD")

    result = _run_init(project)

    _assert_refused(result, project, head_before)
    assert "is not a regular file" in result.stderr


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read a mode 000 file")
def test_an_unreadable_config_stops_init_before_anything_is_written(tmp_path):
    project = _project(tmp_path)
    config = project / "ccpr.config.yml"
    config.write_text(DEFAULT_CONFIG, encoding="utf-8")
    config.chmod(0o000)
    head_before = git(project, "rev-parse", "HEAD")
    try:
        result = _run_init(project)
    finally:
        config.chmod(0o644)

    _assert_refused(result, project, head_before)


def test_a_config_with_invalid_yaml_stops_init_before_anything_is_written(tmp_path):
    project = _project(tmp_path)
    (project / "ccpr.config.yml").write_text("a: [\n", encoding="utf-8")
    head_before = git(project, "rev-parse", "HEAD")

    result = _run_init(project)

    _assert_refused(result, project, head_before)
    assert "invalid YAML" in result.stderr


def test_a_dangling_symlink_config_stops_init_before_anything_is_written(tmp_path):
    project = _project(tmp_path)
    (project / "ccpr.config.yml").symlink_to(tmp_path / "missing.yml")
    head_before = git(project, "rev-parse", "HEAD")

    result = _run_init(project)

    _assert_refused(result, project, head_before)


def test_the_way_out_named_in_the_message_lets_init_write_the_layout(tmp_path):
    project = _project(tmp_path)
    (project / "ccpr.config.yml").mkdir()
    head_before = git(project, "rev-parse", "HEAD")
    _assert_refused(_run_init(project), project, head_before)

    (project / "ccpr.config.yml").rmdir()
    (project / "ccpr.config.yml").write_text(DEFAULT_CONFIG, encoding="utf-8")
    result = _run_init(project)

    assert result.returncode == 0, result.stderr
    assert (project / ".ccpr-state" / "runs").is_dir()
    assert (project / ".claude" / "settings.json").is_file()


def test_a_symlink_to_a_valid_config_is_not_refused(tmp_path):
    project = _project(tmp_path)
    target = tmp_path / "elsewhere.yml"
    target.write_text(DEFAULT_CONFIG, encoding="utf-8")
    (project / "ccpr.config.yml").symlink_to(target)

    result = _run_init(project)

    assert "invalid ccpr.config.yml" not in result.stderr
    assert (project / ".ccpr-state" / "runs").is_dir()
    assert (project / ".claude" / "settings.json").is_file()
