"""Helpers to execute a generated hook command string in a real shell.

The command is run under `dash -c` and `bash -c` (Claude Code may use either
for a hook), with a `PATH` built from scratch: only the temporary directory a
test puts its `ccpr` shim in. The inherited `PATH` is never used or filtered,
it may hold a real ccpr. The commands use shell builtins only.

The environment is built from scratch too, with one forwarded variable:
`CCPR_CONFIG_DIR`, which the autouse fixture in `conftest.py` points at a
temporary directory, so a real ccpr started from a shim never reads or writes
the user's `~/.config/ccpr`. `CCPR_SESSION_ID` is not forwarded.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SRC_ROOT = Path(__file__).resolve().parent.parent / "src"

SHELLS = ["dash", "bash"]


def shell_path(name):
    path = shutil.which(name)
    if path is None:
        pytest.skip(f"{name} is not installed; the hook command tests run under dash and bash")
    return path


def write_shim(bin_dir, body):
    """A `ccpr` executable in `bin_dir` with the given `/bin/sh` body."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    shim = bin_dir / "ccpr"
    shim.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    shim.chmod(0o755)
    return bin_dir


def real_ccpr_shim(bin_dir):
    """A `ccpr` that runs the source under test (`python -m ccpr`), plus a link to
    `git`, which the hooks run; nothing else is on the `PATH`.
    """
    write_shim(bin_dir, f'PYTHONPATH="{SRC_ROOT}" exec "{sys.executable}" -m ccpr "$@"\n')
    (bin_dir / "git").symlink_to(shutil.which("git"))
    return bin_dir


def shadowed_ccpr_shim(bin_dir, shadow_dir):
    """A `ccpr` like `real_ccpr_shim`, but `shadow_dir` comes first on
    `PYTHONPATH` and holds a `ccpr` package whose import raises, so every run
    fails with an ImportError even if a ccpr is installed.
    """
    package = shadow_dir / "ccpr"
    package.mkdir(parents=True, exist_ok=True)
    (package / "__init__.py").write_text('raise ImportError("simulated")\n', encoding="utf-8")
    write_shim(bin_dir, f'PYTHONPATH="{shadow_dir}:{SRC_ROOT}" exec "{sys.executable}" -m ccpr "$@"\n')
    (bin_dir / "git").symlink_to(shutil.which("git"))
    return bin_dir


def fake_ccpr_shim(bin_dir, exit_code, marker="fake-ccpr-marker"):
    """A `ccpr` that prints `marker` to stderr and exits with `exit_code`."""
    return write_shim(bin_dir, f"echo '{marker}' >&2\nexit {exit_code}\n")


def run_in_shell(shell, command, path_dir, *, stdin="", env=None):
    """Run `command` with `<shell> -c`; `PATH` is exactly `path_dir` (any
    directory, also one without a `ccpr`). The environment is `PATH`, the test's
    `CCPR_CONFIG_DIR` (a `KeyError` if the autouse fixture did not set it) and
    whatever `env` adds.
    """
    full_env = {
        "PATH": str(path_dir),
        "CCPR_CONFIG_DIR": os.environ["CCPR_CONFIG_DIR"],
        **(env or {}),
    }
    return subprocess.run(
        [shell_path(shell), "-c", command],
        env=full_env,
        input=stdin,
        capture_output=True,
        text=True,
        timeout=60,
    )
