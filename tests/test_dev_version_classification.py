"""The version string an editable dev checkout reports after a tag sorts after that tag.

Measured in a throwaway clone with a fresh tag and a throwaway venv, both under
`tmp_path`; nothing is installed into the project's `.venv`. Needs `uv` and
network access (build backend, PyYAML, packaging); deselect offline with
`-m "not build"`.
"""

import os
import subprocess
from pathlib import Path

import pytest

from ccpr.versioning import NEWER, OLDER, classify

REPO_ROOT = Path(__file__).resolve().parent.parent

pytestmark = pytest.mark.build

_TIMEOUT_SECONDS = 300
_TAG = "v0.4.0"
_GIT_IDENTITY = ["-c", "user.name=ccpr-test", "-c", "user.email=ccpr-test@example.invalid"]


def _run(command, cwd, env=None):
    result = subprocess.run(command, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=_TIMEOUT_SECONDS)
    assert result.returncode == 0, f"{command} failed:\n{result.stderr}"
    return result.stdout.strip()


def _git(clone, *args):
    return _run(["git", *_GIT_IDENTITY, *args], clone)


def _isolated_uv_environment(tmp_path):
    env = {**os.environ}
    for name, directory in {
        "UV_CACHE_DIR": "uv-cache",
        "UV_TOOL_DIR": "uv-tools",
        "UV_TOOL_BIN_DIR": "uv-tool-bin",
    }.items():
        env[name] = str(tmp_path / directory)
    for name in ("UV_CACHE_DIR", "UV_TOOL_DIR", "UV_TOOL_BIN_DIR"):
        assert Path(env[name]).resolve().is_relative_to(tmp_path.resolve()), f"{name} points outside tmp_path"
    return env


@pytest.fixture
def dev_version_after_tag(tmp_path):
    env = _isolated_uv_environment(tmp_path)
    clone = tmp_path / "clone"
    _run(["git", "clone", "-q", str(REPO_ROOT), str(clone)], tmp_path)
    if (clone / ".gitmodules").exists():
        _git(clone, "rm", "-q", "-f", ".ccpr")
        _git(clone, "commit", "-q", "-m", "drop the submodule")
    _git(clone, "tag", "-a", _TAG, "-m", _TAG)
    _git(clone, "commit", "-q", "--allow-empty", "-m", "work after the tag")
    venv = tmp_path / "venv"
    _run(["uv", "venv", "-q", str(venv)], tmp_path, env)
    _run(["uv", "pip", "install", "-q", "--python", str(venv / "bin" / "python"), "-e", str(clone)], tmp_path, env)
    code = "import importlib.metadata as m; print(m.version('ccpr'))"
    return _run([str(venv / "bin" / "python"), "-I", "-c", code], tmp_path)


def test_the_dev_version_after_a_tag_is_newer_than_that_tag(dev_version_after_tag):
    assert classify(dev_version_after_tag, _TAG.removeprefix("v")) == NEWER


def test_the_dev_version_after_a_tag_is_older_than_the_next_release(dev_version_after_tag):
    assert classify(dev_version_after_tag, "0.4.1") == OLDER

