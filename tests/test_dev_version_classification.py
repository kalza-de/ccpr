"""The version string an editable dev checkout reports after a tag sorts after that tag.

Measured in a throwaway clone with a fresh tag and a throwaway venv, both under
`tmp_path`; nothing is installed into the project's `.venv`. Needs `uv` and
network access (build backend, PyYAML, packaging); deselect offline with
`-m "not build"`.
"""

import pytest

from _uv_isolation import git_in, isolated_uv_environment, run_checked, tagged_clone
from ccpr.versioning import NEWER, OLDER, classify

pytestmark = pytest.mark.build

_TAG = "v9.9.9"


@pytest.fixture
def dev_version_after_tag(tmp_path):
    env = isolated_uv_environment(tmp_path)
    clone = tagged_clone(tmp_path, _TAG)
    git_in(clone, "commit", "-q", "--allow-empty", "-m", "work after the tag")
    venv = tmp_path / "venv"
    run_checked(["uv", "venv", "-q", str(venv)], tmp_path, env)
    run_checked(
        ["uv", "pip", "install", "-q", "--python", str(venv / "bin" / "python"), "-e", str(clone)], tmp_path, env
    )
    code = "import importlib.metadata as m; print(m.version('ccpr'))"
    return run_checked([str(venv / "bin" / "python"), "-I", "-c", code], tmp_path)


def test_the_dev_version_after_a_tag_is_newer_than_that_tag(dev_version_after_tag):
    assert classify(dev_version_after_tag, _TAG.removeprefix("v")) == NEWER


def test_the_dev_version_after_a_tag_is_older_than_the_next_release(dev_version_after_tag):
    assert classify(dev_version_after_tag, "9.9.10") == OLDER
