"""Git setup for `ccpr init` (repo detection is `ccpr.engine.gitops.is_git_repo`).

Every call shells out to `git` via an explicit argument list (never
`shell=True`) and never raises on a non-zero exit -- callers inspect
`returncode`/`stderr` on the returned `CompletedProcess` and decide
what a failure means for `ccpr init`'s own exit code.
"""

from ccpr.gitrun import run_git
from ccpr.paths import DOT_CCPR_DIR_NAME


def git_init(path):
    """Run `git init` in `path`. Returns the `CompletedProcess`."""
    return run_git(
        ["git", "init", str(path)],
        capture_output=True,
        text=True,
    )


def is_empty_directory(path):
    """True if `path` exists, is a directory, and has no entries.

    Used to recognise an unpopulated git submodule checkout (a plain
    `git clone` of the *outer* project leaves a registered submodule
    path present but empty until `git submodule update --init` runs).
    """
    return path.is_dir() and not any(path.iterdir())


def submodule_update_init(project_root, submodule_path=DOT_CCPR_DIR_NAME):
    """Run `git submodule update --init -- <submodule_path>` in `project_root`."""
    return run_git(
        ["git", "submodule", "update", "--init", "--", submodule_path],
        cwd=str(project_root),
        capture_output=True,
        text=True,
    )
