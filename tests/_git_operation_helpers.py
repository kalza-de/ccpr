"""Shared test helper (not collected by pytest itself): put a real git repo in
the middle of a merge, rebase, cherry-pick, revert or am, the states in which
the engine must not write (IC-122).
"""

import os
import subprocess

# operation -> how the refusal names it
OPERATION_NAMES = {
    "merge": "merge",
    "rebase": "rebase",
    "cherry-pick": "cherry-pick",
    "revert": "revert",
    "am": "rebase or am",
}


def _git(repo, *args, check=True):
    result = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, env={**os.environ, "GIT_EDITOR": "true"}
    )
    if check:
        assert result.returncode == 0, result.stderr
    return result


def add_conflicting_branches(repo):
    """On an existing repo: `main` and `other` both changed `c.txt` after a common
    base commit. Ends on `main`.
    """
    (repo / "c.txt").write_text("base\n")
    _git(repo, "add", "c.txt")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "checkout", "-q", "-b", "other")
    (repo / "c.txt").write_text("other\n")
    _git(repo, "commit", "-q", "-am", "other")
    _git(repo, "checkout", "-q", "-")
    (repo / "c.txt").write_text("main\n")
    _git(repo, "commit", "-q", "-am", "main")


def start_stopped_operation(repo, operation):
    """Leave `repo` (see `add_conflicting_branches`) stopped in the middle of
    `operation`: a conflict, or a patch that does not apply.
    """

    def attempt(*args):
        assert _git(repo, *args, check=False).returncode != 0, f"git {' '.join(args)} was expected to stop"

    if operation == "merge":
        attempt("merge", "other")
    elif operation == "rebase":
        _git(repo, "checkout", "-q", "other")
        attempt("rebase", "main")
    elif operation == "cherry-pick":
        attempt("cherry-pick", "other")
    elif operation == "revert":
        attempt("revert", "HEAD~1")
    elif operation == "am":
        patch = _git(repo, "format-patch", "--stdout", "-1", "other").stdout
        (repo / "other.mbox").write_text(patch)
        attempt("am", "other.mbox")
    else:
        raise ValueError(operation)
