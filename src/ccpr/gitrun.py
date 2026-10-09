"""The one place the engine spawns git.

`GIT_NO_REPLACE_OBJECTS=1` makes git ignore `refs/replace/*`; without it a
planted replace ref silently swaps objects, so ancestry, diff and hash checks
answer for the wrong commit. Every git subprocess goes through `run_git`.
Not covered: `.git/info/grafts`, `.git/shallow`, alternates.
"""

import os
import subprocess


def git_env(extra=None):
    """The current environment plus `extra` variables, with replace refs disabled."""
    return {**os.environ, **(extra or {}), "GIT_NO_REPLACE_OBJECTS": "1"}


def run_git(argv, *, env=None, **kwargs):
    """`subprocess.run(argv, ...)` for a git command, replace refs disabled."""
    return subprocess.run(argv, env=git_env(env), **kwargs)
