"""End-to-end tests for `ccpr config detect|write|show`, run via the
real `python -m ccpr` entry point as a subprocess -- exercising the actual
CLI wiring (subcommand dispatch, exit codes, --json output), not just
`ccpr.commands.config_cmd` directly (see test_commands_config_cmd.py
for the deeper in-process cases).
"""

import json
import os
import subprocess
from pathlib import Path

from _cli_engine_test_helpers import ccpr_argv, ccpr_env

REPO_ROOT = Path(__file__).resolve().parent.parent
CCPR_ENV = ccpr_env(REPO_ROOT / "src")


def run_ccpr(*args):
    return subprocess.run(
        ccpr_argv(*args),
        capture_output=True,
        text=True,
        env=CCPR_ENV,
    )


def _init_git_repo(path):
    subprocess.run(["git", "init"], cwd=path, check=True, capture_output=True, text=True)


def test_config_detect_via_the_real_entry_point(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    (project / "go.mod").write_text("module x\n\ngo 1.21\n", encoding="utf-8")

    result = run_ccpr("config", "detect", "--project", str(project), "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["languages"] == ["go"]


def test_config_write_then_show_round_trip_via_the_real_entry_point(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)

    answers = project / "answers.yml"
    answers.write_text("work_items:\n  provider: files\ncompanion_level: exceptions\n", encoding="utf-8")

    written = run_ccpr("config", "write", "--project", str(project), "--answers", str(answers))
    assert written.returncode == 0, written.stderr
    assert (project / "ccpr.config.yml").is_file()

    shown = run_ccpr("config", "show", "--project", str(project), "--json")
    assert shown.returncode == 0, shown.stderr
    payload = json.loads(shown.stdout)
    assert payload["exists"] is True
    assert payload["config"]["companion_level"] == "exceptions"


def test_config_with_no_subcommand_is_a_usage_error(tmp_path):
    result = run_ccpr("config")

    assert result.returncode == 2
    assert "detect" in result.stderr


def _detect_project(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    return project


def test_config_detect_reports_a_config_directory_as_existing(tmp_path):
    project = _detect_project(tmp_path)
    (project / "ccpr.config.yml").mkdir()

    as_json = run_ccpr("config", "detect", "--project", str(project), "--json")
    as_text = run_ccpr("config", "detect", "--project", str(project))

    assert as_json.returncode == 0, as_json.stderr
    assert json.loads(as_json.stdout)["existing_config"] is True
    assert as_text.returncode == 0, as_text.stderr
    assert "existing config: True" in as_text.stdout


def test_config_detect_reports_a_dangling_config_symlink_as_existing(tmp_path):
    project = _detect_project(tmp_path)
    (project / "ccpr.config.yml").symlink_to(project / "missing-target")

    result = run_ccpr("config", "detect", "--project", str(project), "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["existing_config"] is True


def test_config_detect_reports_a_fifo_config_as_existing(tmp_path):
    project = _detect_project(tmp_path)
    os.mkfifo(project / "ccpr.config.yml")

    result = run_ccpr("config", "detect", "--project", str(project), "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["existing_config"] is True


def test_config_detect_reports_a_symlink_to_a_valid_config_as_existing(tmp_path):
    project = _detect_project(tmp_path)
    answers = tmp_path / "answers.yml"
    answers.write_text("work_items:\n  provider: files\ncompanion_level: exceptions\n", encoding="utf-8")
    written = run_ccpr("config", "write", "--project", str(project), "--answers", str(answers))
    assert written.returncode == 0, written.stderr
    real_config = tmp_path / "real-config.yml"
    (project / "ccpr.config.yml").rename(real_config)
    (project / "ccpr.config.yml").symlink_to(real_config)

    result = run_ccpr("config", "detect", "--project", str(project), "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["existing_config"] is True


def test_config_detect_reports_no_config_when_nothing_exists_under_the_name(tmp_path):
    project = _detect_project(tmp_path)

    result = run_ccpr("config", "detect", "--project", str(project), "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["existing_config"] is False
