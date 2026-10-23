"""Shared setup for the `build` tests that install ccpr with `uv` from a throwaway
clone of this repository (not imported by pytest itself, hence the underscore).

Everything uv writes (cache, tool environments, tool executables) goes below the
test's `tmp_path`, so an install never touches the user's home and never reuses a
cached wheel. These tests need `uv` and network access; deselect them offline with
`-m "not build"`.
"""

import os
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

TIMEOUT_SECONDS = 300
GIT_IDENTITY = ["-c", "user.name=ccpr-test", "-c", "user.email=ccpr-test@example.invalid"]
UV_PATH_VARIABLES = {
    "UV_CACHE_DIR": "uv-cache",
    "UV_TOOL_DIR": "uv-tools",
    "UV_TOOL_BIN_DIR": "uv-tool-bin",
}


def run_checked(command, cwd, env=None):
    result = subprocess.run(command, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
    assert result.returncode == 0, f"{command} failed:\n{result.stderr}"
    return result.stdout.strip()


def git_in(clone, *args):
    return run_checked(["git", *GIT_IDENTITY, *args], clone)


def isolated_uv_environment(tmp_path):
    """The current environment with every uv path variable pointing below `tmp_path`;
    asserts that none of them points below the real home.
    """
    env = {**os.environ}
    for name, directory in UV_PATH_VARIABLES.items():
        env[name] = str(tmp_path / directory)
    real_home = Path.home().resolve()
    for name in UV_PATH_VARIABLES:
        resolved = Path(env[name]).resolve()
        assert resolved.is_relative_to(tmp_path.resolve()), f"{name} points outside tmp_path"
        assert not resolved.is_relative_to(real_home), f"{name} points below the real home"
    return env


def tagged_clone(tmp_path, tag):
    """A throwaway clone of this repository under `tmp_path/clone`, annotated-tagged `tag` at
    its HEAD. The `.ccpr` submodule is dropped first, only if `.gitmodules` exists.
    The clone carries no tags of this repository (`--no-tags`), so `tag` cannot collide with a
    real release tag and the derived version depends only on `tag`.
    """
    clone = tmp_path / "clone"
    run_checked(["git", "clone", "-q", "--no-tags", str(REPO_ROOT), str(clone)], tmp_path)
    if (clone / ".gitmodules").exists():
        git_in(clone, "rm", "-q", "-f", ".ccpr")
        git_in(clone, "commit", "-q", "-m", "drop the submodule")
    git_in(clone, "tag", "-a", tag, "-m", tag)
    tags = git_in(clone, "tag", "-l").split()
    assert tags == [tag], f"the clone holds tags besides {tag}: {sorted(set(tags) - {tag})}"
    return clone
