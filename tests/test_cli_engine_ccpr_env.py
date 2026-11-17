"""`ccpr_env` builds the environment a launched ccpr gets; none of it may name the
project root of whoever runs the tests."""

from pathlib import Path

from _cli_engine_test_helpers import ccpr_env


def test_an_inherited_claude_project_dir_is_not_passed_on(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", "/somewhere/else")

    launched = ccpr_env(tmp_path)

    assert "CLAUDE_PROJECT_DIR" not in launched


def test_claude_project_dir_in_an_explicit_env_is_dropped_too(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", "/somewhere/else")
    explicit = {"PATH": "/usr/bin", "CLAUDE_PROJECT_DIR": "/also/somewhere/else"}

    launched = ccpr_env(tmp_path, explicit)

    assert "CLAUDE_PROJECT_DIR" not in launched
    assert launched["PATH"] == "/usr/bin"
    assert Path(launched["PYTHONPATH"]) == tmp_path
    assert explicit["CLAUDE_PROJECT_DIR"] == "/also/somewhere/else"
