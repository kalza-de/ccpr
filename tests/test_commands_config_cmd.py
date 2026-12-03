"""Tests for `ccpr config detect|write|show` (IC-29).

Calls `ccpr.commands.config_cmd.run()` in-process against a plain
`--project <tmp_path>` -- no `.ccpr/` submodule layout is needed here
since these commands never touch a run, only `ccpr.config.yml` itself.
The packaged data is the real one, which ships the `gdpr` and `accessibility`
packs. A test needing a different pack passes a fixture directory as
`packaged_data`.
"""

import contextlib
import json
import os
from unittest import mock
import subprocess
from pathlib import Path

import pytest

from conftest import COMMON_TOOLS
from ccpr import credentials
from ccpr.commands import config_cmd
from ccpr.setup.detect import config_symlink_reason

MINIMAL_ANSWERS = "work_items:\n  provider: files\ncompanion_level: phase\n"
YOUTRACK_ANSWERS = (
    "work_items:\n"
    "  provider: youtrack\n"
    "  youtrack:\n"
    "    instance: tracker-1\n"
    "    project: DEMO\n"
    "companion_level: phase\n"
)
MINIMAL_CONFIG = "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n"
YOUTRACK_CONFIG = (
    "version: 1\nwork_items:\n  provider: youtrack\n  youtrack:\n"
    "    instance: tracker-1\n    project: DEMO\ncompanion_level: phase\n"
)
YOUTRACK_CREDENTIALS_BASE = "youtrack_credentials:\n  base_url: https://youtrack.invalid\n"
YOUTRACK_CREDENTIALS = YOUTRACK_CREDENTIALS_BASE + "  token_env: YOUTRACK_TOKEN\n"


def _git(root, *args):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout


def _init_repo(root):
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Test")
    _git(root, "commit", "-q", "-m", "initial", "--allow-empty")
    return root


def _write_answers(tmp_path, text):
    path = tmp_path / "answers.yml"
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture(autouse=True)
def _common_tools_on_path(fake_tools):
    fake_tools.install(*COMMON_TOOLS)


@pytest.fixture
def project(tmp_path):
    return _init_repo(tmp_path / "project")


@pytest.fixture
def credentials_dir(monkeypatch, tmp_path):
    """Points `CCPR_CONFIG_DIR` at a tmp_path directory -- never the
    real home directory -- so `ccpr config write`'s credentials-file
    write (through `ccpr.credentials`, called with no `path=`
    override, same as production code) is isolated per test.
    """
    directory = tmp_path / "ccpr-config-dir"
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(directory))
    return directory


def _run(capsys, *args, packaged_data=None):
    with contextlib.ExitStack() as stack:
        if packaged_data is not None:
            stack.enter_context(mock.patch.object(config_cmd, "data_root", lambda: packaged_data))
        exit_code = config_cmd.run(list(args))
    captured = capsys.readouterr()
    return exit_code, captured.out, captured.err


# --------------------------------------------------------------- detect


def test_detect_prints_a_command_that_is_not_runnable_as_a_gap(capsys, project, fake_tools):
    (project / "pyproject.toml").write_text("[project]\nname = 'x'\n[tool.pytest.ini_options]\n", encoding="utf-8")
    os.remove(fake_tools.directory / "pytest")

    code, out, err = _run(capsys, "detect", "--project", str(project))

    assert code == 0, err
    assert "command gaps:" in out
    assert (
        "  tests: pytest -q -- pytest not found in .venv/bin, venv/bin, node_modules/.bin, vendor/bin or on PATH"
    ) in out
    suggested_block = out.split("suggested commands:")[1].split("command gaps:")[0]
    assert "tests:" not in suggested_block
    assert "  lint: ruff check ." in out


def test_detect_prints_no_gap_block_when_every_suggestion_is_runnable(capsys, project):
    (project / "pyproject.toml").write_text("[project]\nname = 'x'\n", encoding="utf-8")

    code, out, err = _run(capsys, "detect", "--project", str(project))

    assert code == 0, err
    assert "command gaps" not in out


def test_detect_json_carries_the_command_gaps(capsys, project, fake_tools):
    (project / "pyproject.toml").write_text("[project]\nname = 'x'\n[tool.pytest.ini_options]\n", encoding="utf-8")
    os.remove(fake_tools.directory / "ruff")

    code, out, err = _run(capsys, "detect", "--project", str(project), "--json")

    assert code == 0, err
    payload = json.loads(out)
    assert payload["command_gaps"]["lint"]["command"] == "ruff check ."
    assert "lint" not in payload["suggested_commands"]


def test_detect_prints_json_detection_result(capsys, project):
    (project / "pyproject.toml").write_text("[project]\nname = 'x'\n", encoding="utf-8")

    code, out, err = _run(capsys, "detect", "--project", str(project), "--json")

    assert code == 0, err
    payload = json.loads(out)
    assert "python" in payload["languages"]


def test_detect_plain_text_output_mentions_languages(capsys, project):
    (project / "go.mod").write_text("module x\n\ngo 1.21\n", encoding="utf-8")

    code, out, err = _run(capsys, "detect", "--project", str(project))

    assert code == 0, err
    assert "go" in out


def test_detect_unknown_project_dir_is_a_usage_error(capsys, tmp_path):
    code, out, err = _run(capsys, "detect", "--project", str(tmp_path / "does-not-exist"))

    assert code == 2
    assert "does not exist" in err


# ----------------------------------------------------------------- show


def test_show_refuses_to_follow_a_symlinked_config_path(capsys, project, tmp_path):
    # A planted `ccpr.config.yml -> /etc/passwd`-style symlink must
    # never be silently dereferenced and its target's content printed.
    target = tmp_path / "outside-secret.txt"
    target.write_text("top secret content\n", encoding="utf-8")
    (project / "ccpr.config.yml").symlink_to(target)

    code, out, err = _run(capsys, "show", "--project", str(project))

    assert code == 1
    assert "symlink" in err.lower()
    assert "top secret content" not in out
    assert "top secret content" not in err


def test_show_no_config_file_exits_ok_with_informational_message(capsys, project):
    code, out, err = _run(capsys, "show", "--project", str(project))

    assert code == 0
    assert "no ccpr.config.yml" in out.lower()


def test_show_a_valid_config(capsys, project):
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n", encoding="utf-8"
    )

    code, out, err = _run(capsys, "show", "--project", str(project))

    assert code == 0, err
    assert "companion_level: phase" in out


def test_show_json(capsys, project):
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n", encoding="utf-8"
    )

    code, out, err = _run(capsys, "show", "--project", str(project), "--json")

    assert code == 0, err
    payload = json.loads(out)
    assert payload["exists"] is True
    assert payload["config"]["companion_level"] == "phase"


def test_show_invalid_config_exits_with_validation_error(capsys, project):
    (project / "ccpr.config.yml").write_text("version: 1\n", encoding="utf-8")

    code, out, err = _run(capsys, "show", "--project", str(project))

    assert code == 1
    assert "missing required field" in err.lower() or "work_items" in err


def _make_directory(path):
    path.mkdir()


def _make_fifo(path):
    os.mkfifo(path)


def test_show_prints_the_project_config_without_a_path_header(capsys, project):
    text = "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n"
    (project / "ccpr.config.yml").write_text(text, encoding="utf-8")

    _, out, _ = _run(capsys, "show", "--project", str(project))

    assert out == text


@pytest.mark.parametrize("make_broken_config", [_make_directory, _make_fifo])
@pytest.mark.parametrize("command", ["show", "propose-mappings"])
def test_a_config_that_is_not_a_regular_file_is_an_error_not_an_absent_config(
    capsys, project, credentials_dir, make_broken_config, command
):
    make_broken_config(project / "ccpr.config.yml")

    code, out, err = _run(capsys, command, "--project", str(project))

    assert code == 1
    assert "is not a regular file" in err
    assert "no ccpr.config.yml found" not in out


def test_show_with_project_reports_the_project_config_path_even_when_another_config_exists(capsys, project, tmp_path):
    other_dir = tmp_path / "standalone"
    other_dir.mkdir()
    (other_dir / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n", encoding="utf-8"
    )

    code, out, err = _run(capsys, "show", "--project", str(project), "--json")

    assert code == 0, err
    payload = json.loads(out)
    assert payload["exists"] is False
    assert payload["path"] == str(project / "ccpr.config.yml")


# ---------------------------------------------------------------- write


def test_write_refuses_to_follow_a_symlinked_config_path_and_writes_nothing(capsys, project, tmp_path):
    # If `ccpr.config.yml` is itself a symlink an attacker planted (a
    # malicious PR checkout, a poisoned dependency postinstall), the
    # diff-source read must not silently disclose the target's
    # content, and the "existing config" load must not follow it either.
    target = tmp_path / "outside-secret.txt"
    target.write_text("top secret content\n", encoding="utf-8")
    (project / "ccpr.config.yml").symlink_to(target)
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 1
    assert "symlink" in err.lower()
    assert "top secret content" not in out
    assert "top secret content" not in err
    # write_atomic()'s Path.replace() would have replaced the symlink
    # inode itself rather than following it -- but this must refuse
    # before ever reaching that point, so the symlink is untouched too.
    assert (project / "ccpr.config.yml").is_symlink()


@pytest.mark.parametrize("extra_args", [[], ["--dry-run"]], ids=["write", "dry-run"])
def test_write_refuses_a_config_path_that_is_not_a_regular_file_and_writes_nothing(
    capsys, project, tmp_path, extra_args
):
    from ccpr import cli
    from ccpr.commands import context

    config_path = project / "ccpr.config.yml"
    config_path.mkdir()
    answers = _write_answers(project, "work_items:\n  provider: files\ncompanion_level: step\n")

    code = cli.main(["config", "write", "--project", str(project), "--answers", str(answers), *extra_args])
    captured = capsys.readouterr()

    assert code == context.EXIT_ENGINE_ERROR
    assert "\n" not in captured.err.strip()
    assert captured.err.strip() == f"ccpr config write: error: {config_path} is not a regular file -- nothing written"
    assert "unexpected" not in captured.err
    assert captured.out == ""
    assert config_path.is_dir()
    assert list(config_path.iterdir()) == []
    assert list(project.glob(".ccpr.config.yml.*.tmp")) == []


def test_write_writes_a_new_config_from_detection_plus_answers(capsys, project):
    (project / "pyproject.toml").write_text("[project]\nname = 'x'\n[tool.pytest.ini_options]\n", encoding="utf-8")
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    config_path = project / "ccpr.config.yml"
    assert config_path.is_file()
    text = config_path.read_text(encoding="utf-8")
    assert "companion_level: phase" in text
    assert "pytest -q" in text  # detected python suggestion, no override given


def test_write_takes_no_command_over_for_a_suggestion_that_is_not_runnable(capsys, project, fake_tools):
    (project / "pyproject.toml").write_text("[project]\nname = 'x'\n[tool.pytest.ini_options]\n", encoding="utf-8")
    os.remove(fake_tools.directory / "pytest")
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    text = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "pytest" not in text
    assert "ruff check ." in text


def _project_with_missing_pytest(project, fake_tools):
    (project / "pyproject.toml").write_text("[project]\nname = 'x'\n[tool.pytest.ini_options]\n", encoding="utf-8")
    os.remove(fake_tools.directory / "pytest")


_TESTS_GAP_LINE = (
    "  tests: pytest -q -- pytest not found in .venv/bin, venv/bin, node_modules/.bin, vendor/bin or on PATH"
)


def test_write_names_a_command_gap_the_written_config_does_not_carry(capsys, project, fake_tools):
    _project_with_missing_pytest(project, fake_tools)
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert "command gaps:" in out
    assert _TESTS_GAP_LINE in out
    assert out.index(f"wrote {project / 'ccpr.config.yml'}") < out.index("command gaps:")
    assert "tests:" not in (project / "ccpr.config.yml").read_text(encoding="utf-8")


def test_write_dry_run_names_a_command_gap(capsys, project, fake_tools):
    _project_with_missing_pytest(project, fake_tools)
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--dry-run")

    assert code == 0, err
    assert "dry run" in out
    assert "command gaps:" in out
    assert _TESTS_GAP_LINE in out
    assert out.index("dry run") < out.index("command gaps:")
    assert not (project / "ccpr.config.yml").exists()


def test_write_json_carries_the_command_gaps(capsys, project, fake_tools):
    _project_with_missing_pytest(project, fake_tools)
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--json")

    assert code == 0, err
    gap = json.loads(out)["command_gaps"]["tests"]
    assert gap["command"] == "pytest -q"
    assert "pytest not found" in gap["reason"]


def test_write_names_no_command_gap_when_every_suggestion_is_runnable(capsys, project):
    (project / "pyproject.toml").write_text("[project]\nname = 'x'\n", encoding="utf-8")
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--json")
    assert code == 0, err
    assert "command_gaps" not in json.loads(out)
    (project / "ccpr.config.yml").unlink()

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))
    assert code == 0, err
    assert "command gaps" not in out


def test_write_names_no_command_gap_for_a_command_the_answers_give(capsys, project, fake_tools):
    _project_with_missing_pytest(project, fake_tools)
    answers = _write_answers(project, MINIMAL_ANSWERS + "commands:\n  tests: make test\n")

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert "command gaps" not in out
    assert "tests: make test" in (project / "ccpr.config.yml").read_text(encoding="utf-8")


def test_write_names_no_command_gap_for_a_command_the_existing_config_carries(capsys, project, fake_tools):
    _project_with_missing_pytest(project, fake_tools)
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n"
        "commands:\n  tests: my-custom-test-runner\n",
        encoding="utf-8",
    )
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert "command gaps" not in out


def test_write_takes_a_project_local_tool_over_by_its_relative_path(capsys, project, fake_tools):
    (project / "pyproject.toml").write_text("[project]\nname = 'x'\n[tool.pytest.ini_options]\n", encoding="utf-8")
    os.remove(fake_tools.directory / "pytest")
    local = project / ".venv" / "bin" / "pytest"
    local.parent.mkdir(parents=True)
    local.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    local.chmod(0o755)
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert ".venv/bin/pytest -q" in (project / "ccpr.config.yml").read_text(encoding="utf-8")


def test_write_project_type_answer_is_recorded_with_detected_git_host(capsys, project):
    _git(project, "remote", "add", "origin", "https://github.com/example/repo.git")
    answers = _write_answers(project, MINIMAL_ANSWERS + "project_type: service\n")

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    text = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "type: service" in text
    assert "git_host: github" in text


def test_write_dry_run_writes_nothing_but_shows_a_diff(capsys, project):
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--dry-run")

    assert code == 0, err
    assert not (project / "ccpr.config.yml").is_file()
    assert "companion_level: phase" in out


def test_write_reconfigure_shows_a_diff_against_the_existing_config_and_preserves_version(capsys, project):
    (project / "ccpr.config.yml").write_text(
        "version: 3\nwork_items:\n  provider: files\ncompanion_level: step\n", encoding="utf-8"
    )
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert "-companion_level: step" in out
    assert "+companion_level: phase" in out
    text = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "version: 3" in text


def test_write_reconfigure_preserves_project_type_when_answers_only_change_git_host(capsys, project):
    # Code review finding: an answers file that names only git_host
    # (exactly what src/ccpr/data/phases/setup/ask.md's item 6 describes -- "only
    # ask git host if detect reported unknown") must not silently drop
    # a previously-recorded project.type just because it wasn't
    # repeated.
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n"
        "project:\n  type: library\n  git_host: other\n",
        encoding="utf-8",
    )
    answers = _write_answers(project, MINIMAL_ANSWERS + "git_host: github\n")

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    text = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "type: library" in text
    assert "git_host: github" in text


def test_write_reconfigure_preserves_existing_commands_when_answers_omit_them(capsys, project):
    # A reconfigure that doesn't mention `commands` must not silently
    # replace a hand-tuned command with a fresh (possibly different,
    # possibly empty) detection guess.
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n"
        "commands:\n  tests: my-custom-test-runner\n",
        encoding="utf-8",
    )
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    text = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "my-custom-test-runner" in text


def test_write_reconfigure_preserves_regulatory_when_omitted(capsys, project):
    ccpr_root = project.parent / "ccpr-root"
    (ccpr_root / "regulatory").mkdir(parents=True)
    (ccpr_root / "regulatory" / "gdpr.md").write_text(
        "---\nid: gdpr\ntitle: GDPR\ncriteria: []\n---\n# GDPR\n", encoding="utf-8"
    )
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\nregulatory:\n  - gdpr\n",
        encoding="utf-8",
    )
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(
        capsys, "write", "--project", str(project), "--answers", str(answers), packaged_data=ccpr_root
    )

    assert code == 0, err
    text = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "- gdpr" in text


def test_write_reconfigure_treats_a_config_with_a_removed_youtrack_token_field_like_any_invalid_config(
    capsys, project, credentials_dir
):
    # Pre-1.0 there is no compat shim: a config still carrying the removed
    # youtrack token_env fails validation, so (like any invalid existing
    # config) nothing is carried over from it.
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: youtrack\n  youtrack:\n"
        "    instance: tracker-1\n    project: DEMO\n"
        "    token_env: OLD_LEGACY_TOKEN\n"
        "companion_level: phase\n",
        encoding="utf-8",
    )
    answers = _write_answers(project, YOUTRACK_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    text = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "token_env" not in text
    assert "ccpr.config.yml" in err and "nothing is carried over" in err
    assert "token_env" in err


def test_write_reconfigure_keeps_a_hand_added_project_key(capsys, project):
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n"
        "project:\n  type: library\n  git_host: other\n  key: CCPR\n",
        encoding="utf-8",
    )
    answers = _write_answers(project, MINIMAL_ANSWERS + "project_type: cli\n")

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    text = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "key: CCPR" in text
    assert "type: cli" in text


def test_write_project_key_answer_is_recorded(capsys, project):
    answers = _write_answers(project, MINIMAL_ANSWERS + "project_type: cli\nproject_key: NEWKEY\n")

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert "key: NEWKEY" in (project / "ccpr.config.yml").read_text(encoding="utf-8")


def test_write_reconfigure_keeps_a_config_field_the_answers_never_mention(capsys, project):
    # recipe_sources is not named in the answers file: a repeated write
    # (setup runs `config write` more than once) must not drop it.
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\nrecipe_sources:\n  - ../shared-recipes\n",
        encoding="utf-8",
    )
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert "../shared-recipes" in (project / "ccpr.config.yml").read_text(encoding="utf-8")


def test_write_project_key_without_a_project_type_is_rejected_not_silently_dropped(capsys, project):
    answers = _write_answers(project, MINIMAL_ANSWERS + "project_key: NEWKEY\n")

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 1
    assert "nothing written" in err
    assert not (project / "ccpr.config.yml").is_file()


def test_write_reconfigure_with_an_invalid_existing_config_carries_nothing_over(capsys, project):
    # An invalid existing config is treated as absent: nothing is carried
    # over from it, and the write neither crashes nor misbehaves.
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: youtrack\ncompanion_level: phase\n",
        encoding="utf-8",
    )
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    text = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "provider: files" in text


def test_write_answers_can_explicitly_clear_a_previously_set_list_field(capsys, project, tmp_path):
    # An explicit empty list (`regulatory: []`) is different from
    # omitting the field entirely -- omitting it carries the existing
    # value over (see the preservation test above), but this must
    # still be able to *remove* a previously-set value on request.
    ccpr_root = tmp_path / "ccpr-root"
    (ccpr_root / "regulatory").mkdir(parents=True)
    (ccpr_root / "regulatory" / "gdpr.md").write_text(
        "---\nid: gdpr\ntitle: GDPR\ncriteria: []\n---\n# GDPR\n", encoding="utf-8"
    )
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\nregulatory:\n  - gdpr\n",
        encoding="utf-8",
    )
    answers = _write_answers(project, MINIMAL_ANSWERS + "regulatory: []\n")

    code, out, err = _run(
        capsys, "write", "--project", str(project), "--answers", str(answers), packaged_data=ccpr_root
    )

    assert code == 0, err
    text = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "gdpr" not in text
    assert "regulatory" not in text  # an empty list is dropped entirely when rendering, like any other None


def test_write_answers_built_from_show_json_keep_regulatory_and_recipe_sources(capsys, project, tmp_path):
    # The P4 `create-items` step builds its answers file from `show --json`: the
    # config's work_items and companion_level (null fields included) plus the new
    # commands, nothing else.
    ccpr_root = project.parent / "ccpr-root"
    (ccpr_root / "regulatory").mkdir(parents=True)
    (ccpr_root / "regulatory" / "gdpr.md").write_text(
        "---\nid: gdpr\ntitle: GDPR\ncriteria: []\n---\n# GDPR\n", encoding="utf-8"
    )
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n"
        "regulatory:\n  - gdpr\nrecipe_sources:\n  - ../shared-recipes\n"
        "commands:\n  tests: old-runner\n",
        encoding="utf-8",
    )
    code, out, err = _run(capsys, "show", "--project", str(project), "--json")
    assert code == 0, err
    shown = json.loads(out)["config"]
    answers = {
        "work_items": shown["work_items"],
        "companion_level": shown["companion_level"],
        "commands": {"tests": "make test", "lint": "make lint"},
    }
    answers_file = tmp_path / "answers-from-show.yml"
    answers_file.write_text(json.dumps(answers), encoding="utf-8")

    code, out, err = _run(
        capsys, "write", "--project", str(project), "--answers", str(answers_file), packaged_data=ccpr_root
    )

    assert code == 0, err
    text = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "tests: make test" in text
    assert "old-runner" not in text
    assert "- gdpr" in text
    assert "../shared-recipes" in text


def test_write_invalid_answers_exit_1_and_nothing_written(capsys, project):
    answers = _write_answers(project, "companion_level: not-a-real-level\n")

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 1
    assert not (project / "ccpr.config.yml").is_file()


def test_write_a_raw_token_field_in_answers_is_rejected_and_never_written(capsys, project):
    answers = _write_answers(
        project,
        "work_items:\n"
        "  provider: youtrack\n"
        "  youtrack:\n"
        "    instance: tracker-1\n"
        "    project: DEMO\n"
        "    token: super-secret-do-not-write-me\n"
        "companion_level: phase\n",
    )

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 1
    assert not (project / "ccpr.config.yml").is_file()
    assert "super-secret-do-not-write-me" not in out
    assert "super-secret-do-not-write-me" not in err


def test_write_missing_answers_file_is_a_usage_error(capsys, project):
    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(project / "nope.yml"))

    assert code == 2
    assert not (project / "ccpr.config.yml").is_file()


def test_write_unknown_regulatory_pack_is_rejected_and_nothing_written(capsys, project):
    answers = _write_answers(project, MINIMAL_ANSWERS + "regulatory:\n  - some-pack-that-does-not-exist\n")

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 1
    assert not (project / "ccpr.config.yml").is_file()
    assert "some-pack-that-does-not-exist" in err


def test_write_accepts_a_regulatory_pack_that_actually_resolves(capsys, project, tmp_path):
    ccpr_root = tmp_path / "ccpr-root"
    (ccpr_root / "regulatory").mkdir(parents=True)
    (ccpr_root / "regulatory" / "gdpr.md").write_text(
        "---\nid: gdpr\ntitle: GDPR\ncriteria: []\n---\n# GDPR\n", encoding="utf-8"
    )
    answers = _write_answers(project, MINIMAL_ANSWERS + "regulatory:\n  - gdpr\n")

    code, out, err = _run(
        capsys, "write", "--project", str(project), "--answers", str(answers), packaged_data=ccpr_root
    )

    assert code == 0, err
    assert "gdpr" in (project / "ccpr.config.yml").read_text(encoding="utf-8")


def _write_project_pack(project, name, pack_id, *, by=None):
    path = project / ".ccpr-custom" / "regulatory" / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    criterion = "type: manual\n      check: audit trail\n"
    if by is not None:
        criterion = f"type: review\n      by: {by}\n      check: audit trail\n"
    path.write_text(
        f"---\nid: {pack_id}\ntitle: Pack\ncriteria:\n  - tags: [security]\n    criterion:\n      {criterion}---\n# Pack\n",
        encoding="utf-8",
    )
    return path


def test_write_accepts_a_project_regulatory_pack(capsys, project):
    _write_project_pack(project, "nis2", "nis2", by="security-master")
    answers = _write_answers(project, MINIMAL_ANSWERS + "regulatory:\n  - nis2\n")

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert "- nis2" in (project / "ccpr.config.yml").read_text(encoding="utf-8")


def test_write_still_refuses_a_name_found_in_neither_place(capsys, project):
    _write_project_pack(project, "nis2", "nis2")
    answers = _write_answers(project, MINIMAL_ANSWERS + "regulatory:\n  - gobd\n")

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 1
    assert not (project / "ccpr.config.yml").is_file()
    assert "gobd" in err


def test_write_refuses_a_project_pack_that_clashes_with_a_shipped_one(capsys, project):
    path = _write_project_pack(project, "gdpr", "gdpr")
    answers = _write_answers(project, MINIMAL_ANSWERS + "regulatory:\n  - gdpr\n")

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 1
    assert not (project / "ccpr.config.yml").is_file()
    assert str(path) in err
    assert str(config_cmd.data_root() / "regulatory" / "gdpr.md") in err


def test_write_refuses_an_invalid_project_pack_naming_its_path(capsys, project):
    path = _write_project_pack(project, "nis2", "gobd")
    answers = _write_answers(project, MINIMAL_ANSWERS + "regulatory:\n  - nis2\n")

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 1
    assert not (project / "ccpr.config.yml").is_file()
    assert str(path) in err


def test_write_accepts_the_shipped_packs(capsys, project):
    answers = _write_answers(project, MINIMAL_ANSWERS + "regulatory:\n  - gdpr\n  - accessibility\n")

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    text = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "- gdpr" in text
    assert "- accessibility" in text


def test_write_rejects_a_regulatory_pack_whose_file_fails_to_parse(capsys, project, tmp_path):
    # A shallow "does a file with this stem exist" check would accept
    # this -- the gate's own resolution (ccpr.engine.gate.load_regulatory_pack)
    # additionally requires the file to actually parse as a valid
    # RegulatoryPack, and ccpr config write must apply the exact same
    # check so it never writes a config the gate later rejects.
    ccpr_root = tmp_path / "ccpr-root"
    (ccpr_root / "regulatory").mkdir(parents=True)
    (ccpr_root / "regulatory" / "gdpr.md").write_text(
        "---\nid: gdpr\ntitle: GDPR\n---\n# GDPR (missing required 'criteria' field)\n", encoding="utf-8"
    )
    answers = _write_answers(project, MINIMAL_ANSWERS + "regulatory:\n  - gdpr\n")

    code, out, err = _run(
        capsys, "write", "--project", str(project), "--answers", str(answers), packaged_data=ccpr_root
    )

    assert code == 1
    assert not (project / "ccpr.config.yml").is_file()
    assert "gdpr" in err


def test_write_rejects_a_regulatory_pack_name_that_is_not_kebab_case(capsys, project, tmp_path):
    ccpr_root = tmp_path / "ccpr-root"
    (ccpr_root / "regulatory").mkdir(parents=True)
    (ccpr_root / "regulatory" / "GDPR.md").write_text(
        "---\nid: gdpr\ntitle: GDPR\ncriteria: []\n---\n# GDPR\n", encoding="utf-8"
    )
    answers = _write_answers(project, MINIMAL_ANSWERS + "regulatory:\n  - GDPR\n")

    code, out, err = _run(
        capsys, "write", "--project", str(project), "--answers", str(answers), packaged_data=ccpr_root
    )

    assert code == 1
    assert not (project / "ccpr.config.yml").is_file()


def test_write_json_output_reports_written_and_diff(capsys, project):
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--json")

    assert code == 0, err
    payload = json.loads(out)
    assert payload["written"] is True
    assert payload["config"]["companion_level"] == "phase"


# ----------------------------------------------- youtrack_credentials (IC-45)


def test_write_refuses_a_credentials_dir_inside_the_project(capsys, project, monkeypatch):
    # A project-controlled .envrc/direnv could otherwise point
    # CCPR_CONFIG_DIR right back inside the repo it's meant to stay
    # out of -- see the "Security notes" README section.
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(project / ".ccpr-secrets"))
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 1
    assert "outside the project" in err.lower()
    assert not (project / ".ccpr-secrets").exists()


def test_write_youtrack_credentials_answer_is_written_to_the_credentials_file_not_the_repo_config(
    capsys, project, credentials_dir
):
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    config_text = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "token_env" not in config_text
    assert "YOUTRACK_TOKEN" not in config_text
    exists, source = credentials.has_credential("tracker-1")
    assert exists is True
    assert source == "$YOUTRACK_TOKEN"


def test_write_youtrack_credentials_answer_carries_the_login_into_the_credentials_file_only(
    capsys, project, credentials_dir
):
    answers = _write_answers(
        project,
        YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS + "  login: jdoe\n",
    )

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert "jdoe" not in (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert credentials.resolve_login("tracker-1") == "jdoe"


def test_write_youtrack_credentials_output_states_where_the_credentials_file_lives(capsys, project, credentials_dir):
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert str(credentials.credentials_path()) in out


def test_write_youtrack_credentials_output_states_the_binding_plain(capsys, project, credentials_dir):
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert (
        f"binding $YOUTRACK_TOKEN to https://youtrack.invalid (instance 'tracker-1') in {credentials.credentials_path()}"
        in out
    )


def test_write_youtrack_credentials_dry_run_output_states_the_binding_plain(capsys, project, credentials_dir):
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--dry-run")

    assert code == 0, err
    assert (
        f"binding $YOUTRACK_TOKEN to https://youtrack.invalid (instance 'tracker-1') in {credentials.credentials_path()}"
        in out
    )
    assert not credentials.credentials_path().is_file()


def test_write_youtrack_credentials_output_states_the_binding_for_a_token_file(
    capsys, project, tmp_path, credentials_dir
):
    token_file = tmp_path / "yt.token"
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS_BASE + f"  token_file: {token_file}\n")

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert f"binding token file {token_file} to https://youtrack.invalid (instance 'tracker-1') in" in out


def test_write_youtrack_credentials_dry_run_writes_nothing(capsys, project, credentials_dir):
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--dry-run")

    assert code == 0, err
    assert not credentials.credentials_path().is_file()


def test_write_youtrack_credentials_preserves_entries_for_other_hosts(capsys, project, tmp_path, credentials_dir):
    credentials.upsert_credential(
        "other", credentials.CredentialEntry(token_env="OTHER_TOKEN", base_url="https://other.invalid")
    )
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    other_exists, other_source = credentials.has_credential("other")
    assert other_exists is True
    assert other_source == "$OTHER_TOKEN"


def test_write_youtrack_credentials_without_youtrack_provider_is_rejected(capsys, project, credentials_dir):
    answers = _write_answers(project, MINIMAL_ANSWERS + "youtrack_credentials:\n  token_env: X\n")

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 1
    assert not (project / "ccpr.config.yml").is_file()
    assert not credentials.credentials_path().is_file()


def test_write_json_output_reports_the_full_credentials_subset_when_written(capsys, project, credentials_dir):
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--json")

    assert code == 0, err
    payload = json.loads(out)
    assert payload["credentials_written"] is True
    assert payload["credentials_path"] == str(credentials.credentials_path())
    assert payload["credentials_source"] == "$YOUTRACK_TOKEN"
    assert payload["credentials_base_url"] == "https://youtrack.invalid"


def test_write_json_dry_run_reports_the_binding(capsys, project, credentials_dir):
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--json", "--dry-run")

    assert code == 0, err
    payload = json.loads(out)
    assert payload["credentials_written"] is False
    assert payload["credentials_source"] == "$YOUTRACK_TOKEN"
    assert payload["credentials_base_url"] == "https://youtrack.invalid"


def test_write_json_output_reports_credentials_not_written_when_no_answer_given(capsys, project, credentials_dir):
    answers = _write_answers(project, YOUTRACK_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--json")

    assert code == 0, err
    payload = json.loads(out)
    assert payload["credentials_written"] is False
    assert payload["credentials_source"] is None
    assert payload["credentials_base_url"] is None


# ------------------------------------------------------- show + credentials


def test_show_reports_a_credentials_dir_inside_the_project_as_an_error(capsys, project, monkeypatch):
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(project / ".ccpr-secrets"))
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: youtrack\n  youtrack:\n"
        "    instance: tracker-1\n    project: DEMO\ncompanion_level: phase\n",
        encoding="utf-8",
    )

    code, out, err = _run(capsys, "show", "--project", str(project))

    assert code == 0, err
    assert "youtrack credentials: not found" not in out.lower()
    assert "outside the project" in out.lower()


def test_show_reports_a_found_youtrack_credential_without_revealing_the_value(capsys, project, credentials_dir):
    credentials.upsert_credential(
        "tracker-1",
        credentials.CredentialEntry(token_env="YOUTRACK_TOKEN_VALUE_MARKER", base_url="https://youtrack.invalid"),
    )
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: youtrack\n  youtrack:\n"
        "    instance: tracker-1\n    project: DEMO\ncompanion_level: phase\n",
        encoding="utf-8",
    )

    code, out, err = _run(capsys, "show", "--project", str(project))

    assert code == 0, err
    assert "youtrack credentials: found" in out.lower()
    assert "$YOUTRACK_TOKEN_VALUE_MARKER" in out


def test_show_reports_a_missing_youtrack_credential(capsys, project, credentials_dir):
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: youtrack\n  youtrack:\n"
        "    instance: tracker-1\n    project: DEMO\ncompanion_level: phase\n",
        encoding="utf-8",
    )

    code, out, err = _run(capsys, "show", "--project", str(project))

    assert code == 0, err
    assert "youtrack credentials: not found" in out.lower()
    assert "ccpr config" in out.lower()


def test_show_json_reports_credentials_existence(capsys, project, credentials_dir):
    credentials.upsert_credential(
        "tracker-1", credentials.CredentialEntry(token_env="X", base_url="https://youtrack.invalid")
    )
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: youtrack\n  youtrack:\n"
        "    instance: tracker-1\n    project: DEMO\ncompanion_level: phase\n",
        encoding="utf-8",
    )

    code, out, err = _run(capsys, "show", "--project", str(project), "--json")

    assert code == 0, err
    payload = json.loads(out)
    assert payload["youtrack_credentials"]["exists"] is True
    assert payload["youtrack_credentials"]["source"] == "$X"


def test_show_files_provider_has_no_credentials_section(capsys, project):
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n", encoding="utf-8"
    )

    code, out, err = _run(capsys, "show", "--project", str(project), "--json")

    assert code == 0, err
    payload = json.loads(out)
    assert "youtrack_credentials" not in payload


def test_show_reports_a_broken_credentials_file_as_an_error_not_as_missing(capsys, project, credentials_dir):
    # A corrupt credentials.yml must not be told to the user as "not
    # found" -- that would send them to re-run `ccpr config` on a
    # setup that's actually already there but broken.
    credentials_dir.mkdir(parents=True)
    credentials_dir.chmod(0o700)
    broken_credentials = credentials_dir / "credentials.yml"
    broken_credentials.write_text("credentials:\n  https://youtrack.invalid:443: [unterminated\n", encoding="utf-8")
    broken_credentials.chmod(0o600)
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: youtrack\n  youtrack:\n"
        "    instance: tracker-1\n    project: DEMO\ncompanion_level: phase\n",
        encoding="utf-8",
    )

    code, out, err = _run(capsys, "show", "--project", str(project))

    assert code == 0, err
    assert "youtrack credentials: not found" not in out.lower()
    assert "error" in out.lower()


def test_show_json_reports_a_broken_credentials_file_as_an_error(capsys, project, credentials_dir):
    credentials_dir.mkdir(parents=True)
    credentials_dir.chmod(0o700)
    broken_credentials = credentials_dir / "credentials.yml"
    broken_credentials.write_text("credentials:\n  https://youtrack.invalid:443: [unterminated\n", encoding="utf-8")
    broken_credentials.chmod(0o600)
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: youtrack\n  youtrack:\n"
        "    instance: tracker-1\n    project: DEMO\ncompanion_level: phase\n",
        encoding="utf-8",
    )

    code, out, err = _run(capsys, "show", "--project", str(project), "--json")

    assert code == 0, err
    payload = json.loads(out)
    assert payload["youtrack_credentials"]["exists"] is False
    assert "error" in payload["youtrack_credentials"]


# ------------------------------------------ insecure-http warning (IC-56)


def test_show_warns_when_a_private_ip_http_base_url_has_the_insecure_opt_in(capsys, project, credentials_dir):
    credentials.upsert_credential(
        "tracker-1",
        credentials.CredentialEntry(token_env="X", allow_insecure_http=True, base_url="http://10.0.0.5:8080"),
    )
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: youtrack\n  youtrack:\n"
        "    instance: tracker-1\n    project: DEMO\ncompanion_level: phase\n",
        encoding="utf-8",
    )

    code, out, err = _run(capsys, "show", "--project", str(project))

    assert code == 0, err
    assert "unencrypted" in out.lower()
    assert "instance 'tracker-1'" in out
    assert "10.0.0.5" not in out


def test_show_json_reports_the_insecure_http_warning(capsys, project, credentials_dir):
    credentials.upsert_credential(
        "tracker-1",
        credentials.CredentialEntry(token_env="X", allow_insecure_http=True, base_url="http://10.0.0.5:8080"),
    )
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: youtrack\n  youtrack:\n"
        "    instance: tracker-1\n    project: DEMO\ncompanion_level: phase\n",
        encoding="utf-8",
    )

    code, out, err = _run(capsys, "show", "--project", str(project), "--json")

    assert code == 0, err
    payload = json.loads(out)
    assert "unencrypted" in payload["insecure_http_warning"].lower()


def test_show_never_warns_without_the_opt_in(capsys, project, credentials_dir):
    credentials.upsert_credential(
        "tracker-1", credentials.CredentialEntry(token_env="X", base_url="http://10.0.0.5:8080")
    )
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: youtrack\n  youtrack:\n"
        "    instance: tracker-1\n    project: DEMO\ncompanion_level: phase\n",
        encoding="utf-8",
    )

    code, out, err = _run(capsys, "show", "--project", str(project))

    assert code == 0, err
    assert "unencrypted" not in out.lower()


def test_show_json_never_reports_the_warning_key_without_the_opt_in(capsys, project, credentials_dir):
    credentials.upsert_credential(
        "tracker-1", credentials.CredentialEntry(token_env="X", base_url="http://10.0.0.5:8080")
    )
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: youtrack\n  youtrack:\n"
        "    instance: tracker-1\n    project: DEMO\ncompanion_level: phase\n",
        encoding="utf-8",
    )

    code, out, err = _run(capsys, "show", "--project", str(project), "--json")

    assert code == 0, err
    payload = json.loads(out)
    assert "insecure_http_warning" not in payload


def test_show_never_warns_for_an_https_base_url(capsys, project, credentials_dir):
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: youtrack\n  youtrack:\n"
        "    instance: tracker-1\n    project: DEMO\ncompanion_level: phase\n",
        encoding="utf-8",
    )

    code, out, err = _run(capsys, "show", "--project", str(project))

    assert code == 0, err
    assert "unencrypted" not in out.lower()


def test_show_insecure_http_warning_never_reveals_the_token(capsys, project, credentials_dir, monkeypatch):
    monkeypatch.setenv("X", "super-secret-token-value")
    credentials.upsert_credential(
        "tracker-1",
        credentials.CredentialEntry(token_env="X", allow_insecure_http=True, base_url="http://10.0.0.5:8080"),
    )
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: youtrack\n  youtrack:\n"
        "    instance: tracker-1\n    project: DEMO\ncompanion_level: phase\n",
        encoding="utf-8",
    )

    code, out, err = _run(capsys, "show", "--project", str(project))

    assert code == 0, err
    assert "super-secret-token-value" not in out


def test_write_binding_line_and_json_show_the_login_that_is_written(capsys, project, credentials_dir):
    answers = _write_answers(
        project,
        YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS + "  login: jdoe\n",
    )

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--dry-run")
    assert code == 0, err
    assert "(login jdoe)" in out

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--dry-run", "--json")
    assert json.loads(out)["credentials_login"] == "jdoe"


def test_rewriting_credentials_keeps_the_login_and_the_binding_line_shows_it(capsys, project, credentials_dir):
    with_login = _write_answers(
        project,
        YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS + "  login: jdoe\n",
    )
    _run(capsys, "write", "--project", str(project), "--answers", str(with_login))
    without_login = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS_BASE + "  token_env: OTHER_TOKEN\n")

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(without_login))

    assert code == 0, err
    assert "(login jdoe)" in out
    assert credentials.resolve_login("tracker-1") == "jdoe"


def test_write_binding_line_has_no_login_part_without_a_login(capsys, project, credentials_dir):
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--json", "--dry-run")

    assert json.loads(out)["credentials_login"] is None


# ----------------------------------------------------- propose-mappings


YOUTRACK_FIELDS = {"Type": "pcf-type", "State": "pcf-state", "Priority": "pcf-priority"}
YOUTRACK_BUNDLES = {
    "pcf-type": [{"name": "Epic"}, {"name": "story"}],
    "pcf-state": [{"name": "OPEN"}],
    "pcf-priority": [],
}


@pytest.fixture
def tracker(monkeypatch):
    """A canned tracker behind `workitems.http.request_json`; records the
    (url, token) pairs it was asked.
    """
    seen = []

    def request_json(url, *, token, method="GET", body=None, timeout=10):
        seen.append((url, token))
        path = url.split("/api", 1)[1].split("?", 1)[0]
        if path.endswith("/customFields"):
            return [{"id": pcf_id, "field": {"name": name}} for name, pcf_id in YOUTRACK_FIELDS.items()]
        return YOUTRACK_BUNDLES[path.split("/customFields/")[1].split("/")[0]]

    monkeypatch.setattr("ccpr.engine.workitems.http.request_json", request_json)
    return seen


def _configure_youtrack(capsys, project, monkeypatch):
    monkeypatch.setenv("YOUTRACK_TOKEN", "super-secret-token-value")
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)
    code, _, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))
    assert code == 0, err
    return answers


def test_propose_mappings_prints_the_proposal_using_the_filed_token(
    capsys, project, credentials_dir, tracker, monkeypatch
):
    _configure_youtrack(capsys, project, monkeypatch)

    code, out, err = _run(capsys, "propose-mappings", "--project", str(project))

    assert code == 0, err
    assert "epic: Epic" in out
    assert "story: story" in out
    assert "open: OPEN" in out
    assert {token for _, token in tracker} == {"super-secret-token-value"}
    assert "super-secret-token-value" not in out + err


def test_propose_mappings_without_a_config_fails_cleanly(capsys, project, credentials_dir):
    code, out, err = _run(capsys, "propose-mappings", "--project", str(project))

    assert code == 1
    assert "ccpr.config.yml" in err


def test_propose_mappings_needs_the_youtrack_provider(capsys, project, credentials_dir):
    _run(capsys, "write", "--project", str(project), "--answers", str(_write_answers(project, MINIMAL_ANSWERS)))

    code, out, err = _run(capsys, "propose-mappings", "--project", str(project))

    assert code == 1
    assert "there is no tracker to read mappings from" in err
    assert "youtrack" not in err


def test_propose_mappings_without_a_credentials_entry_fails_cleanly(capsys, project, credentials_dir, tracker):
    _run(capsys, "write", "--project", str(project), "--answers", str(_write_answers(project, YOUTRACK_ANSWERS)))

    code, out, err = _run(capsys, "propose-mappings", "--project", str(project))

    assert code == 1
    assert "no credentials" in err
    assert tracker == []


def test_propose_mappings_refuses_a_private_ip_http_url_without_the_opt_in_and_leaks_no_token(
    capsys, project, credentials_dir, tracker, monkeypatch
):
    monkeypatch.setenv("YOUTRACK_TOKEN", "super-secret-token-value")
    answers = _write_answers(
        project,
        YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS.replace("https://youtrack.invalid", "http://192.168.50.10:8080"),
    )
    code, _, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))
    assert code == 0, err

    code, out, err = _run(capsys, "propose-mappings", "--project", str(project))

    assert code == 1
    assert "refusing to send a token over plain http to a private IP" in err
    assert "super-secret-token-value" not in out + err
    assert "Traceback" not in err
    assert tracker == []


def test_propose_mappings_rejects_plain_http_to_a_public_host_in_the_credentials_entry(
    capsys, project, credentials_dir, tracker
):
    (project / "ccpr.config.yml").write_text(YOUTRACK_CONFIG, encoding="utf-8")
    credentials_dir.mkdir(mode=0o700)
    credentials.credentials_path().write_text(
        "credentials:\n  tracker-1:\n    base_url: http://youtrack.example.com\n    token_env: YOUTRACK_TOKEN\n",
        encoding="utf-8",
    )
    credentials.credentials_path().chmod(0o600)

    code, out, err = _run(capsys, "propose-mappings", "--project", str(project))

    assert code == 1
    assert "refusing to send a token over plain http" in err
    assert tracker == []


def test_propose_mappings_refuses_a_symlinked_config(capsys, project, credentials_dir, tmp_path):
    real = tmp_path / "real.yml"
    real.write_text("version: 1\n", encoding="utf-8")
    (project / "ccpr.config.yml").symlink_to(real)

    code, out, err = _run(capsys, "propose-mappings", "--project", str(project))

    assert code == 1
    link = project / "ccpr.config.yml"
    assert err == f"ccpr config propose-mappings: error: {link}: {SYMLINK_REASON} -- nothing done\n"


def test_propose_mappings_reports_an_invalid_config(capsys, project, credentials_dir):
    (project / "ccpr.config.yml").write_text("version: 1\nwork_items: 5\n", encoding="utf-8")

    code, out, err = _run(capsys, "propose-mappings", "--project", str(project))

    assert code == 1
    assert "work_items" in err


def test_propose_mappings_states_the_binding_on_stderr_before_asking_the_tracker(
    capsys, project, credentials_dir, tracker, monkeypatch
):
    _configure_youtrack(capsys, project, monkeypatch)
    capsys.readouterr()
    stderr_at_first_request = []
    stdout_at_first_request = []
    canned = __import__("ccpr.engine.workitems.http", fromlist=["request_json"]).request_json

    def spying_request_json(url, **kwargs):
        if not stderr_at_first_request:
            drained = capsys.readouterr()
            stdout_at_first_request.append(drained.out)
            stderr_at_first_request.append(drained.err)
        return canned(url, **kwargs)

    monkeypatch.setattr("ccpr.engine.workitems.http.request_json", spying_request_json)

    code, out, err = _run(capsys, "propose-mappings", "--project", str(project))

    assert code == 0
    assert "using $YOUTRACK_TOKEN for instance 'tracker-1'" in stderr_at_first_request[0]
    assert "using $YOUTRACK_TOKEN for" not in stdout_at_first_request[0] + out
    leaked_surfaces = out + err + stderr_at_first_request[0] + stdout_at_first_request[0]
    assert "super-secret-token-value" not in leaked_surfaces


def test_propose_mappings_lists_unmatched_tracker_values_as_comments_that_are_not_config(
    capsys, project, credentials_dir, tracker, monkeypatch
):
    _configure_youtrack(capsys, project, monkeypatch)
    YOUTRACK_BUNDLES["pcf-type"] = [{"name": "Epic"}, {"name": "Parked"}, {"name": "T\u00e2che"}]
    try:
        code, out, err = _run(capsys, "propose-mappings", "--project", str(project))
    finally:
        YOUTRACK_BUNDLES["pcf-type"] = [{"name": "Epic"}, {"name": "story"}]

    assert code == 0, err
    unmatched_lines = [line for line in out.splitlines() if "Parked" in line]
    assert unmatched_lines and all(line.startswith("#") for line in unmatched_lines)
    assert "T\u00e2che" in out
    assert yaml_free_of_unmatched(out)


def _with_type_bundle(names, run):
    YOUTRACK_BUNDLES["pcf-type"] = [{"name": name} for name in names]
    try:
        return run()
    finally:
        YOUTRACK_BUNDLES["pcf-type"] = [{"name": "Epic"}, {"name": "story"}]


def test_propose_mappings_names_the_entries_that_came_from_the_default_table(
    capsys, project, credentials_dir, tracker, monkeypatch
):
    _configure_youtrack(capsys, project, monkeypatch)

    code, out, err = _with_type_bundle(
        ["Epic", "Story", "Feature", "Cosmetics"],
        lambda: _run(capsys, "propose-mappings", "--project", str(project)),
    )

    assert code == 0, err
    guess_lines = [line for line in out.splitlines() if "default guesses" in line]
    assert len(guess_lines) == 1 and guess_lines[0].startswith("#")
    assert "type_map.story = Feature" in guess_lines[0]
    assert "type_map.bug = Cosmetics" in guess_lines[0]
    assert "type_map.epic" not in guess_lines[0]
    assert yaml_free_of_unmatched(out)


def test_propose_mappings_header_says_how_names_are_matched(capsys, project, credentials_dir, tracker, monkeypatch):
    _configure_youtrack(capsys, project, monkeypatch)

    code, out, err = _run(capsys, "propose-mappings", "--project", str(project))

    header = out.splitlines()[0]
    assert header.startswith("# proposal:")
    assert "exact name matches only" not in header
    assert "ignoring case, hyphen, space and underscore" in header
    assert "default values" in header


def test_propose_mappings_warns_in_stdout_and_stderr_when_a_tracker_value_is_unplaced(
    capsys, project, credentials_dir, tracker, monkeypatch
):
    _configure_youtrack(capsys, project, monkeypatch)

    code, out, err = _with_type_bundle(
        ["Epic", "Parked", "Blocked"],
        lambda: _run(capsys, "propose-mappings", "--project", str(project)),
    )

    assert code == 0, err
    out_lines = [line for line in out.splitlines() if "must be mapped" in line]
    assert len(out_lines) == 1 and out_lines[0].startswith("# warning:")
    assert "2 tracker values" in out_lines[0]
    assert "reading an item that has an unmapped value fails" in out_lines[0]
    err_lines = [line for line in err.splitlines() if "must be mapped" in line]
    assert len(err_lines) == 1
    assert err_lines[0].startswith("ccpr config propose-mappings: warning: ")
    assert "2 tracker values" in err_lines[0]
    assert yaml_free_of_unmatched(out)


def test_propose_mappings_warning_uses_the_singular_for_one_unplaced_value(
    capsys, project, credentials_dir, tracker, monkeypatch
):
    _configure_youtrack(capsys, project, monkeypatch)

    code, out, err = _with_type_bundle(
        ["Epic", "Parked"],
        lambda: _run(capsys, "propose-mappings", "--project", str(project)),
    )

    assert code == 0, err
    out_lines = [line for line in out.splitlines() if "must be mapped" in line]
    assert len(out_lines) == 1
    assert "1 tracker value is not placed" in out_lines[0]
    assert "tracker values" not in out_lines[0]


def test_propose_mappings_warning_counts_unplaced_values_over_all_maps(
    capsys, project, credentials_dir, tracker, monkeypatch
):
    _configure_youtrack(capsys, project, monkeypatch)
    YOUTRACK_BUNDLES["pcf-state"] = [{"name": "OPEN"}, {"name": "Parked"}]
    try:
        code, out, err = _with_type_bundle(
            ["Epic", "Blocked"],
            lambda: _run(capsys, "propose-mappings", "--project", str(project)),
        )
    finally:
        YOUTRACK_BUNDLES["pcf-state"] = [{"name": "OPEN"}]

    assert code == 0, err
    assert "# tracker values not placed in type_map: Blocked" in out
    assert "# tracker values not placed in state_map: Parked" in out
    out_lines = [line for line in out.splitlines() if "must be mapped" in line]
    assert len(out_lines) == 1 and "2 tracker values are not placed" in out_lines[0]


def test_propose_mappings_guess_line_joins_several_names_of_one_value(
    capsys, project, credentials_dir, tracker, monkeypatch
):
    _configure_youtrack(capsys, project, monkeypatch)

    code, out, err = _with_type_bundle(
        ["Epic", "Exception", "Cosmetics"],
        lambda: _run(capsys, "propose-mappings", "--project", str(project)),
    )

    assert code == 0, err
    guess_lines = [line for line in out.splitlines() if "default guesses" in line]
    assert len(guess_lines) == 1
    assert "type_map.bug = Cosmetics, Exception" in guess_lines[0]


def test_propose_mappings_prints_no_warning_when_every_tracker_value_is_placed(
    capsys, project, credentials_dir, tracker, monkeypatch
):
    _configure_youtrack(capsys, project, monkeypatch)

    code, out, err = _run(capsys, "propose-mappings", "--project", str(project))

    assert code == 0, err
    assert "must be mapped" not in out + err
    assert "warning" not in out + err


def yaml_free_of_unmatched(text):
    """The uncommented part of the output parses to exactly the three maps."""
    import yaml

    return set(yaml.safe_load(text)) == {"type_map", "state_map", "priority_map"}


def test_second_write_without_credentials_leaves_the_filed_entry_untouched(
    capsys, project, credentials_dir, monkeypatch
):
    _configure_youtrack(capsys, project, monkeypatch)
    before = credentials.credentials_path().read_text(encoding="utf-8")
    with_maps = _write_answers(
        project,
        YOUTRACK_ANSWERS.replace("    project: DEMO\n", "    project: DEMO\n    type_map: {epic: Epic}\n"),
    )

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(with_maps))

    assert code == 0, err
    assert credentials.credentials_path().read_text(encoding="utf-8") == before
    assert "type_map" in (project / "ccpr.config.yml").read_text(encoding="utf-8")


def test_config_group_help_lists_propose_mappings(capsys):
    with pytest.raises(SystemExit) as exc_info:
        _run(capsys, "--help")

    assert exc_info.value.code == 0
    assert "propose-mappings" in capsys.readouterr().out


@pytest.mark.parametrize("extra_args", [["--dry-run"], []])
def test_write_over_an_invalid_existing_config_says_nothing_is_carried_over(capsys, project, extra_args):
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: youtrack\ncompanion_level: phase\n",
        encoding="utf-8",
    )
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), *extra_args)

    assert code == 0, err
    assert "ccpr.config.yml" in err
    assert "nothing is carried over" in err
    assert "youtrack" in err  # the validation issue text


def test_write_over_an_invalid_existing_config_caps_a_long_issue_list(capsys, project):
    (project / "ccpr.config.yml").write_text(
        "version: x\nwork_items: 5\ncompanion_level: 7\nregulatory: 3\ncommands: 4\nrecipe_sources: 5\nproject: 6\n",
        encoding="utf-8",
    )
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert "more" in err
    assert len(err.splitlines()) <= 3


def test_write_prints_no_notice_for_a_valid_or_an_absent_existing_config(capsys, project):
    answers = _write_answers(project, MINIMAL_ANSWERS)
    _, _, err_absent = _run(capsys, "write", "--project", str(project), "--answers", str(answers))
    _, _, err_valid = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert "nothing is carried over" not in err_absent
    assert "nothing is carried over" not in err_valid


def test_write_over_a_config_still_carrying_default_recipe_says_the_field_was_removed(capsys, project):
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\ndefault_recipe: bugfix\n",
        encoding="utf-8",
    )
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert "default_recipe" in err and "removed" in err
    assert "default_recipe" not in (project / "ccpr.config.yml").read_text(encoding="utf-8")


# ------------------------------------- invalid existing config and ccpr_version

INVALID_YOUTRACK_BODY = "version: 1\nwork_items:\n  provider: youtrack\ncompanion_level: phase\n"
PIN_REFUSAL = (
    "ccpr config write: error: {path} is invalid and its ccpr_version cannot be kept ({reason}) -- "
    "nothing written; repair the file by hand, or delete it, run ``ccpr config write`` again "
    "and have the human run ``ccpr config pin-version``."
)


def _write_existing_config(project, text):
    path = project / "ccpr.config.yml"
    path.write_bytes(text.encode("utf-8"))
    return path


def test_write_over_an_invalid_config_with_a_valid_pin_keeps_the_pin_and_says_so(capsys, project):
    config_path = _write_existing_config(project, INVALID_YOUTRACK_BODY + "ccpr_version: 0.4.2\n")
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert "ccpr_version: 0.4.2" in config_path.read_text(encoding="utf-8")
    assert "provider: files" in config_path.read_text(encoding="utf-8")
    assert f"{config_path} is invalid, so nothing is carried over from it except ccpr_version 0.4.2: " in err
    assert "youtrack" in err


def test_write_over_an_invalid_config_with_an_invisible_character_and_a_valid_pin_keeps_the_pin(capsys, project):
    config_path = _write_existing_config(project, "ccpr_version: 0.4.2\n# \u200b\nwork_items: x\n")
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert "ccpr_version: 0.4.2" in config_path.read_text(encoding="utf-8")
    assert "except ccpr_version 0.4.2" in err


def test_write_json_over_an_invalid_config_with_a_valid_pin_carries_the_pin_and_keeps_the_notice_on_stderr(
    capsys, project
):
    _write_existing_config(project, INVALID_YOUTRACK_BODY + "ccpr_version: 0.4.2\n")
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--json")

    assert code == 0, err
    assert json.loads(out)["config"]["ccpr_version"] == "0.4.2"
    assert "except ccpr_version 0.4.2" in err


def test_write_dry_run_over_an_invalid_config_with_a_valid_pin_keeps_the_pin_in_the_diff(capsys, project):
    original = INVALID_YOUTRACK_BODY + "ccpr_version: 0.4.2\n"
    config_path = _write_existing_config(project, original)
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--dry-run")

    assert code == 0, err
    assert "except ccpr_version 0.4.2" in err
    assert "-ccpr_version" not in out and "+ccpr_version" not in out
    assert " ccpr_version: 0.4.2" in out
    assert config_path.read_text(encoding="utf-8") == original


@pytest.mark.parametrize(
    "pin_line, reason",
    [
        ("ccpr_version: banana", "ccpr_version 'banana' is not a PEP 440 version"),
        ("ccpr_version: 1", "ccpr_version must be a string, got int"),
        ("ccpr_version: 0.4", "ccpr_version must be a string, got float"),
        ("ccpr_version: 2026-01-01", "ccpr_version must be a string, got date"),
    ],
)
@pytest.mark.parametrize("extra_args", [["--dry-run"], []])
def test_write_over_an_invalid_config_with_an_invalid_pin_is_refused_and_leaves_the_file(
    capsys, project, pin_line, reason, extra_args
):
    original = INVALID_YOUTRACK_BODY + pin_line + "\n"
    config_path = _write_existing_config(project, original)
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), *extra_args)

    assert code == 1
    assert err.strip() == PIN_REFUSAL.format(path=config_path, reason=reason)
    assert out == ""
    assert config_path.read_bytes() == original.encode("utf-8")


@pytest.mark.parametrize(
    "body, reason",
    [
        ("version: 1\nwork_items: [\nccpr_version: 0.4.2\n", "not valid YAML: "),
        ("ccpr_version: 2026-99-99\n", "not valid YAML: "),
        ("ccpr_version: 0.4.2\nnested: " + "[" * 3000 + "]" * 3000 + "\n", "not valid YAML: "),
    ],
)
def test_write_over_a_config_that_is_not_readable_yaml_is_refused_and_leaves_the_file(capsys, project, body, reason):
    config_path = _write_existing_config(project, body)
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 1
    assert "unexpected" not in err
    assert len(err.strip().splitlines()) == 1
    assert err.startswith(
        f"ccpr config write: error: {config_path} is invalid and its ccpr_version cannot be kept ({reason}"
    )
    assert err.strip().endswith(
        ") -- nothing written; repair the file by hand, or delete it, run ``ccpr config write`` again "
        "and have the human run ``ccpr config pin-version``."
    )
    assert config_path.read_bytes() == body.encode("utf-8")


@pytest.mark.parametrize("extra_args", [[], ["--dry-run"]])
@pytest.mark.parametrize(
    "body",
    [
        "ccpr_version: 0.4.2\n# \u200b\nwork_items: [\n",
        "ccpr_version: 2026-99-99\n# \u200b\n",
    ],
)
def test_write_over_a_config_with_an_invisible_character_that_is_not_readable_yaml_is_refused_and_leaves_the_file(
    capsys, project, body, extra_args
):
    config_path = _write_existing_config(project, body)
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), *extra_args)

    assert code == 1
    assert "unexpected" not in err
    assert len(err.strip().splitlines()) == 1
    assert err.startswith(
        f"ccpr config write: error: {config_path} is invalid and its ccpr_version cannot be kept (not valid YAML: "
    )
    assert err.strip().endswith(
        ") -- nothing written; repair the file by hand, or delete it, run ``ccpr config write`` again "
        "and have the human run ``ccpr config pin-version``."
    )
    assert config_path.read_bytes() == body.encode("utf-8")


def test_write_over_a_config_that_cannot_be_decoded_is_refused_and_leaves_the_file(capsys, project):
    config_path = project / "ccpr.config.yml"
    config_path.write_bytes(b"version: 1\nccpr_version: \xff\xfe\n")
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 1
    assert "its ccpr_version cannot be kept (could not read file: " in err
    assert config_path.read_bytes() == b"version: 1\nccpr_version: \xff\xfe\n"


@pytest.mark.parametrize("body", ["- a\n- b\n", "just text\n", ""])
def test_write_over_a_config_whose_top_level_is_not_a_mapping_is_written_as_before(capsys, project, body):
    config_path = _write_existing_config(project, body)
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert "nothing is carried over from it:" in err and "except" not in err
    assert "ccpr_version" not in config_path.read_text(encoding="utf-8")


def test_write_over_an_invalid_config_with_a_null_pin_is_written_as_before(capsys, project):
    config_path = _write_existing_config(project, INVALID_YOUTRACK_BODY + "ccpr_version:\n")
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert "nothing is carried over from it:" in err and "except" not in err
    assert "ccpr_version" not in config_path.read_text(encoding="utf-8")


def test_the_way_out_of_a_refused_pin_works_through_the_cli(capsys, project):
    config_path = _write_existing_config(project, INVALID_YOUTRACK_BODY + "ccpr_version: banana\n")
    answers = _write_answers(project, MINIMAL_ANSWERS)
    code, _, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))
    assert code == 1
    assert "delete it, run ``ccpr config write`` again and have the human run ``ccpr config pin-version``" in err

    config_path.unlink()
    code, _, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))
    assert code == 0, err
    code, _, err = _run(capsys, "pin-version", "0.4.2", "--project", str(project))
    assert code == 0, err

    assert "ccpr_version: 0.4.2" in config_path.read_text(encoding="utf-8")


# ------------------------------------------------ symbolic instance (IC-154)


def _file_instance_credentials(base_url="https://youtrack.invalid", **entry_fields):
    entry_fields.setdefault("token_env", "YOUTRACK_TOKEN")
    credentials.upsert_credential("tracker-1", credentials.CredentialEntry(base_url=base_url, **entry_fields))


def test_show_with_an_instance_reports_the_found_credential_and_never_prints_the_stored_host(
    capsys, project, credentials_dir
):
    _file_instance_credentials()
    (project / "ccpr.config.yml").write_text(YOUTRACK_CONFIG, encoding="utf-8")

    code, out, err = _run(capsys, "show", "--project", str(project))

    assert code == 0, err
    assert "instance: tracker-1" in out
    assert "youtrack credentials: found ($YOUTRACK_TOKEN)" in out
    assert "youtrack.invalid" not in out + err


def test_show_with_an_instance_without_a_local_entry_names_the_instance(capsys, project, credentials_dir):
    (project / "ccpr.config.yml").write_text(YOUTRACK_CONFIG, encoding="utf-8")

    code, out, err = _run(capsys, "show", "--project", str(project))

    assert code == 0, err
    assert "not found for instance 'tracker-1'" in out
    assert "run `ccpr config credentials --answers <file>` (checked " in out
    assert "config write" not in out.split("credentials: not found")[1]


def test_show_json_with_an_instance_reports_credentials_existence_and_the_instance(capsys, project, credentials_dir):
    _file_instance_credentials()
    (project / "ccpr.config.yml").write_text(YOUTRACK_CONFIG, encoding="utf-8")

    code, out, err = _run(capsys, "show", "--project", str(project), "--json")

    payload = json.loads(out)
    assert payload["config"]["work_items"]["youtrack"]["instance"] == "tracker-1"
    assert payload["youtrack_credentials"] == {"exists": True, "source": "$YOUTRACK_TOKEN"}
    assert "youtrack.invalid" not in out


def test_show_warns_about_a_private_ip_instance_by_name_not_by_host(capsys, project, credentials_dir):
    _file_instance_credentials(base_url="http://10.0.0.5:8080", allow_insecure_http=True)
    (project / "ccpr.config.yml").write_text(YOUTRACK_CONFIG, encoding="utf-8")

    code, out, err = _run(capsys, "show", "--project", str(project))

    assert code == 0, err
    assert "unencrypted" in out.lower()
    assert "tracker-1" in out
    assert "10.0.0.5" not in out


def test_propose_mappings_with_an_instance_uses_the_stored_host_and_token(
    capsys, project, credentials_dir, tracker, monkeypatch
):
    monkeypatch.setenv("YOUTRACK_TOKEN", "super-secret-token-value")
    _file_instance_credentials()
    (project / "ccpr.config.yml").write_text(YOUTRACK_CONFIG, encoding="utf-8")

    code, out, err = _run(capsys, "propose-mappings", "--project", str(project))

    assert code == 0, err
    assert "epic: Epic" in out
    assert {token for _, token in tracker} == {"super-secret-token-value"}
    assert all(url.startswith("https://youtrack.invalid/api/") for url, _ in tracker)
    assert "instance 'tracker-1'" in err
    assert "youtrack.invalid" not in err


def test_write_with_an_instance_puts_the_host_in_the_credentials_file_and_only_the_name_in_the_config(
    capsys, project, credentials_dir
):
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS + "  login: jdoe\n")

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    config_text = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "instance: tracker-1" in config_text
    assert "youtrack.invalid" not in config_text
    assert "base_url" not in config_text
    assert credentials.has_credential("tracker-1") == (True, "$YOUTRACK_TOKEN")
    assert credentials.resolve_login("tracker-1") == "jdoe"
    assert (
        f"binding $YOUTRACK_TOKEN to https://youtrack.invalid (instance 'tracker-1') in {credentials.credentials_path()}"
        in out
    )


def test_write_with_an_instance_json_reports_instance_and_bound_host(capsys, project, credentials_dir):
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--json")

    payload = json.loads(out)
    assert payload["credentials_instance"] == "tracker-1"
    assert payload["credentials_base_url"] == "https://youtrack.invalid"
    assert "youtrack.invalid" not in json.dumps(payload["config"])


def test_write_with_an_instance_dry_run_writes_no_credentials(capsys, project, credentials_dir):
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--dry-run")

    assert code == 0, err
    assert not credentials.credentials_path().exists()
    assert "dry run" in out


def test_write_with_an_instance_but_no_credentials_answer_leaves_a_filed_entry_untouched(
    capsys, project, credentials_dir
):
    credentials.upsert_credential(
        "tracker-1", credentials.CredentialEntry(token_env="OTHER", base_url="https://youtrack.invalid")
    )
    answers = _write_answers(project, YOUTRACK_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert credentials.has_credential("tracker-1") == (True, "$OTHER")


def test_write_with_an_instance_keeps_the_login_already_filed_for_it(capsys, project, credentials_dir):
    credentials.upsert_credential(
        "tracker-1",
        credentials.CredentialEntry(token_env="OLD", base_url="https://youtrack.invalid", login="jdoe"),
    )
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert "login jdoe" in out
    assert credentials.resolve_login("tracker-1") == "jdoe"


@pytest.mark.parametrize(
    "credentials_answer",
    [
        "youtrack_credentials:\n  token_env: YOUTRACK_TOKEN\n",
        "youtrack_credentials:\n  token_env: YOUTRACK_TOKEN\n  base_url: http://youtrack.example.invalid\n",
        "youtrack_credentials:\n  token_env: YOUTRACK_TOKEN\n  base_url: 'https://legit.example:443@evil.example'\n",
    ],
)
def test_write_with_an_instance_rejects_missing_or_unusable_credentials_base_url_before_writing_anything(
    capsys, project, credentials_dir, credentials_answer
):
    answers = _write_answers(project, YOUTRACK_ANSWERS + credentials_answer)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 1
    assert not (project / "ccpr.config.yml").exists()
    assert not credentials.credentials_path().exists()


LEGACY_URL_KEYED_CREDENTIALS = "youtrack_credentials:\n  token_env: YOUTRACK_TOKEN\n"


@pytest.mark.parametrize(
    ("instance_line", "credentials_answer"),
    [
        ("", YOUTRACK_CREDENTIALS),
        ("    instance: tracker-1\n", YOUTRACK_CREDENTIALS),
        ("", LEGACY_URL_KEYED_CREDENTIALS),
    ],
    ids=["base_url alone", "next to instance", "base_url alone, credentials without base_url"],
)
def test_write_refuses_answers_with_a_base_url_and_writes_nothing(
    capsys, project, credentials_dir, instance_line, credentials_answer
):
    config = project / "ccpr.config.yml"
    config.write_text(MINIMAL_CONFIG, encoding="utf-8")
    answers = _write_answers(
        project,
        YOUTRACK_ANSWERS.replace(
            "    instance: tracker-1\n", instance_line + "    base_url: https://youtrack.example.com\n"
        )
        + credentials_answer,
    )

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code != 0
    assert config.read_text(encoding="utf-8") == MINIMAL_CONFIG
    assert not credentials.credentials_path().exists()
    assert "base_url is no longer allowed in ccpr.config.yml" in err
    assert "ccpr config write" in err
    assert "youtrack.example.com" not in out + err


def test_write_over_an_existing_config_with_a_base_url_replaces_it_with_the_instance_form(
    capsys, project, credentials_dir
):
    config = project / "ccpr.config.yml"
    config.write_text(
        "version: 1\nwork_items:\n  provider: youtrack\n  youtrack:\n"
        "    base_url: https://youtrack.example.com\n    project: DEMO\ncompanion_level: phase\n",
        encoding="utf-8",
    )
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    text = config.read_text(encoding="utf-8")
    assert "instance: tracker-1" in text
    assert "youtrack.example.com" not in text
    assert "base_url" in err


def _file_instance_at(base_url):
    credentials.upsert_credential("tracker-1", credentials.CredentialEntry(token_env="OLD", base_url=base_url))


def test_write_with_an_instance_states_a_rebinding_to_a_different_host(capsys, project, credentials_dir):
    _file_instance_at("https://old.example.com")
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert "rebinding: https://old.example.com -> https://youtrack.invalid" in out
    assert credentials.filed_instance_base_url("tracker-1") == "https://youtrack.invalid"


def test_write_with_an_instance_dry_run_states_the_rebinding_and_changes_nothing(capsys, project, credentials_dir):
    _file_instance_at("https://old.example.com")
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--dry-run")

    assert code == 0, err
    assert "rebinding: https://old.example.com -> https://youtrack.invalid" in out
    assert credentials.filed_instance_base_url("tracker-1") == "https://old.example.com"


def test_write_with_an_instance_json_carries_the_previous_base_url(capsys, project, credentials_dir):
    _file_instance_at("https://old.example.com")
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--json")

    payload = json.loads(out)
    assert payload["credentials_previous_base_url"] == "https://old.example.com"
    assert payload["credentials_base_url"] == "https://youtrack.invalid"


@pytest.mark.parametrize("filed", [None, "https://youtrack.invalid", "https://YouTrack.invalid:443/"])
def test_write_with_an_instance_says_nothing_about_rebinding_for_a_new_or_same_host(
    capsys, project, credentials_dir, filed
):
    if filed is not None:
        _file_instance_at(filed)
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--json")

    assert json.loads(out)["credentials_previous_base_url"] is None


# ------------------------------------------------------------ pin-version

PINNED_CONFIG = "# kept by the project\nversion: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n"
PIN_VERSION_WAY = "ccpr config pin-version <version>"


def _install_fake_ccpr(tmp_path, monkeypatch, version):
    site_dir = tmp_path / "fake-site"
    dist_info = site_dir / f"ccpr-{version}.dist-info"
    dist_info.mkdir(parents=True)
    (dist_info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: ccpr\nVersion: {version}\n")
    monkeypatch.syspath_prepend(str(site_dir))


def _no_installed_ccpr(monkeypatch):
    def not_found(name):
        raise config_cmd.versioning.importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(config_cmd.versioning.importlib.metadata, "version", not_found)


def _config_text(project):
    return (project / "ccpr.config.yml").read_text(encoding="utf-8")


def test_pin_version_without_an_argument_writes_the_installed_version(capsys, project, tmp_path, monkeypatch):
    _install_fake_ccpr(tmp_path, monkeypatch, "0.4.1")
    (project / "ccpr.config.yml").write_text(PINNED_CONFIG, encoding="utf-8")

    code, out, err = _run(capsys, "pin-version", "--project", str(project))

    assert code == 0, err
    assert "ccpr_version: 0.4.1" in _config_text(project)
    assert "0.4.1" in out


def test_pin_version_with_an_argument_writes_exactly_the_argument(capsys, project, tmp_path, monkeypatch):
    _install_fake_ccpr(tmp_path, monkeypatch, "0.4.1")
    (project / "ccpr.config.yml").write_text(PINNED_CONFIG, encoding="utf-8")

    code, out, err = _run(capsys, "pin-version", "0.3.0.dev2", "--project", str(project))

    assert code == 0, err
    assert "ccpr_version: 0.3.0.dev2" in _config_text(project)
    assert "0.4.1" not in _config_text(project)


def test_pin_version_keeps_the_other_keys_as_config_write_would(capsys, project, tmp_path, monkeypatch):
    _install_fake_ccpr(tmp_path, monkeypatch, "0.4.1")
    (project / "ccpr.config.yml").write_text(PINNED_CONFIG, encoding="utf-8")
    answers = _write_answers(project, MINIMAL_ANSWERS)
    _run(capsys, "write", "--project", str(project), "--answers", str(answers))
    after_write = _config_text(project)

    code, _, err = _run(capsys, "pin-version", "--project", str(project))

    assert code == 0, err
    assert _config_text(project).replace("ccpr_version: 0.4.1\n", "") == after_write


def test_pin_version_with_an_unknown_installed_version_is_refused_before_anything_is_written(
    capsys, project, monkeypatch
):
    _no_installed_ccpr(monkeypatch)
    (project / "ccpr.config.yml").write_text(PINNED_CONFIG, encoding="utf-8")
    before = (project / "ccpr.config.yml").read_bytes()

    code, out, err = _run(capsys, "pin-version", "--project", str(project))

    assert code == 1
    assert "0+unknown" in err
    assert "(no ccpr distribution found)" in err
    assert "a version must be passed" in err
    assert PIN_VERSION_WAY in err
    assert (project / "ccpr.config.yml").read_bytes() == before


def test_pin_version_with_an_invalid_version_is_refused_and_writes_nothing(capsys, project, monkeypatch):
    (project / "ccpr.config.yml").write_text(PINNED_CONFIG, encoding="utf-8")
    before = (project / "ccpr.config.yml").read_bytes()

    code, out, err = _run(capsys, "pin-version", "v-one", "--project", str(project))

    assert code == 1
    assert "not a valid version: v-one" in err
    assert "0.4.0" in err
    assert PIN_VERSION_WAY in err
    assert (project / "ccpr.config.yml").read_bytes() == before


def test_pin_version_refuses_the_unknown_version_as_an_explicit_argument(capsys, project):
    (project / "ccpr.config.yml").write_text(PINNED_CONFIG, encoding="utf-8")
    before = (project / "ccpr.config.yml").read_bytes()

    code, out, err = _run(capsys, "pin-version", "0+unknown", "--project", str(project))

    assert code == 1
    assert err == (
        "ccpr config pin-version: error: 0+unknown is not a version that can be pinned "
        "(it means no ccpr distribution was found); run `ccpr config pin-version <version>`\n"
    )
    assert (project / "ccpr.config.yml").read_bytes() == before


def test_pin_version_without_a_config_is_refused_and_creates_none(capsys, project):
    code, out, err = _run(capsys, "pin-version", "0.4.0", "--project", str(project))

    assert code == 1
    assert "ccpr.config.yml" in err
    assert not (project / "ccpr.config.yml").exists()


def test_pin_version_refuses_to_follow_a_symlinked_config(capsys, project, tmp_path):
    target = tmp_path / "elsewhere.yml"
    target.write_text(PINNED_CONFIG, encoding="utf-8")
    (project / "ccpr.config.yml").symlink_to(target)

    code, out, err = _run(capsys, "pin-version", "0.4.0", "--project", str(project))

    assert code == 1
    link = project / "ccpr.config.yml"
    assert err == f"ccpr config pin-version: error: {link}: {SYMLINK_REASON} -- nothing done\n"
    assert target.read_text(encoding="utf-8") == PINNED_CONFIG


def test_pin_version_with_an_invalid_config_is_refused_and_writes_nothing(capsys, project):
    (project / "ccpr.config.yml").write_text("version: 1\nnot_a_field: 1\n", encoding="utf-8")

    code, out, err = _run(capsys, "pin-version", "0.4.0", "--project", str(project))

    assert code == 1
    assert "not_a_field" in err
    assert "unexpected" not in err
    assert _config_text(project) == "version: 1\nnot_a_field: 1\n"


def test_write_leaves_a_pinned_ccpr_version_unchanged(capsys, project):
    (project / "ccpr.config.yml").write_text(PINNED_CONFIG + "ccpr_version: 0.3.0\n", encoding="utf-8")
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, _, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert "ccpr_version: 0.3.0" in _config_text(project)


def test_write_does_not_set_ccpr_version_when_the_config_has_none(capsys, project, tmp_path, monkeypatch):
    _install_fake_ccpr(tmp_path, monkeypatch, "0.4.1")
    (project / "ccpr.config.yml").write_text(PINNED_CONFIG, encoding="utf-8")
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, _, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert "ccpr_version" not in _config_text(project)


def test_write_does_not_set_ccpr_version_for_a_new_config(capsys, project, tmp_path, monkeypatch):
    _install_fake_ccpr(tmp_path, monkeypatch, "0.4.1")
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, _, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert "ccpr_version" not in _config_text(project)


def test_write_rejects_ccpr_version_in_an_answers_file(capsys, project):
    """The strict answers loader refuses `ccpr_version`: `SetupAnswers` has no
    such field, so no config is written.
    """
    answers = _write_answers(project, MINIMAL_ANSWERS + "ccpr_version: 0.4.0\n")

    code, _, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 1
    assert not (project / "ccpr.config.yml").exists()


# ------------------------------------------------------- permission-mode


@pytest.fixture
def home_dir(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    return home


def _local_settings_path(project):
    return project / ".claude" / "settings.local.json"


def _local_settings(project):
    return json.loads(_local_settings_path(project).read_text(encoding="utf-8"))


def _write_local_settings(project, text):
    path = _local_settings_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize("mode", ["acceptEdits", "auto"])
def test_permission_mode_creates_settings_local_json_with_just_that_key(capsys, project, home_dir, mode):
    code, out, err = _run(capsys, "permission-mode", mode, "--project", str(project))

    assert code == 0, err
    assert _local_settings(project) == {"permissions": {"defaultMode": mode}}
    assert "(was " not in out
    assert out.strip() == f"set permissions.defaultMode {mode} in {_local_settings_path(project)}"


@pytest.mark.parametrize("mode", ["default", "bypassPermissions", "plan", "dontAsk", "", "AUTO", "auto "])
def test_permission_mode_refuses_any_other_value_and_writes_nothing(capsys, project, home_dir, mode):
    with pytest.raises(SystemExit) as exc_info:
        _run(capsys, "permission-mode", mode, "--project", str(project))

    assert exc_info.value.code == 2
    assert not _local_settings_path(project).exists()


def test_permission_mode_refusal_leaves_an_existing_file_byte_identical(capsys, project, home_dir):
    text = '{"permissions": {"defaultMode": "auto"}}'
    path = _write_local_settings(project, text)

    with pytest.raises(SystemExit):
        _run(capsys, "permission-mode", "bypassPermissions", "--project", str(project))

    assert path.read_text(encoding="utf-8") == text


def test_permission_mode_requires_a_mode(capsys, project, home_dir):
    with pytest.raises(SystemExit) as exc_info:
        _run(capsys, "permission-mode", "--project", str(project))

    assert exc_info.value.code == 2
    assert not _local_settings_path(project).exists()


def test_permission_mode_writes_only_settings_local_json(capsys, project, home_dir):
    shared = project / ".claude" / "settings.json"
    shared.parent.mkdir()
    shared.write_bytes(b'{"permissions": {"ask": ["Bash(x:*)"]}}\n')
    before = shared.read_bytes()

    code, _, err = _run(capsys, "permission-mode", "auto", "--project", str(project))

    assert code == 0, err
    assert shared.read_bytes() == before
    assert list(home_dir.rglob("*")) == []


def test_permission_mode_keeps_every_other_entry(capsys, project, home_dir):
    _write_local_settings(
        project,
        json.dumps(
            {
                "env": {"A": "1"},
                "permissions": {"allow": ["Bash(ls:*)", "Bash(git status:*)"], "defaultMode": "acceptEdits"},
            }
        ),
    )

    code, _, err = _run(capsys, "permission-mode", "auto", "--project", str(project))

    assert code == 0, err
    assert _local_settings(project) == {
        "env": {"A": "1"},
        "permissions": {"allow": ["Bash(ls:*)", "Bash(git status:*)"], "defaultMode": "auto"},
    }


def test_permission_mode_adds_the_key_to_permissions_that_have_none(capsys, project, home_dir):
    _write_local_settings(project, json.dumps({"permissions": {"allow": ["Bash(ls:*)"]}}))

    code, out, err = _run(capsys, "permission-mode", "acceptEdits", "--project", str(project))

    assert code == 0, err
    assert _local_settings(project) == {"permissions": {"allow": ["Bash(ls:*)"], "defaultMode": "acceptEdits"}}
    assert "(was " not in out
    assert out.strip() == f"set permissions.defaultMode acceptEdits in {_local_settings_path(project)}"


def test_permission_mode_names_the_replaced_value(capsys, project, home_dir):
    _write_local_settings(project, json.dumps({"permissions": {"defaultMode": "bypassPermissions"}}))

    code, out, err = _run(capsys, "permission-mode", "auto", "--project", str(project))

    assert code == 0, err
    assert "bypassPermissions" in out and "auto" in out
    assert _local_settings(project)["permissions"]["defaultMode"] == "auto"


@pytest.mark.parametrize("text", ["{not json", "[]", '{"permissions": []}'])
def test_permission_mode_refuses_an_unusable_file_and_leaves_it_byte_identical(capsys, project, home_dir, text):
    path = _write_local_settings(project, text)

    code, out, err = _run(capsys, "permission-mode", "auto", "--project", str(project))

    assert code == 1
    assert "settings.local.json" in err
    assert path.read_text(encoding="utf-8") == text


def test_permission_mode_refuses_a_non_utf8_file_and_leaves_it_byte_identical(capsys, project, home_dir):
    path = _local_settings_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\xff\xfe{")

    code, _, err = _run(capsys, "permission-mode", "auto", "--project", str(project))

    assert code == 1
    assert "settings.local.json" in err
    assert path.read_bytes() == b"\xff\xfe{"


def test_permission_mode_refuses_an_unreadable_file_and_leaves_it_byte_identical(
    capsys, project, home_dir, monkeypatch
):
    path = _write_local_settings(project, "{}")
    real_read_text = Path.read_text

    def read_text(self, *args, **kwargs):
        if self == path:
            raise PermissionError(13, "Permission denied")
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)

    code, _, err = _run(capsys, "permission-mode", "auto", "--project", str(project))

    assert code == 1
    assert "settings.local.json" in err
    assert real_read_text(path, encoding="utf-8") == "{}"


def test_permission_mode_never_writes_through_a_symlink(capsys, project, home_dir, tmp_path):
    target = tmp_path / "elsewhere.json"
    target.write_text("{}", encoding="utf-8")
    link = _local_settings_path(project)
    link.parent.mkdir(parents=True)
    link.symlink_to(target)

    code, _, err = _run(capsys, "permission-mode", "auto", "--project", str(project))

    assert code == 1
    assert "symlink" in err
    assert target.read_text(encoding="utf-8") == "{}"


# ------------------------------------- credentials pre-check before any write

URL_KEYED_CREDENTIALS = (
    "credentials:\n"
    "  tracker-1:\n    base_url: https://youtrack.invalid\n    token_env: YOUTRACK_TOKEN\n"
    "  https://old.example.com:\n    token_env: OLD_TOKEN\n"
)


def _file_url_keyed_credentials(credentials_dir):
    credentials_dir.mkdir(parents=True, exist_ok=True)
    credentials_dir.chmod(0o700)
    path = credentials_dir / "credentials.yml"
    path.write_text(URL_KEYED_CREDENTIALS, encoding="utf-8")
    path.chmod(0o600)
    return path


def _assert_refused_before_writing(code, err):
    assert code != 0
    assert "https://old.example.com" in err
    assert "nothing written" in err
    assert "delete that entry, then run `ccpr config write`" in err


@pytest.mark.parametrize(
    "credentials_answer", ["", YOUTRACK_CREDENTIALS], ids=["no-credentials-answer", "credentials-answer"]
)
def test_write_with_an_invalid_credentials_file_changes_neither_file(
    capsys, project, credentials_dir, credentials_answer
):
    (project / "ccpr.config.yml").write_text(MINIMAL_CONFIG, encoding="utf-8")
    credentials_path = _file_url_keyed_credentials(credentials_dir)
    config_before = (project / "ccpr.config.yml").read_bytes()
    credentials_before = credentials_path.read_bytes()
    answers = _write_answers(project, YOUTRACK_ANSWERS + credentials_answer)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    _assert_refused_before_writing(code, err)
    assert (project / "ccpr.config.yml").read_bytes() == config_before
    assert credentials_path.read_bytes() == credentials_before


def test_write_with_an_invalid_credentials_file_creates_no_config(capsys, project, credentials_dir):
    _file_url_keyed_credentials(credentials_dir)
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    _assert_refused_before_writing(code, err)
    assert not (project / "ccpr.config.yml").exists()


def test_write_dry_run_refuses_an_invalid_credentials_file_like_a_real_write(capsys, project, credentials_dir):
    (project / "ccpr.config.yml").write_text(MINIMAL_CONFIG, encoding="utf-8")
    _file_url_keyed_credentials(credentials_dir)
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)
    real_code, _, real_err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers), "--dry-run")

    _assert_refused_before_writing(code, err)
    assert (code, err) == (real_code, real_err)


def test_write_with_the_files_provider_ignores_an_invalid_credentials_file(capsys, project, credentials_dir):
    _file_url_keyed_credentials(credentials_dir)
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert (project / "ccpr.config.yml").is_file()


def test_write_youtrack_without_a_credentials_file_writes_the_config(capsys, project, credentials_dir):
    answers = _write_answers(project, YOUTRACK_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert (project / "ccpr.config.yml").is_file()
    assert not credentials_dir.exists()


# ------------------------------- insecure-http warning on write (IC-72)

INSECURE_CREDENTIALS = (
    "youtrack_credentials:\n  base_url: http://10.0.0.5:8080\n  token_env: YOUTRACK_TOKEN\n"
    "  allow_insecure_http: true\n"
)


def _write_with(capsys, project, tmp_path, answers_text, *flags):
    answers = _write_answers(tmp_path, answers_text)
    return _run(capsys, "write", "--project", str(project), "--answers", str(answers), *flags)


def test_write_with_insecure_credentials_prints_the_warning_after_the_binding(
    capsys, project, credentials_dir, tmp_path
):
    code, out, err = _write_with(capsys, project, tmp_path, YOUTRACK_ANSWERS + INSECURE_CREDENTIALS)

    assert code == 0, err
    warning = next(line for line in out.splitlines() if "unencrypted" in line.lower())
    assert "instance 'tracker-1'" in warning
    assert "10.0.0.5" not in warning
    assert out.index("binding ") < out.index(warning)


def test_write_json_with_insecure_credentials_reports_the_warning_key(capsys, project, credentials_dir, tmp_path):
    code, out, err = _write_with(capsys, project, tmp_path, YOUTRACK_ANSWERS + INSECURE_CREDENTIALS, "--json")

    assert code == 0, err
    assert "unencrypted" in json.loads(out)["insecure_http_warning"].lower()


def test_write_dry_run_judges_the_answers_entry_and_writes_nothing(capsys, project, credentials_dir, tmp_path):
    code, out, err = _write_with(capsys, project, tmp_path, YOUTRACK_ANSWERS + INSECURE_CREDENTIALS, "--dry-run")

    assert code == 0, err
    assert "unencrypted" in out.lower()
    assert not (project / "ccpr.config.yml").exists()
    assert credentials.has_credential("tracker-1")[0] is False


def test_write_dry_run_json_judges_the_answers_entry(capsys, project, credentials_dir, tmp_path):
    code, out, err = _write_with(
        capsys, project, tmp_path, YOUTRACK_ANSWERS + INSECURE_CREDENTIALS, "--dry-run", "--json"
    )

    assert code == 0, err
    assert "unencrypted" in json.loads(out)["insecure_http_warning"].lower()


def test_write_without_credentials_in_the_answers_warns_for_the_filed_entry(capsys, project, credentials_dir, tmp_path):
    credentials.upsert_credential(
        "tracker-1",
        credentials.CredentialEntry(token_env="X", allow_insecure_http=True, base_url="http://10.0.0.5:8080"),
    )

    code, out, err = _write_with(capsys, project, tmp_path, YOUTRACK_ANSWERS)

    assert code == 0, err
    assert "unencrypted" in out.lower()


def test_write_dry_run_without_credentials_in_the_answers_warns_for_the_filed_entry(
    capsys, project, credentials_dir, tmp_path
):
    credentials.upsert_credential(
        "tracker-1",
        credentials.CredentialEntry(token_env="X", allow_insecure_http=True, base_url="http://10.0.0.5:8080"),
    )

    code, out, err = _write_with(capsys, project, tmp_path, YOUTRACK_ANSWERS, "--dry-run")

    assert code == 0, err
    assert "unencrypted" in out.lower()


def test_write_succeeds_without_a_warning_when_reading_the_credentials_file_fails_afterwards(
    capsys, project, credentials_dir, tmp_path, monkeypatch
):
    real_load = credentials.load_credentials_file

    def load_failing_once_the_config_is_written(*args, **kwargs):
        if (project / "ccpr.config.yml").exists():
            raise PermissionError("denied")
        return real_load(*args, **kwargs)

    monkeypatch.setattr(credentials, "load_credentials_file", load_failing_once_the_config_is_written)

    code, out, err = _write_with(capsys, project, tmp_path, YOUTRACK_ANSWERS)

    assert code == 0, err
    assert (project / "ccpr.config.yml").is_file()
    assert "unencrypted" not in out.lower()


def test_write_with_an_https_entry_prints_no_warning(capsys, project, credentials_dir, tmp_path):
    https_opt_in = YOUTRACK_CREDENTIALS + "  allow_insecure_http: true\n"
    # The second write over the same project is intended: it checks the re-write path too.
    code, out, err = _write_with(capsys, project, tmp_path, YOUTRACK_ANSWERS + https_opt_in)
    code_json, out_json, err_json = _write_with(capsys, project, tmp_path, YOUTRACK_ANSWERS + https_opt_in, "--json")

    assert code == 0 and code_json == 0, err + err_json
    assert "unencrypted" not in out.lower()
    assert "insecure_http_warning" not in json.loads(out_json)


def test_write_with_the_files_provider_prints_no_warning(capsys, project, credentials_dir, tmp_path):
    credentials.upsert_credential(
        "tracker-1",
        credentials.CredentialEntry(token_env="X", allow_insecure_http=True, base_url="http://10.0.0.5:8080"),
    )

    code, out, err = _write_with(capsys, project, tmp_path, MINIMAL_ANSWERS)

    assert code == 0, err
    assert "unencrypted" not in out.lower()


def test_write_insecure_http_warning_never_reveals_the_token(capsys, project, credentials_dir, tmp_path, monkeypatch):
    monkeypatch.setenv("YOUTRACK_TOKEN", "super-secret-token-value")

    for flags in ((), ("--json",), ("--dry-run",)):
        code, out, err = _write_with(capsys, project, tmp_path, YOUTRACK_ANSWERS + INSECURE_CREDENTIALS, *flags)
        assert code == 0, err
        assert "super-secret-token-value" not in out + err


def _youtrack_project_config(**youtrack_fields):
    from ccpr.schema.config import ProjectConfig
    from ccpr.schema.loader import load_dataclass

    data = {
        "version": 1,
        "work_items": {
            "provider": "youtrack",
            "youtrack": {"instance": "tracker-1", "project": "DEMO", **youtrack_fields},
        },
        "companion_level": "phase",
    }
    config, issues = load_dataclass(data, ProjectConfig)
    assert issues == []
    return config


def test_render_config_yaml_leaves_milestone_field_out_while_it_has_its_default():
    text = config_cmd.render_config_yaml(_youtrack_project_config())

    assert "milestone_field" not in text


def test_render_config_yaml_keeps_a_custom_milestone_field():
    text = config_cmd.render_config_yaml(_youtrack_project_config(milestone_field="Releases"))

    assert "milestone_field: Releases" in text


def _config_with_backlog_review(backlog_review):
    from ccpr.schema.config import ProjectConfig
    from ccpr.schema.loader import load_dataclass

    data = {"version": 1, "work_items": {"provider": "files"}, "companion_level": "phase"}
    if backlog_review is not None:
        data["backlog_review"] = backlog_review
    config, issues = load_dataclass(data, ProjectConfig)
    assert issues == []
    return config


def test_render_config_yaml_leaves_backlog_review_out_while_it_has_its_default():
    for backlog_review in (None, {}, {"ask_without_milestone": True}):
        text = config_cmd.render_config_yaml(_config_with_backlog_review(backlog_review))

        assert "backlog_review" not in text, backlog_review


def test_render_config_yaml_writes_backlog_review_when_ask_without_milestone_is_false():
    text = config_cmd.render_config_yaml(_config_with_backlog_review({"ask_without_milestone": False}))

    assert "backlog_review:\n  ask_without_milestone: false\n" in text


BACKLOG_REVIEW_OFF = "backlog_review:\n  ask_without_milestone: false\n"


def test_write_carries_over_backlog_review_false_and_writes_nothing_for_the_default(capsys, project, tmp_path):
    config_path = project / "ccpr.config.yml"
    config_path.write_text(MINIMAL_CONFIG + BACKLOG_REVIEW_OFF, encoding="utf-8")

    code, _, err = _write_with(capsys, project, tmp_path, MINIMAL_ANSWERS)

    assert code == 0, err
    assert BACKLOG_REVIEW_OFF in config_path.read_text(encoding="utf-8")

    config_path.write_text(MINIMAL_CONFIG + "backlog_review:\n  ask_without_milestone: true\n", encoding="utf-8")

    code, _, err = _write_with(capsys, project, tmp_path, MINIMAL_ANSWERS)

    assert code == 0, err
    assert "backlog_review" not in config_path.read_text(encoding="utf-8")


def test_detect_json_accepts_backlog_review_false_and_lists_a_non_bool_value_as_an_issue(capsys, project):
    config_path = project / "ccpr.config.yml"
    config_path.write_text(MINIMAL_CONFIG + BACKLOG_REVIEW_OFF, encoding="utf-8")

    assert "config_issues" not in _detect_json(capsys, project)

    config_path.write_text(MINIMAL_CONFIG + "backlog_review:\n  ask_without_milestone: 'no'\n", encoding="utf-8")

    issues = _detect_json(capsys, project)["config_issues"]
    assert len(issues) == 1
    assert "backlog_review.ask_without_milestone" in issues[0]


# ---------------------------------------- detect: problems of an existing config


def _detect_json(capsys, project):
    code, out, err = _run(capsys, "detect", "--project", str(project), "--json")
    assert code == 0, err
    return json.loads(out)


def _make_directory_config(project):
    (project / "ccpr.config.yml").mkdir()
    return f"{project / 'ccpr.config.yml'}: <config>: is not a regular file"


SYMLINK_REASON = (
    "is a symlink; ccpr config show, write, propose-mappings and pin-version refuse to follow it, "
    "replace the link by a regular file with the same content (or remove it for a first write)"
)

SYMLINK_ISSUE_TAIL = f"<config>: {SYMLINK_REASON}"


def _symlink_issue(project):
    return f"{project / 'ccpr.config.yml'}: {SYMLINK_ISSUE_TAIL}"


def _make_invalid_yaml_config(project):
    (project / "ccpr.config.yml").write_text("version: [1\n", encoding="utf-8")
    return None


def test_detect_json_lists_the_issue_of_a_config_directory(capsys, project):
    expected = _make_directory_config(project)

    payload = _detect_json(capsys, project)

    assert payload["config_issues"] == [expected]
    assert payload["existing_config"] is True


def test_detect_json_lists_a_dangling_config_symlink_as_not_a_regular_file_and_as_a_symlink(capsys, project):
    (project / "ccpr.config.yml").symlink_to(project / "nowhere.yml")

    payload = _detect_json(capsys, project)

    assert payload["config_issues"] == [
        f"{project / 'ccpr.config.yml'}: <config>: is not a regular file",
        _symlink_issue(project),
    ]
    assert payload["existing_config"] is True


@pytest.mark.parametrize("inside", [False, True], ids=["target-outside-project", "target-inside-project"])
def test_detect_json_lists_a_symlink_to_a_valid_config_as_the_only_issue(capsys, project, tmp_path, inside):
    target = (project / "real-config.yml") if inside else (tmp_path / "real-config.yml")
    target.write_text(MINIMAL_CONFIG, encoding="utf-8")
    (project / "ccpr.config.yml").symlink_to(target)

    payload = _detect_json(capsys, project)

    assert payload["config_issues"] == [_symlink_issue(project)]
    assert payload["existing_config"] is True


def test_detect_json_lists_the_load_issue_and_the_symlink_issue_of_a_symlink_to_an_invalid_config(
    capsys, project, tmp_path
):
    target = tmp_path / "real-config.yml"
    target.write_text("version: [1\n", encoding="utf-8")
    (project / "ccpr.config.yml").symlink_to(target)
    from ccpr.resolver import load_config

    load_issues = [issue.format() for issue in load_config(project).issues]

    payload = _detect_json(capsys, project)

    assert load_issues
    assert payload["config_issues"] == [*load_issues, _symlink_issue(project)]


def test_detect_text_prints_one_config_issue_line_for_a_symlink_to_a_valid_config(capsys, project, tmp_path):
    target = tmp_path / "real-config.yml"
    target.write_text(MINIMAL_CONFIG, encoding="utf-8")
    (project / "ccpr.config.yml").symlink_to(target)

    code, out, err = _run(capsys, "detect", "--project", str(project))

    assert code == 0, err
    assert [line for line in out.splitlines() if line.startswith("config issue: ")] == [
        f"config issue: {_symlink_issue(project)}"
    ]


def test_replacing_the_symlink_by_a_regular_file_with_its_content_clears_the_issue_and_show_works(
    capsys, project, tmp_path
):
    target = tmp_path / "real-config.yml"
    target.write_text(MINIMAL_CONFIG, encoding="utf-8")
    link = project / "ccpr.config.yml"
    link.symlink_to(target)
    assert _detect_json(capsys, project)["config_issues"] == [_symlink_issue(project)]
    code, _, err = _run(capsys, "show", "--project", str(project))
    assert code != 0
    assert f"ccpr config show: error: {link}: {SYMLINK_REASON} -- nothing done" in err

    link.unlink()
    link.write_text(target.read_text(encoding="utf-8"), encoding="utf-8")

    assert "config_issues" not in _detect_json(capsys, project)
    code, _, err = _run(capsys, "show", "--project", str(project))
    assert code == 0, err


def test_detect_json_lists_the_issues_of_an_invalid_yaml_config(capsys, project):
    _make_invalid_yaml_config(project)
    from ccpr.resolver import load_config

    expected = [issue.format() for issue in load_config(project).issues]

    payload = _detect_json(capsys, project)

    assert expected
    assert payload["config_issues"] == expected
    assert all(str(project / "ccpr.config.yml") in issue for issue in payload["config_issues"])


def test_detect_json_leaves_out_config_issues_for_a_valid_or_an_absent_config(capsys, project):
    assert "config_issues" not in _detect_json(capsys, project)

    (project / "ccpr.config.yml").write_text(MINIMAL_CONFIG, encoding="utf-8")

    assert "config_issues" not in _detect_json(capsys, project)


def test_detect_text_prints_one_config_issue_line_after_the_existing_config_line(capsys, project):
    expected = _make_directory_config(project)

    code, out, err = _run(capsys, "detect", "--project", str(project))

    assert code == 0, err
    lines = out.splitlines()
    index = lines.index("existing config: True")
    assert lines[index + 1] == f"config issue: {expected}"
    assert [line for line in lines if line.startswith("config issue: ")] == [f"config issue: {expected}"]


def test_detect_text_prints_one_separate_config_issue_line_per_issue_in_order(capsys, project, monkeypatch):
    monkeypatch.setattr(config_cmd, "config_issues", lambda _root: ["first problem", "second problem"])

    code, out, err = _run(capsys, "detect", "--project", str(project))

    assert code == 0, err
    lines = out.splitlines()
    index = lines.index("existing config: False")
    assert lines[index + 1 : index + 3] == ["config issue: first problem", "config issue: second problem"]
    assert len([line for line in lines if line.startswith("config issue: ")]) == 2


def test_detect_text_prints_no_config_issue_line_for_a_valid_config(capsys, project):
    (project / "ccpr.config.yml").write_text(MINIMAL_CONFIG, encoding="utf-8")

    code, out, err = _run(capsys, "detect", "--project", str(project))

    assert code == 0, err
    assert "config issue" not in out


def test_detect_reports_no_issues_again_after_the_broken_config_is_removed(capsys, project):
    _make_directory_config(project)
    assert "config_issues" in _detect_json(capsys, project)

    (project / "ccpr.config.yml").rmdir()
    payload = _detect_json(capsys, project)

    assert "config_issues" not in payload
    assert payload["existing_config"] is False


def test_detect_json_lists_the_could_not_read_issue_of_an_unreadable_config(capsys, project):
    config = project / "ccpr.config.yml"
    config.write_text(MINIMAL_CONFIG, encoding="utf-8")
    config.chmod(0o000)
    try:
        if os.access(config, os.R_OK):
            pytest.skip("file modes are not enforced for this user")
        payload = _detect_json(capsys, project)
    finally:
        config.chmod(0o644)

    assert any("could not read file" in issue for issue in payload["config_issues"])


def test_detect_json_lists_a_fifo_config_as_not_a_regular_file_without_blocking(capsys, project):
    import signal

    if not hasattr(os, "mkfifo") or not hasattr(signal, "alarm"):
        pytest.skip("FIFOs or alarms are not supported here")
    os.mkfifo(project / "ccpr.config.yml")

    def _blocked(_signum, _frame):
        raise AssertionError("config detect blocked on the FIFO")

    previous = signal.signal(signal.SIGALRM, _blocked)
    signal.alarm(10)
    try:
        payload = _detect_json(capsys, project)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)

    assert any("is not a regular file" in issue for issue in payload["config_issues"])


def test_detect_json_lists_the_field_issue_of_a_schema_invalid_config(capsys, project):
    (project / "ccpr.config.yml").write_text("version: 99\n", encoding="utf-8")

    payload = _detect_json(capsys, project)

    assert payload["config_issues"]
    assert any("work_items: missing required field" in issue for issue in payload["config_issues"])


def test_detect_text_strips_escape_sequences_from_a_config_issue_line(capsys, project, monkeypatch):
    monkeypatch.setattr(config_cmd, "config_issues", lambda _root: ["\x1b[31mred"])

    code, out, err = _run(capsys, "detect", "--project", str(project))

    assert code == 0, err
    assert "\x1b" not in out
    assert "config issue: " in out


def test_detect_json_keeps_the_raw_config_issue_string(capsys, project, monkeypatch):
    monkeypatch.setattr(config_cmd, "config_issues", lambda _root: ["\x1b[31mred"])

    assert _detect_json(capsys, project)["config_issues"] == ["\x1b[31mred"]


# ------------------------------------- the one symlink check of the config path


def test_config_symlink_reason_is_none_for_a_regular_file_and_for_an_absent_path(tmp_path):
    regular = tmp_path / "ccpr.config.yml"
    regular.write_text(MINIMAL_CONFIG, encoding="utf-8")

    assert config_symlink_reason(regular) is None
    assert config_symlink_reason(tmp_path / "absent.yml") is None


def test_config_symlink_reason_names_the_way_out_for_a_link_to_a_file_and_for_a_dangling_link(tmp_path):
    target = tmp_path / "real.yml"
    target.write_text(MINIMAL_CONFIG, encoding="utf-8")
    to_file = tmp_path / "to-file.yml"
    to_file.symlink_to(target)
    dangling = tmp_path / "dangling.yml"
    dangling.symlink_to(tmp_path / "nowhere.yml")

    assert config_symlink_reason(to_file) == SYMLINK_REASON
    assert config_symlink_reason(dangling) == SYMLINK_REASON


def test_show_names_the_way_out_when_the_config_is_a_symlink(capsys, project, tmp_path):
    target = tmp_path / "real.yml"
    target.write_text(MINIMAL_CONFIG, encoding="utf-8")
    link = project / "ccpr.config.yml"
    link.symlink_to(target)

    code, _, err = _run(capsys, "show", "--project", str(project))

    assert code == 1
    assert err == f"ccpr config show: error: {link}: {SYMLINK_REASON} -- nothing done\n"


def test_write_names_the_way_out_when_the_config_is_a_symlink_and_writes_nothing(capsys, project, tmp_path):
    target = tmp_path / "real.yml"
    target.write_text(MINIMAL_CONFIG, encoding="utf-8")
    link = project / "ccpr.config.yml"
    link.symlink_to(target)
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 1
    assert err == f"ccpr config write: error: {link}: {SYMLINK_REASON} -- nothing written\n"
    assert link.is_symlink()
    assert target.read_text(encoding="utf-8") == MINIMAL_CONFIG


def test_write_succeeds_after_the_way_out_the_refusal_names(capsys, project, tmp_path):
    target = tmp_path / "real.yml"
    target.write_text(MINIMAL_CONFIG, encoding="utf-8")
    link = project / "ccpr.config.yml"
    link.symlink_to(target)
    answers = _write_answers(project, MINIMAL_ANSWERS)
    code, _, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))
    assert code == 1
    assert "replace the link by a regular file with the same content" in err

    link.unlink()
    link.write_text(target.read_text(encoding="utf-8"), encoding="utf-8")
    code, _, err = _run(capsys, "write", "--project", str(project), "--answers", str(answers))

    assert code == 0, err
    assert not link.is_symlink()
    assert link.is_file()
    written = link.read_text(encoding="utf-8")
    assert "provider: files" in written
    assert "companion_level: phase" in written


def test_detect_reports_no_issue_for_a_project_reached_through_a_symlinked_parent_directory(capsys, tmp_path):
    real_parent = tmp_path / "real"
    project = _init_repo(real_parent / "p")
    (project / "ccpr.config.yml").write_text(MINIMAL_CONFIG, encoding="utf-8")
    (tmp_path / "link").symlink_to(real_parent)

    payload = _detect_json(capsys, tmp_path / "link" / "p")

    assert "config_issues" not in payload


# ------------------------------------------------ credentials subcommand

KNOWN_TOKEN = "known-token-value-4883"


def _credentials_run(capsys, project, answers, *flags):
    return _run(capsys, "credentials", "--project", str(project), "--answers", str(answers), *flags)


def _binding_line(instance="tracker-1"):
    return f"binding $YOUTRACK_TOKEN to https://youtrack.invalid (instance {instance!r}) in {credentials.credentials_path()}"


def test_credentials_files_the_entry_and_writes_no_config(capsys, project, credentials_dir, monkeypatch):
    monkeypatch.setenv("YOUTRACK_TOKEN", KNOWN_TOKEN)
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS + "  login: jdoe\n")

    code, out, err = _credentials_run(capsys, project, answers)

    assert code == 0, err
    assert _binding_line() + " (login jdoe)" in out
    assert f"wrote {credentials.credentials_path()}" in out
    assert credentials.has_credential("tracker-1") == (True, "$YOUTRACK_TOKEN")
    assert credentials.filed_instance_base_url("tracker-1") == "https://youtrack.invalid"
    assert credentials.resolve_login("tracker-1") == "jdoe"
    assert not (project / "ccpr.config.yml").exists()
    assert KNOWN_TOKEN not in out + err


def test_credentials_dry_run_writes_neither_file(capsys, project, credentials_dir, monkeypatch):
    monkeypatch.setenv("YOUTRACK_TOKEN", KNOWN_TOKEN)
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _credentials_run(capsys, project, answers, "--dry-run")

    assert code == 0, err
    assert _binding_line() in out
    assert f"dry run -- {credentials.credentials_path()} not written" in out
    assert not credentials.credentials_path().exists()
    assert not (project / "ccpr.config.yml").exists()
    assert KNOWN_TOKEN not in out + err


def test_credentials_states_a_rebinding_to_a_different_host(capsys, project, credentials_dir):
    _file_instance_at("https://old.example.com")
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _credentials_run(capsys, project, answers, "--dry-run")

    assert code == 0, err
    assert "rebinding: https://old.example.com -> https://youtrack.invalid" in out
    assert credentials.filed_instance_base_url("tracker-1") == "https://old.example.com"


def test_credentials_says_nothing_about_rebinding_for_a_new_instance(capsys, project, credentials_dir):
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _credentials_run(capsys, project, answers)

    assert code == 0, err
    assert "rebinding" not in out


def test_credentials_prints_the_unencrypted_token_warning_after_the_binding(capsys, project, credentials_dir):
    answers = _write_answers(project, YOUTRACK_ANSWERS + INSECURE_CREDENTIALS)

    code, out, err = _credentials_run(capsys, project, answers, "--dry-run")

    assert code == 0, err
    warning = next(line for line in out.splitlines() if "unencrypted" in line.lower())
    assert "instance 'tracker-1'" in warning
    assert out.index("binding ") < out.index(warning)
    assert not credentials.credentials_path().exists()


def test_credentials_json_carries_the_credentials_keys_and_the_warning(capsys, project, credentials_dir):
    answers = _write_answers(project, YOUTRACK_ANSWERS + INSECURE_CREDENTIALS)

    code, out, err = _credentials_run(capsys, project, answers, "--json")

    assert code == 0, err
    payload = json.loads(out)
    assert payload == {
        "credentials_written": True,
        "credentials_path": str(credentials.credentials_path()),
        "credentials_source": "$YOUTRACK_TOKEN",
        "credentials_base_url": "http://10.0.0.5:8080",
        "credentials_instance": "tracker-1",
        "credentials_previous_base_url": None,
        "credentials_login": None,
        "insecure_http_warning": payload["insecure_http_warning"],
    }
    assert "unencrypted" in payload["insecure_http_warning"].lower()


def test_credentials_json_dry_run_reports_nothing_written_and_no_warning_key_for_https(
    capsys, project, credentials_dir
):
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _credentials_run(capsys, project, answers, "--json", "--dry-run")

    assert code == 0, err
    payload = json.loads(out)
    assert payload["credentials_written"] is False
    assert "insecure_http_warning" not in payload
    assert not credentials.credentials_path().exists()


def test_credentials_refuses_a_missing_answers_file(capsys, project, credentials_dir):
    code, out, err = _credentials_run(capsys, project, project / "absent.yml")

    assert code == 2
    assert "ccpr config credentials: error: --answers" in err
    assert "no such file" in err
    assert not credentials.credentials_path().exists()


def test_credentials_refuses_invalid_answers_and_writes_nothing(capsys, project, credentials_dir):
    answers = _write_answers(project, "companion_level: phase\n")

    code, out, err = _credentials_run(capsys, project, answers)

    assert code == 1
    assert "ccpr config credentials: error:" in err
    assert "invalid answers -- nothing written" in err
    assert not credentials.credentials_path().exists()


def test_credentials_refuses_the_files_provider(capsys, project, credentials_dir):
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _credentials_run(capsys, project, answers)

    assert code == 1
    assert "ccpr config credentials: error: work_items.provider is not 'youtrack' -- nothing written" in err
    assert not credentials.credentials_path().exists()


def test_credentials_refuses_answers_without_youtrack_credentials(capsys, project, credentials_dir):
    answers = _write_answers(project, YOUTRACK_ANSWERS)

    code, out, err = _credentials_run(capsys, project, answers)

    assert code == 1
    assert "ccpr config credentials: error: answers have no youtrack_credentials -- nothing written" in err
    assert not credentials.credentials_path().exists()


def test_credentials_refuses_a_broken_credentials_file_and_changes_nothing(capsys, project, credentials_dir):
    broken = credentials_dir / "credentials.yml"
    broken.parent.mkdir(parents=True, exist_ok=True)
    broken.write_text("credentials:\n  tracker-1: [unterminated\n", encoding="utf-8")
    broken.chmod(0o600)
    before = broken.read_bytes()
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _credentials_run(capsys, project, answers)

    assert code == 1
    assert "ccpr config credentials: error:" in err
    assert err.rstrip().endswith("-- nothing written")
    assert broken.read_bytes() == before
    assert not (project / "ccpr.config.yml").exists()


def test_credentials_reports_a_failed_write_of_the_credentials_file(capsys, project, credentials_dir, monkeypatch):
    def failing_upsert(*args, **kwargs):
        raise credentials.CredentialsError("disk full")

    monkeypatch.setattr(credentials, "upsert_credential", failing_upsert)
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _credentials_run(capsys, project, answers)

    assert code == 1
    assert "ccpr config credentials: error: disk full -- credentials not written" in err


def test_credentials_leaves_an_existing_config_untouched(capsys, project, credentials_dir):
    config = project / "ccpr.config.yml"
    config.write_text(MINIMAL_CONFIG, encoding="utf-8")
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    code, out, err = _credentials_run(capsys, project, answers)

    assert code == 0, err
    assert config.read_text(encoding="utf-8") == MINIMAL_CONFIG


# ------------------------------------------- propose-mappings --answers


def _propose_with(capsys, project, answers):
    return _run(capsys, "propose-mappings", "--project", str(project), "--answers", str(answers))


def test_propose_mappings_with_answers_needs_no_config_and_uses_the_filed_credentials(
    capsys, project, credentials_dir, tracker, monkeypatch
):
    monkeypatch.setenv("YOUTRACK_TOKEN", KNOWN_TOKEN)
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)
    assert _credentials_run(capsys, project, answers)[0] == 0
    assert not (project / "ccpr.config.yml").exists()

    code, out, err = _propose_with(capsys, project, answers)

    assert code == 0, err
    assert "epic: Epic" in out
    assert "using $YOUTRACK_TOKEN for instance 'tracker-1'" in err
    assert {token for _, token in tracker} == {KNOWN_TOKEN}
    assert KNOWN_TOKEN not in out + err
    assert not (project / "ccpr.config.yml").exists()


def test_propose_mappings_answers_win_over_an_existing_config_with_another_instance(
    capsys, project, credentials_dir, tracker, monkeypatch
):
    monkeypatch.setenv("YOUTRACK_TOKEN", KNOWN_TOKEN)
    (project / "ccpr.config.yml").write_text(YOUTRACK_CONFIG.replace("tracker-1", "other-instance"), encoding="utf-8")
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)
    assert _credentials_run(capsys, project, answers)[0] == 0

    code, out, err = _propose_with(capsys, project, answers)

    assert code == 0, err
    assert "tracker-1" in err
    assert "other-instance" not in err
    assert tracker


def test_propose_mappings_with_answers_ignores_an_invalid_config(
    capsys, project, credentials_dir, tracker, monkeypatch
):
    monkeypatch.setenv("YOUTRACK_TOKEN", KNOWN_TOKEN)
    (project / "ccpr.config.yml").write_text("version: 1\nnonsense: [\n", encoding="utf-8")
    answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)
    assert _credentials_run(capsys, project, answers)[0] == 0

    code, out, err = _propose_with(capsys, project, answers)

    assert code == 0, err
    assert "epic: Epic" in out


def test_propose_mappings_with_answers_refuses_the_files_provider(capsys, project, credentials_dir, tracker):
    answers = _write_answers(project, MINIMAL_ANSWERS)

    code, out, err = _propose_with(capsys, project, answers)

    assert code == 1
    assert "there is no tracker to read mappings from" in err
    assert tracker == []


def test_propose_mappings_with_answers_refuses_a_youtrack_provider_without_a_youtrack_block(
    capsys, project, credentials_dir, tracker
):
    answers = _write_answers(project, "work_items:\n  provider: youtrack\ncompanion_level: phase\n")

    code, out, err = _propose_with(capsys, project, answers)

    assert code == 1
    assert "ccpr config propose-mappings: error:" in err
    assert "invalid answers" in err
    assert tracker == []


def test_propose_mappings_with_answers_refuses_a_missing_answers_file(capsys, project, credentials_dir, tracker):
    code, out, err = _propose_with(capsys, project, project / "absent.yml")

    assert code == 2
    assert "ccpr config propose-mappings: error: --answers" in err
    assert "no such file" in err
    assert tracker == []


def test_propose_mappings_with_answers_refuses_invalid_answers(capsys, project, credentials_dir, tracker):
    answers = _write_answers(project, "companion_level: phase\n")

    code, out, err = _propose_with(capsys, project, answers)

    assert code == 1
    assert "ccpr config propose-mappings: error:" in err
    assert "invalid answers -- nothing written" not in err
    assert tracker == []


def test_propose_mappings_with_answers_without_a_credentials_entry_fails_cleanly(
    capsys, project, credentials_dir, tracker
):
    answers = _write_answers(project, YOUTRACK_ANSWERS)

    code, out, err = _propose_with(capsys, project, answers)

    assert code == 1
    assert "no credentials" in err
    assert "run `ccpr config credentials --answers <file>` to add them" in err
    assert "config write" not in err
    assert tracker == []


# ------------------------------------------- the setup order: credentials, proposal, one write


def test_the_setup_order_files_credentials_then_proposes_then_writes_the_config_once_without_them(
    capsys, project, credentials_dir, tracker, monkeypatch
):
    monkeypatch.setenv("YOUTRACK_TOKEN", KNOWN_TOKEN)
    first_answers = _write_answers(project, YOUTRACK_ANSWERS + YOUTRACK_CREDENTIALS)

    assert _credentials_run(capsys, project, first_answers)[0] == 0
    assert not (project / "ccpr.config.yml").exists()
    code, out, err = _propose_with(capsys, project, first_answers)
    assert code == 0, err
    filed = credentials.credentials_path().read_text(encoding="utf-8")

    completed = YOUTRACK_ANSWERS.replace(
        "    project: DEMO\n",
        "    project: DEMO\n    type_map: {epic: Epic}\n    state_map: {open: Open}\n    priority_map: {high: Major}\n",
    )
    final_answers = _write_answers(project, completed)
    code, out, err = _run(capsys, "write", "--project", str(project), "--answers", str(final_answers))

    assert code == 0, err
    config = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "type_map" in config
    assert "youtrack.invalid" not in config
    assert credentials.credentials_path().read_text(encoding="utf-8") == filed
    assert "binding" not in out
