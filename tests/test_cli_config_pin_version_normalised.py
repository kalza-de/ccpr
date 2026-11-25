"""`ccpr config pin-version <version>` stores the PEP 440 normalised spelling of
the version it was given, and prints that stored value.
"""

import pytest
import yaml

from ccpr import cli

from _cli_engine_test_helpers import init_repo

CONFIG = "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n"


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "ccpr.config.yml").write_text(CONFIG, encoding="utf-8")
    return root


def _stored_version(project):
    return yaml.safe_load((project / "ccpr.config.yml").read_text(encoding="utf-8"))["ccpr_version"]


@pytest.mark.parametrize(
    ("requested", "stored"),
    [("01.0", "1.0"), ("v1.0", "1.0"), ("1.0", "1.0"), ("1.0.0", "1.0.0"), ("1.0rc1", "1.0rc1")],
)
def test_pin_version_stores_the_normalised_version_and_prints_it(project, capsys, requested, stored):
    exit_code = cli.main(["config", "pin-version", requested, "--project", str(project)])

    assert exit_code == 0, capsys.readouterr().err
    assert _stored_version(project) == stored
    assert capsys.readouterr().out.startswith(f"pinned ccpr_version {stored} in ")
