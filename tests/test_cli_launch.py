"""How the subprocess tests launch ccpr: `python -m ccpr`, imported from the
copy of the project under test (`<tmp>/ccpr/src`, next to the project).
"""

import subprocess
import sys
from pathlib import Path

from _cli_engine_test_helpers import copy_src_root, launch_kwargs, make_project, run_ccpr


def test_the_launched_ccpr_is_imported_from_the_project_copy_not_from_an_installed_ccpr(tmp_path):
    project_root = make_project(tmp_path)

    # `-c` puts "" (the cwd) first on sys.path, `-m` puts the cwd there too; both
    # leave PYTHONPATH next, so `-c` resolves `ccpr` exactly as `-m ccpr` does.
    imported = subprocess.run(
        [sys.executable, "-c", "import ccpr; print(ccpr.__file__)"],
        capture_output=True,
        text=True,
        **launch_kwargs(project_root),
    )

    assert imported.returncode == 0, imported.stderr
    assert Path(imported.stdout.strip()).resolve().is_relative_to(copy_src_root(project_root).resolve())


def test_python_dash_m_ccpr_runs_the_cli(tmp_path):
    result = run_ccpr(make_project(tmp_path), "--version")

    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("ccpr ")
