"""A config command refused because ccpr.config.yml is invalid prints its
issues and ends with one `<prog>: error: <file> is invalid -- nothing done`
line on stderr; the exit code is 1.
"""

import pytest

from ccpr import cli

from _cli_engine_test_helpers import init_repo

INVALID_CONFIG = "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\nno_such_field: 1\n"


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "ccpr.config.yml").write_text(INVALID_CONFIG, encoding="utf-8")
    return root


@pytest.mark.parametrize(
    "subcommand",
    [["show"], ["propose-mappings"], ["pin-version", "1.0"]],
    ids=["show", "propose-mappings", "pin-version"],
)
def test_an_invalid_config_ends_with_an_error_line_naming_the_file(project, capsys, subcommand):
    exit_code = cli.main(["config", *subcommand, "--project", str(project)])

    assert exit_code == 1
    last_line = capsys.readouterr().err.rstrip("\n").split("\n")[-1]
    assert last_line == f"ccpr config {subcommand[0]}: error: {project / 'ccpr.config.yml'} is invalid -- nothing done"
