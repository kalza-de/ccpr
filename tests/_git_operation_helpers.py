"""Shared test helper (not collected by pytest itself): put a real git repo in
the middle of a merge, rebase, cherry-pick, revert or am, the states in which
the engine must not write (IC-122); and read git's own reason for refusing a
directory, for the git failure tests.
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


def _what_git_says(directory):
    """The first non-empty stderr line of git's own refusal for `directory`, untranslated;
    its wording differs between git versions (2.55: "not a git repository: (null)").
    """
    result = subprocess.run(
        ["git", "-C", str(directory), "rev-parse", "--git-common-dir"],
        capture_output=True,
        text=True,
        env={**os.environ, "LC_ALL": "C", "LANGUAGE": "C"},
    )
    assert result.returncode != 0, result.stdout
    return next(line.strip() for line in result.stderr.splitlines() if line.strip())
