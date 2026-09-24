"""Regression test for the autouse `CCPR_CONFIG_DIR` isolation fixture
in `conftest.py` -- guards against any test accidentally touching the
real `~/.config/ccpr` (or `%APPDATA%\\ccpr` on Windows) credentials
location, without every test having to opt in itself.
"""

import os

from ccpr import credentials


def test_ccpr_config_dir_is_set_automatically_without_an_explicit_fixture(tmp_path):
    # No fixture requested here beyond the built-in `tmp_path` -- the
    # autouse fixture in conftest.py must still have pointed
    # CCPR_CONFIG_DIR somewhere under this test's own tmp directory.
    assert "CCPR_CONFIG_DIR" in os.environ
    resolved = credentials.credentials_dir()
    assert resolved != credentials.Path.home() / ".config" / "ccpr"


def test_ccpr_config_dir_default_still_reachable_for_tests_that_opt_out(monkeypatch):
    # A test that deliberately targets the platform-default location
    # (see test_credentials.py) must still be able to delenv the
    # autouse override and monkeypatch platform/home as before.
    monkeypatch.delenv("CCPR_CONFIG_DIR", raising=False)
    monkeypatch.setattr(credentials.sys, "platform", "linux")

    assert credentials.credentials_dir() == credentials.Path.home() / ".config" / "ccpr"
