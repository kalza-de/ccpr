"""Guard tests: the whole repository stays free of ruff findings and ruff
format changes, as the gate's `commands.lint` (`ruff check .` and
`ruff format --check .`) sees it. It runs from a throwaway working
directory (tests never use the repository root as one); ruff finds the
configuration from the checked path.

The ruleset (pyflakes + syntax errors) lives in pyproject.toml; formatting
uses ruff's style with line length 120. ruff is a dev dependency, so a
missing install must fail loudly instead of silently skipping the check.
"""

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_ruff_reports_no_findings_in_the_whole_repo(tmp_path):
    result = subprocess.run(
        [sys.executable, "-m", "ruff", "check", str(REPO_ROOT)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )

    assert "No module named ruff" not in result.stderr, (
        "ruff is not installed; run `.venv/bin/pip install ruff` (dev dependency)"
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_ruff_format_reports_no_changes_in_the_whole_repo(tmp_path):
    result = subprocess.run(
        [sys.executable, "-m", "ruff", "format", "--check", str(REPO_ROOT)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )

    assert "No module named ruff" not in result.stderr, (
        "ruff is not installed; run `.venv/bin/pip install ruff` (dev dependency)"
    )
    assert result.returncode == 0, result.stdout + result.stderr
