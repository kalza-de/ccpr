"""`config write` and `config pin-version` rebuild `ccpr.config.yml` from the validated config, so YAML comments do not survive."""

from pathlib import Path

import pytest

from ccpr import cli

from _cli_engine_test_helpers import init_repo

COMMANDS = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"
COMMENTED_CONFIG = "# kept by hand\nversion: 1\nwork_items:\n  provider: files  # the default\ncompanion_level: phase\n"


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "ccpr.config.yml").write_text(COMMENTED_CONFIG, encoding="utf-8")
    return root


def _section(heading):
    text = COMMANDS.read_text(encoding="utf-8")
    start = text.index(heading)
    return " ".join(text[start : text.index("\n### ", start)].split())


def test_pin_version_drops_the_yaml_comments_of_the_config(project, capsys):
    exit_code = cli.main(["config", "pin-version", "1.0", "--project", str(project)])

    assert exit_code == 0, capsys.readouterr().err
    written = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "#" not in written
    assert "ccpr_version: '1.0'" in written or "ccpr_version: 1.0" in written


def test_config_write_drops_the_yaml_comments_of_the_config(project, capsys):
    answers = project / "answers.yml"
    answers.write_text("work_items:\n  provider: files\ncompanion_level: exceptions\n", encoding="utf-8")

    exit_code = cli.main(["config", "write", "--project", str(project), "--answers", str(answers)])

    assert exit_code == 0, capsys.readouterr().err
    written = (project / "ccpr.config.yml").read_text(encoding="utf-8")
    assert "#" not in written
    assert "companion_level: exceptions" in written


def test_the_handbook_says_config_write_drops_yaml_comments():
    assert (
        "`config write` rewrites the whole file from the merged config, so YAML comments in an existing `ccpr.config.yml` are dropped."
        in _section("### `ccpr config write`")
    )


def test_the_handbook_says_pin_version_drops_yaml_comments():
    assert (
        "It rewrites the whole file from the loaded config, so YAML comments in `ccpr.config.yml` are dropped."
        in _section("### `ccpr config pin-version`")
    )


def test_the_handbook_says_a_pin_during_an_open_run_is_allowed_for_the_unchanged_criterion():
    section = _section("### `ccpr config pin-version`")
    assert "A pin during an open run is allowed" in section
    assert "the gate's `unchanged` criterion ignores a `ccpr.config.yml` change" in section
    assert "that only sets `ccpr_version`" in section
    assert "a `read_only` phase still fails on it" in section
