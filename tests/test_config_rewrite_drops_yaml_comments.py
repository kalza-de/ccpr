"""`config write` and `config pin-version` rebuild `ccpr.config.yml` from the validated config, so YAML comments do not survive."""

import pytest

from ccpr import cli

from _cli_engine_test_helpers import init_repo

COMMENTED_CONFIG = "# kept by hand\nversion: 1\nwork_items:\n  provider: files  # the default\ncompanion_level: phase\n"


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "ccpr.config.yml").write_text(COMMENTED_CONFIG, encoding="utf-8")
    return root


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
