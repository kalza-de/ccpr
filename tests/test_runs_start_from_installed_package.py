"""`ccpr runs start` from an installed package, outside any ccpr git checkout.

ccpr is installed with `uv tool install` from a git tag of a throwaway clone (not from
the working tree), so the version chain of the build backend is exercised too: the run
file records the version the tag names. Needs `uv` and network access; deselect offline
with `-m "not build"`.
"""

import json
from pathlib import Path

import pytest

from _cli_engine_test_helpers import commit_all, init_repo
from _uv_isolation import isolated_uv_environment, run_checked, tagged_clone

pytestmark = pytest.mark.build

_TAG = "v9.9.9"


def _real_uv_tool_listings():
    """The names of the entries directly in the real uv tool directory and in the real
    uv tool executable directory, as `uv tool dir` and `uv tool dir --bin` name them for
    the inherited environment (not the isolated one). A missing directory lists as empty.
    """
    listings = {}
    for label, command in {"tool dir": ["uv", "tool", "dir"], "tool bin dir": ["uv", "tool", "dir", "--bin"]}.items():
        directory = Path(run_checked(command, Path.cwd()))
        listings[label] = sorted(entry.name for entry in directory.iterdir()) if directory.is_dir() else []
    return listings


def test_runs_start_works_from_a_tool_installed_from_a_git_tag(tmp_path):
    env = isolated_uv_environment(tmp_path)
    real_listings_before = _real_uv_tool_listings()
    clone = tagged_clone(tmp_path, _TAG)

    run_checked(["uv", "tool", "install", "-q", f"git+{clone.as_uri()}@{_TAG}"], tmp_path, env)

    project_root = init_repo(tmp_path / "project")
    (project_root / "ccpr.config.yml").write_text(
        'version: 1\nwork_items:\n  provider: files\ncompanion_level: step\ncommands:\n  tests: "true"\n'
        f'ccpr_version: "{_TAG.removeprefix("v")}"\n',
        encoding="utf-8",
    )
    commit_all(project_root, "initial project state")
    installed_ccpr = tmp_path / "uv-tool-bin" / "ccpr"
    # no PYTHONPATH: the installed package is what runs
    clean_env = {
        "PATH": "/usr/bin:/bin",
        "CCPR_CONFIG_DIR": str(tmp_path / "ccpr-config"),
    }
    started = run_checked([str(installed_ccpr), "runs", "start", "bugfix", "--json"], project_root, clean_env)

    assert json.loads(started)["ccpr_version"] == _TAG.removeprefix("v")
    assert _real_uv_tool_listings() == real_listings_before
