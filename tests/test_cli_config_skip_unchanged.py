"""`skip_unchanged_commands` in `ccpr.config.yml` through the real CLI: `check` names an
unknown command, and `config write` keeps the key while set and leaves it out while unset.
"""

import subprocess

import yaml
from _cli_engine_test_helpers import ccpr_argv, launch_kwargs, make_project

BASE_CONFIG = """\
version: 1
work_items:
  provider: files
companion_level: step
commands:
  tests: "true"
"""

ANSWERS = "work_items:\n  provider: files\ncompanion_level: exceptions\n"


def _ccpr(project_root, *args):
    return subprocess.run(ccpr_argv(*args), capture_output=True, text=True, timeout=60, **launch_kwargs(project_root))


def test_check_reports_an_unknown_command_in_skip_unchanged_commands(tmp_path):
    config = BASE_CONFIG + "skip_unchanged_commands: [tests, deploy]\n"
    project_root = make_project(tmp_path, config=config)

    result = _ccpr(project_root, "check", "ccpr.config.yml")

    assert result.returncode == 1
    assert "skip_unchanged_commands: 'deploy' is not a command in `commands`" in result.stdout


def test_check_passes_a_known_command_in_skip_unchanged_commands(tmp_path):
    config = BASE_CONFIG + "skip_unchanged_commands: [tests]\n"
    project_root = make_project(tmp_path, config=config)

    result = _ccpr(project_root, "check", "ccpr.config.yml")

    assert (result.returncode, result.stdout) == (0, "1 file(s) checked, 0 error(s)\n")


def _write_answers_and_read_config(tmp_path, config):
    project_root = make_project(tmp_path, config=config)
    answers = tmp_path / "answers.yml"
    answers.write_text(ANSWERS, encoding="utf-8")
    result = _ccpr(project_root, "config", "write", "--answers", str(answers))
    assert result.returncode == 0, result.stderr
    return yaml.safe_load((project_root / "ccpr.config.yml").read_text(encoding="utf-8"))


def test_config_write_keeps_the_key_and_leaves_it_out_while_unset(tmp_path):
    kept = _write_answers_and_read_config(tmp_path / "kept", BASE_CONFIG + "skip_unchanged_commands: [tests]\n")
    unset = _write_answers_and_read_config(tmp_path / "unset", BASE_CONFIG)

    assert kept["skip_unchanged_commands"] == ["tests"]
    assert kept["companion_level"] == "exceptions"
    assert "skip_unchanged_commands" not in unset
