"""Guard test: src/ and tests/ stay free of ruff findings.

The ruleset (pyflakes + syntax errors) lives in pyproject.toml. ruff is a
dev dependency, so a missing install must fail loudly instead of silently
skipping the check.
"""

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_ruff_reports_no_findings_in_scripts_and_tests():
    result = subprocess.run(
        [sys.executable, "-m", "ruff", "check", str(REPO_ROOT / "src"), str(REPO_ROOT / "tests")],
        capture_output=True,
        text=True,
    )

    assert "No module named ruff" not in result.stderr, (
        "ruff is not installed; run `.venv/bin/pip install ruff` (dev dependency)"
    )
    assert result.returncode == 0, result.stdout + result.stderr
