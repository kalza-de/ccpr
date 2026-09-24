"""Guard test: no internal-infrastructure paths leak into shipped code.

ccpr is installed as a submodule into a target project and must never
assume or write to the *installing user's* Claude configuration
directory, nor hardcode a ccpr-specific dotdir path. This scans every
git-tracked file under the directories that ship to consumers.
"""

import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

SCANNED_DIRS = ("bin", "lib", "hooks", "scripts")
EXCLUDED_PATH_PART = "_vendor"

FORBIDDEN_PATTERNS = (
    "~/.claude",
    "$HOME/.claude",
    'expanduser("~/.claude',
    "~/.ccpr",
)


def _tracked_files():
    result = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "ls-files", *SCANNED_DIRS],
        capture_output=True,
        text=True,
        check=True,
    )
    return [line for line in result.stdout.splitlines() if line.strip()]


def test_no_tracked_file_references_home_claude_or_ccpr_dotdir():
    offenders = []

    for relative_path in _tracked_files():
        if EXCLUDED_PATH_PART in Path(relative_path).parts:
            continue

        content = (REPO_ROOT / relative_path).read_text(encoding="utf-8")
        for pattern in FORBIDDEN_PATTERNS:
            if pattern in content:
                offenders.append(f"{relative_path}: contains {pattern!r}")

    assert not offenders, "Forbidden internal-path references found:\n" + "\n".join(offenders)
