"""Minimal git plumbing shared by the engine, and the one place ccpr spawns git.

Reading `HEAD`, finding the git common dir, and committing exactly one path
while leaving everything else the user has staged or modified untouched.
Independent of the run-file schema. Also the git setup steps of `ccpr init`
(`git_init`).

All git invocations use an explicit argument list, never `shell=True`, and
surface `stderr` in the raised `GitError`; the `ccpr init` helpers never raise
on a non-zero exit and leave the `CompletedProcess` to the caller.

`GIT_NO_REPLACE_OBJECTS=1` makes git ignore `refs/replace/*`; without it a
planted replace ref silently swaps objects, so ancestry, diff and hash checks
answer for the wrong commit. Every git subprocess goes through `run_git`.
Not covered: `.git/info/grafts`, `.git/shallow`, alternates.
"""

import contextlib
import fnmatch
import os
import posixpath
import shlex
import subprocess
import sys
from pathlib import Path

from ..errors import EngineError
from ..install import layout
from ..text_safety import sanitize_for_terminal


# Variables that make git act on another repository than the directory it is
# given (`-C` and discovery lose to them), and with it the project-root lookup.
_REDIRECTING_VARIABLES = ("GIT_DIR", "GIT_WORK_TREE")


def git_env(extra=None):
    """The current environment without `GIT_DIR` and `GIT_WORK_TREE`, plus `extra`
    variables, with replace refs disabled.
    """
    inherited = {k: v for k, v in os.environ.items() if k not in _REDIRECTING_VARIABLES}
    return {**inherited, **(extra or {}), "GIT_NO_REPLACE_OBJECTS": "1"}


def run_git(argv, *, env=None, **kwargs):
    """`subprocess.run(argv, ...)` for a git command, replace refs disabled."""
    return subprocess.run(argv, env=git_env(env), **kwargs)


class GitError(EngineError):
    """Raised when a git invocation fails (not a repo, bad pathspec, ...).

    `stderr` is git's own stripped error output, or `None` when the error did not come from a git process.
    """

    def __init__(self, message, stderr=None):
        super().__init__(message)
        self.stderr = stderr


class ProjectRootError(EngineError):
    """The project root cannot be determined from the start directory."""


class NotAGitRepositoryError(ProjectRootError):
    """The start directory exists but is not inside any git repository."""


class GitOperationInProgressError(GitError):
    """Git is stopped in the middle of a merge, rebase, cherry-pick, revert or am."""


class ItemBranchCheckedOutError(GitError):
    """The checked-out branch is an item's branch (`item/<id>`): the engine would commit its state on it."""


class RunBranchCheckedOutError(GitError):
    """The checked-out branch is a run's branch (`run/<run-id>`): the engine would commit its state on it."""


class SprintBranchCheckedOutError(GitError):
    """The checked-out branch is a sprint's branch (`sprint/<name>`): a sprint builds in its own worktree."""


# The branch a run in a worktree is built on (`ccpr.engine.worktrees`).
RUN_BRANCH_PREFIX = "run/"

# The branch an item is built on; see `src/ccpr/data/phases/p5-sprint/build.md`.
ITEM_BRANCH_PREFIX = "item/"


SPRINT_BRANCH_PREFIX = "sprint/"


def sprint_branch(sprint_name):
    """The branch a sprint is built on: `sprint/` and the sprint's name with
    every run of whitespace turned into `-` (`APP Sprint 2` -> `sprint/APP-Sprint-2`).
    """
    return SPRINT_BRANCH_PREFIX + "-".join(sprint_name.split())


class StateIgnoredError(GitError):
    """A path under `.ccpr-state/` that ccpr is about to commit is ignored by git."""


class GitIndexLockedError(GitError):
    """`index.lock` exists: a git process is running, or one was killed and left it."""


class GitConflictsUnresolvedError(GitError):
    """Paths are still unmerged in the index, with no operation marker to say why (e.g. `git stash pop`)."""


class GitCleanupError(GitError):
    """A failed commit could not be undone in the index: the paths stay staged.

    `stderr` is the stderr of the failed reset. The failed commit's own stderr is
    on `__cause__`.
    """


class CommitFailedError(GitError):
    """`commit_changes()` found `paths` to commit and the commit failed.

    `stderr` is that of the error it wraps. When that is a `GitCleanupError`, it is
    the reset's stderr, and the commit's own stderr is on `__cause__.__cause__`.
    """

    def __init__(self, message, paths, stderr=None):
        super().__init__(message, stderr=stderr)
        self.paths = paths


# Git's advice never goes into a message, so a commit failure says how to read the rest.
_SEE_FULL_COMMIT_OUTPUT = "to see git's full output, repeat the commit in a terminal"


# (what git leaves in its git dir, what the operation is called, how to finish and abort it)
_OPERATIONS = (
    ("MERGE_HEAD", "merge", "git merge --continue", "git merge --abort"),
    ("CHERRY_PICK_HEAD", "cherry-pick", "git cherry-pick --continue", "git cherry-pick --abort"),
    ("REVERT_HEAD", "revert", "git revert --continue", "git revert --abort"),
    ("rebase-merge", "rebase", "git rebase --continue", "git rebase --abort"),
    (
        "rebase-apply",
        "rebase or am",
        "git rebase --continue or git am --continue",
        "git rebase --abort or git am --abort",
    ),
)


def run(repo_root, args, *, literal=False, env=None, input=None):
    """Run `git <args>` in `repo_root` and return its stripped stdout; `GitError`
    (carrying stderr) on a non-zero exit. `env` adds variables to the environment;
    `input` is written to git's stdin.
    """
    result = run_git(
        ["git", *(["--literal-pathspecs"] if literal else []), "-C", str(repo_root), *args],
        capture_output=True,
        text=True,
        env=env,
        input=input,
    )
    if result.returncode != 0:
        stderr = result.stderr.strip()
        raise GitError(f"git {' '.join(args)} failed in {repo_root}: {first_stderr_line(stderr)}", stderr=stderr)
    return result.stdout.strip()


def run_nul(repo_root, args, *, names=None, literal=False, env=None, timeout=None):
    """Run `git <args>` in `repo_root` for a NUL-separated listing and return its
    names. In bytes, so nothing is translated (a `\\r` in a name stays); a name is
    decoded as UTF-8 with `surrogateescape`, so one that is not UTF-8 does not
    raise, and an empty field is dropped. `names` are written to git's stdin,
    each followed by a NUL (for `--pathspec-from-file=- --pathspec-file-nul`).
    `GitError` (carrying stderr) on a non-zero exit; `timeout` is passed to the
    process (`subprocess.TimeoutExpired`).
    """
    stdin = (
        b"".join(name.encode("utf-8", errors="surrogateescape") + b"\0" for name in names)
        if names is not None
        else None
    )
    result = run_git(
        ["git", *(["--literal-pathspecs"] if literal else []), "-C", str(repo_root), *args],
        capture_output=True,
        env=env,
        input=stdin,
        timeout=timeout,
    )
    if result.returncode != 0:
        stderr = result.stderr.decode("utf-8", errors="replace").strip()
        raise GitError(f"git {' '.join(args)} failed in {repo_root}: {first_stderr_line(stderr)}", stderr=stderr)
    return [field.decode("utf-8", errors="surrogateescape") for field in result.stdout.split(b"\0") if field]


def run_literal(repo_root, args):
    """`run()` with pathspecs taken literally (`[`, `*` in a file name)."""
    return run(repo_root, args, literal=True)


def is_ignored(repo_root, path):
    """Whether `.gitignore` rules ignore `path` (relative to `repo_root`)."""
    result = run_git(
        ["git", "-C", str(repo_root), "check-ignore", "-q", "--", path],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def is_tracked(repo_root, path):
    """Whether git tracks `path` (relative to `repo_root`), i.e. it is in the index."""
    result = run_git(
        ["git", "-C", str(repo_root), "ls-files", "--error-unmatch", "--", path],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def is_git_repo(path):
    """Whether `path` is inside a git working tree (or is one itself). A bare
    repository, or the inside of a `.git` directory, is not.
    """
    result = run_git(
        ["git", "-C", str(path), "rev-parse", "--is-inside-work-tree"],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0 and result.stdout.strip() == "true"


def rev_parse_head(repo_root):
    """The current `HEAD` commit SHA of the repo at `repo_root`.

    Raises `GitError` if `repo_root` is not (inside) a git working tree.
    """
    return run(repo_root, ["rev-parse", "HEAD"])


def is_ancestor(repo_root, ancestor, descendant):
    """Whether commit `ancestor` is reachable from (or equal to) `descendant`.

    An unknown commit is "not an ancestor", not an error.
    """
    result = run_git(
        ["git", "-C", str(repo_root), "merge-base", "--is-ancestor", ancestor, descendant],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def branch_exists(repo_root, branch):
    """Whether the local branch `branch` exists."""
    result = run_git(
        ["git", "-C", str(repo_root), "rev-parse", "--verify", "-q", f"refs/heads/{branch}"],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def remote_tracking_refs(repo_root, branch):
    """The names of the remotes that have a remote-tracking branch `branch` (`refs/remotes/<remote>/<branch>`),
    in the order `git remote` lists them. Looks only at refs already fetched; nothing is contacted.
    """
    remotes = run(repo_root, ["remote"]).splitlines()
    return [remote for remote in remotes if _ref_exists(repo_root, f"refs/remotes/{remote}/{branch}")]


def upstream_of(repo_root, branch):
    """`(remote, branch name on that remote)` that the local `branch` follows, from `branch.<branch>.remote` and
    `branch.<branch>.merge`, when its remote-tracking branch exists; else `None`: no upstream, a local one (remote
    `.`), or a remote-tracking branch that is gone. Looks only at what is configured and fetched.
    """
    remote = _config_value(repo_root, f"branch.{branch}.remote")
    merge = _config_value(repo_root, f"branch.{branch}.merge")
    if remote is None or merge is None or remote == "." or not merge.startswith("refs/heads/"):
        return None
    upstream_branch = merge.removeprefix("refs/heads/")
    if not _ref_exists(repo_root, f"refs/remotes/{remote}/{upstream_branch}"):
        return None
    return remote, upstream_branch


def _config_value(repo_root, key):
    result = run_git(["git", "-C", str(repo_root), "config", "--get", key], capture_output=True, text=True)
    return result.stdout.strip() or None if result.returncode == 0 else None


def _ref_exists(repo_root, ref):
    result = run_git(["git", "-C", str(repo_root), "rev-parse", "--verify", "-q", ref], capture_output=True, text=True)
    return result.returncode == 0


def ensure_valid_branch_name(repo_root, branch):
    """Refuse a name `git check-ref-format --branch` rejects. Raises `GitError`."""
    valid = run_git(
        ["git", "-C", str(repo_root), "check-ref-format", "--branch", branch], capture_output=True, text=True
    )
    if valid.returncode != 0:
        raise GitError(f"{branch!r} is not a valid branch name")


def check_out(repo_root, branch):
    """Check out the existing local branch `branch`. Raises `GitError`."""
    run(repo_root, ["checkout", "-q", branch])


def merge_no_ff(repo_root, branch, message):
    """Merge `branch` into the checked-out branch with a merge commit (`--no-ff`)
    carrying `message`. Raises `GitError`; a conflict leaves the merge in progress.
    The branch goes to git by its full ref name, so a same-named tag is not merged instead.
    """
    run(repo_root, ["merge", "-q", "--no-ff", "-m", message, f"refs/heads/{branch}"])


def merge_subjects(repo_root, base, head):
    """The subject lines of the merge commits in `base..head`; with `base=None`,
    of every merge commit reachable from `head`.
    """
    revision = f"{base}..{head}" if base is not None else head
    return run(repo_root, ["log", "--merges", "--format=%s", revision]).splitlines()


def commit_paths_in_range(repo_root, base, head):
    """`[(sha, subject, [paths])]` for every non-merge commit in `base..head`
    (the commits a merge brought in included), paths as git reports them. Rename detection is off, so
    a rename lists both its old and its new path.
    """
    out = run(
        repo_root,
        [
            "-c",
            "core.quotepath=off",
            "log",
            "--no-merges",
            "--no-renames",
            "--format=%x00%H%x1f%s",
            "--name-only",
            f"{base}..{head}",
        ],
    )
    commits = []
    for chunk in out.split("\x00"):
        if not chunk.strip():
            continue
        header, _, rest = chunk.partition("\n")
        sha, _, subject = header.partition("\x1f")
        commits.append((sha, subject, [line for line in rest.splitlines() if line]))
    return commits


def changed_paths(repo_root, old, new):
    """Every repo-relative path that differs between commits `old` and `new`.

    NUL-separated raw output (no quoting, no pathspec parsing) with rename
    detection off, so a rename counts as a deletion plus an addition and both
    paths are listed.
    """
    out = run_git(
        [
            "git",
            "-C",
            str(repo_root),
            "diff",
            "--name-only",
            "-z",
            "--no-renames",
            "--ignore-submodules=none",
            old,
            new,
            "--",
        ],
        capture_output=True,
    )
    if out.returncode != 0:
        stderr = out.stderr.decode(errors="replace").strip()
        raise GitError(f"git diff {old}..{new} failed in {repo_root}: {first_stderr_line(stderr)}", stderr=stderr)
    return [p.decode("utf-8", errors="surrogateescape") for p in out.stdout.split(b"\0") if p]


def common_dir(repo_root, *, env=None):
    """The absolute path to the repo's git common dir.

    This is the main checkout's `.git` even from a linked worktree, so
    per-repo local state (session bindings) is shared by every worktree.
    `env` adds variables to git's environment.
    """
    relative = run(repo_root, ["rev-parse", "--git-common-dir"], env=env)
    return (Path(repo_root) / relative).resolve()


def start_directory(project=None, *, env=None, cwd=None):
    """Where the project root is looked for: `project`, else
    `env["CLAUDE_PROJECT_DIR"]` when set and non-empty, else `cwd` (default: the
    process working directory). `env` defaults to `os.environ`.
    """
    env = os.environ if env is None else env
    return Path(project or env.get("CLAUDE_PROJECT_DIR") or cwd or os.getcwd())


# Git's translated messages differ per language, so the one question "was this
# a directory outside every repository?" is asked of the untranslated text.
# The prefix is the discovery failure only: a broken `.git` file says
# "not a git repository: <path>" and is a different problem.
_UNTRANSLATED_GIT = {"LC_ALL": "C", "LANGUAGE": "C"}
_NOT_IN_A_REPOSITORY = "not a git repository (or any"


def first_stderr_line(text):
    """The first non-blank line of git's stderr: its reason. The lines after it
    are advice, which never goes into a message."""
    return next((line.strip() for line in (text or "").splitlines() if line.strip()), "")


def project_root(project=None, *, env=None, cwd=None):
    """The main checkout of the project, as a resolved real path.

    The start directory is `start_directory(...)`. The root is the parent of the
    git common dir, so it is the main checkout even from a linked worktree.

    Raises `ProjectRootError`, naming the start directory, when it is not a
    directory, is not inside a git repository (`NotAGitRepositoryError`), or its
    common dir is not named `.git` (the project is a submodule or uses a
    separate git dir).
    """
    start = start_directory(project, env=env, cwd=cwd)
    if not start.exists():
        raise ProjectRootError(f"project directory does not exist: {start}")
    if not start.is_dir():
        raise ProjectRootError(f"project directory is not a directory: {start}")
    try:
        git_dir = common_dir(start, env=_UNTRANSLATED_GIT)
    except GitError as exc:
        if _NOT_IN_A_REPOSITORY in (exc.stderr or ""):
            raise NotAGitRepositoryError(f"{start} is not inside a git repository") from exc
        reason = first_stderr_line(exc.stderr or str(exc))
        raise ProjectRootError(f"cannot determine the project root of {start}: git says: {reason}") from exc
    if git_dir.name != ".git":
        raise ProjectRootError(
            f"the git directory of {start} is {git_dir}, not named .git: "
            "a submodule, a --separate-git-dir checkout or a .git symlink to a differently named directory "
            "is not supported as a project"
        )
    return git_dir.parent


def ensure_git_idle(repo_root):
    """Refuse to write while git is stopped in the middle of an operation or its
    index is locked: a commit would land inside a rebase, or fail after the
    files were already changed and staged. Asks git where its state files live
    (`rev-parse --git-path`, right in a linked worktree too), never parses its
    messages. Outside a git repository there is nothing to refuse.

    Raises `GitOperationInProgressError` or `GitIndexLockedError`, each naming
    the way out. Never removes a lock.
    """
    names = [name for name, *_ in _OPERATIONS] + ["index.lock"]
    result = run_git(
        ["git", "-C", str(repo_root), "rev-parse", *(arg for name in names for arg in ("--git-path", name))],
        capture_output=True,
        text=True,
    )
    lines = result.stdout.splitlines()
    if result.returncode != 0 or len(lines) != len(names):
        return
    paths = [Path(repo_root) / line for line in lines]
    for (_name, operation, finish, abort), path in zip(_OPERATIONS, paths):
        if path.exists():
            raise GitOperationInProgressError(
                f"a {operation} is in progress in {repo_root} -- finish it ({finish}) or abort it ({abort}) first; "
                "ccpr writes nothing until then"
            )
    if paths[-1].exists():
        raise _index_locked(paths[-1])
    unmerged = run_git(["git", "-C", str(repo_root), "ls-files", "-u", "-z"], capture_output=True)
    if unmerged.returncode == 0 and unmerged.stdout:
        names = sorted(
            {
                entry.split(b"\t", 1)[1].decode("utf-8", errors="surrogateescape")
                for entry in unmerged.stdout.split(b"\0")
                if b"\t" in entry
            }
        )
        raise GitConflictsUnresolvedError(
            f"unresolved conflicts in {', '.join(names)} -- resolve them (and `git add` the files) first; "
            "ccpr writes nothing until then"
        )


def current_branch(repo_root):
    """The checked-out branch of `repo_root`, or `None` on a detached HEAD."""
    result = run_git(["git", "-C", str(repo_root), "symbolic-ref", "-q", "HEAD"], capture_output=True, text=True)
    ref = result.stdout.strip() if result.returncode == 0 else ""
    return ref.removeprefix("refs/heads/") or None


# The agents' own memory: an agent writes it during any session, so it never makes a checkout "dirty".
AGENT_MEMORY_DIR = ".claude/agent-memory"


def has_uncommitted_changes(repo_root):
    """Whether `git status` shows any change, staged, unstaged or untracked,
    leaving out the agents' memory (`.claude/agent-memory/`).
    """
    return bool(run(repo_root, ["status", "--porcelain", "--", ".", f":(exclude){AGENT_MEMORY_DIR}"]))


def agent_memory_changes(repo_root):
    """The paths under `.claude/agent-memory/` with a staged, unstaged or
    untracked change, sorted. Unlike `has_uncommitted_changes` this does not
    leave the memory out: a checkout of another branch refuses over it.
    """
    listing = run_nul(repo_root, ["status", "--porcelain", "-z", "--untracked-files=all", "--", AGENT_MEMORY_DIR])
    paths = []
    entries = iter(listing)
    for entry in entries:
        if len(entry) < 4:
            continue
        paths.append(entry[3:])
        if entry[0] in "RC":
            next(entries, None)  # the origin path of a rename or copy
    return sorted(paths)


def ensure_not_on_item_branch(repo_root):
    """Refuse to write while `repo_root`, the main checkout, has an item branch
    (`item/*`) checked out. The engine commits its state on whatever branch is
    checked out, so that state would land on the item branch. A command run
    inside an item's worktree acts on the main checkout, so this guards the
    main checkout's own branch. Only that branch pattern: an ordinary branch
    stays supported. A detached HEAD or a non-repository is left alone.

    Raises `ItemBranchCheckedOutError`.
    """
    branch = current_branch(repo_root) or ""
    if branch.startswith(ITEM_BRANCH_PREFIX):
        raise ItemBranchCheckedOutError(
            f"the main checkout {repo_root} has branch {branch} checked out -- ccpr commits its state on the "
            "checked-out branch; switch it back to the integration branch first"
        )


def ensure_not_on_run_branch(repo_root):
    """Refuse to write while `repo_root`, the main checkout, has a run branch
    (`run/*`) checked out: a run in a worktree builds there, and the engine commits
    its state on whatever branch the main checkout has. Only that branch pattern;
    a detached HEAD or a non-repository is left alone.

    Raises `RunBranchCheckedOutError`.
    """
    branch = current_branch(repo_root) or ""
    if branch.startswith(RUN_BRANCH_PREFIX):
        raise RunBranchCheckedOutError(
            f"the main checkout {repo_root} has branch {branch} checked out -- a run builds in its own "
            "worktree, and ccpr commits its state on the checked-out branch; "
            "switch it back to the integration branch first"
        )


def ensure_not_on_sprint_branch(repo_root):
    """Refuse to write while `repo_root`, the main checkout, has a sprint branch
    (`sprint/*`) checked out: a sprint builds in its own worktree, and the engine commits
    its state on whatever branch the main checkout has. Only that branch pattern; a detached
    HEAD or a non-repository is left alone.

    Raises `SprintBranchCheckedOutError`.
    """
    branch = current_branch(repo_root) or ""
    if branch.startswith(SPRINT_BRANCH_PREFIX):
        raise SprintBranchCheckedOutError(
            f"the main checkout {repo_root} has branch {branch} checked out -- a sprint builds in its own "
            "worktree, and ccpr commits its state on the checked-out branch; "
            "switch it back to the integration branch first"
        )


def _index_locked(lock_path):
    return GitIndexLockedError(
        f"git index is locked: {lock_path}. If no git process is running, the human deletes it "
        f"(in Claude Code: `! rm {lock_path}`; the guard keeps agents away from .git)."
    )


@contextlib.contextmanager
def _named_index_lock_failure(repo_root):
    """Turn a git failure caused by a leftover `index.lock` into its named message."""
    try:
        yield
    except GitError as exc:
        lock = run_git(
            ["git", "-C", str(repo_root), "rev-parse", "--git-path", "index.lock"], capture_output=True, text=True
        ).stdout.strip()
        if lock and (Path(repo_root) / lock).exists():
            raise _index_locked(Path(repo_root) / lock) from exc
        raise


def commit_only(repo_root, path, message):
    """`commit_paths()` for one path."""
    commit_paths(repo_root, [path], message)


def commit_paths(repo_root, paths, message):
    """Commit exactly the working-tree state of `paths` and nothing else.

    Every path (new, modified or deleted on disk) must be relative to
    `repo_root`. `git add` stages them, then `git commit --only` restricts the
    commit to them, so anything else the caller has staged or modified is never
    swept in. The paths are taken literally, never as patterns.

    If the commit fails, the paths are unstaged again: the files on disk keep
    their state, the index goes back to `HEAD`.
    """
    ensure_git_idle(repo_root)
    rels = [str(p).replace("\\", "/") for p in paths]
    refuse_ignored_state(repo_root, rels)
    _stage_existing(repo_root, rels)
    _commit_only_paths(repo_root, message, rels)


def uncommitted_paths(repo_root, paths):
    """Every file under `paths` (relative to `repo_root`; directories allowed)
    that differs from `HEAD`: modified, staged, deleted or untracked
    (`.gitignore`d files excluded), listed file by file, renames as a deletion
    plus an addition, relative to `repo_root` too. Nested git repositories are
    never listed (adding one would stage a gitlink); unmerged (conflicted) paths
    are left out too (staging one would resolve the conflict). `[]` for no paths or outside a git repository.
    """
    rels = [str(p).replace("\\", "/") for p in paths]
    if not rels or not is_git_repo(repo_root):
        return []  # no paths must not mean "the whole repository": git status lists everything without a pathspec
    prefix = run(repo_root, ["rev-parse", "--show-prefix"])
    result = run_git(
        [
            "git",
            "--literal-pathspecs",
            "-C",
            str(repo_root),
            "status",
            "--porcelain=v1",
            "-z",
            "--no-renames",
            "--untracked-files=all",
            "--",
            *rels,
        ],
        capture_output=True,
    )
    if result.returncode != 0:
        stderr = result.stderr.decode(errors="replace").strip()
        raise GitError(f"git status failed in {repo_root}: {first_stderr_line(stderr)}", stderr=stderr)
    entries = [e.decode("utf-8", errors="surrogateescape") for e in result.stdout.split(b"\0") if e]
    unmerged = lambda code: "U" in code or code in ("AA", "DD")  # noqa: E731
    listed = [e[3:] for e in entries if not unmerged(e[:2]) and not e.endswith("/")]
    return [path[len(prefix) :] for path in listed if path.startswith(prefix)]


def commit_changes(repo_root, paths, message):
    """`commit_paths()` for the files under `paths` that differ from `HEAD` (see
    `uncommitted_paths()`); nothing to commit, or no git repository, is not an
    error. Returns the committed paths; a failing commit raises `CommitFailedError`
    carrying them.
    """
    if is_git_repo(repo_root):
        refuse_ignored_state(repo_root, [str(p).replace("\\", "/") for p in paths], list_ignored_files=True)
    changed = uncommitted_paths(repo_root, paths)
    if changed:
        try:
            commit_paths(repo_root, changed, message)
        except GitError as exc:
            raise CommitFailedError(str(exc), changed, stderr=exc.stderr) from exc
    return changed


STATE_DIRECTORY = ".ccpr-state"
_INCOMING_DIRECTORY = f"{STATE_DIRECTORY}/inbox/incoming/"
_INCOMING_KEPT = tuple(line[1:] for line in layout.INCOMING_GITIGNORE.splitlines() if line.startswith("!"))
_STATE_IGNORED_PATTERNS = layout.STATE_GITIGNORE.split()


def _is_under_state(rel):
    return rel == STATE_DIRECTORY or rel.startswith(f"{STATE_DIRECTORY}/")


def _ccpr_keeps_ignored(rel):
    """Whether `rel` is a file ccpr's own `.gitignore` rules under `.ccpr-state/` keep out of git."""
    if rel.startswith(_INCOMING_DIRECTORY):
        return rel[len(_INCOMING_DIRECTORY) :] not in _INCOMING_KEPT
    return any(fnmatch.fnmatchcase(posixpath.basename(rel), pattern) for pattern in _STATE_IGNORED_PATTERNS)


# What ccpr writes into the directories handed to `commit_changes`: inbox entries
# and rejected files (`.md`) and the reject reason file beside them (`.md.reason`,
# written by `_reject` in `inbox.py`).
STATE_FILE_SUFFIXES = (".md", ".md.reason")


def _ignored_files_under(repo_root, rels):
    result = run_git(
        [
            "git",
            "--literal-pathspecs",
            "-C",
            str(repo_root),
            "ls-files",
            "-z",
            "--others",
            "--ignored",
            "--exclude-standard",
            "--",
            *rels,
        ],
        capture_output=True,
    )
    if result.returncode != 0:
        return []
    listed = [e.decode("utf-8", errors="surrogateescape") for e in result.stdout.split(b"\0") if e]
    return [rel for rel in listed if rel.endswith(STATE_FILE_SUFFIXES)]  # not .DS_Store, *.swp


def refuse_ignored_state(repo_root, paths, *, list_ignored_files=False):
    """Raise `StateIgnoredError` if git ignores a path under `.ccpr-state/` that is
    about to be committed, before anything is staged. `paths` are relative to
    `repo_root`; with `list_ignored_files`, the untracked ignored files ending in
    `STATE_FILE_SUFFIXES` (`.md`, `.md.reason`) under them count too
    (`commit_changes` would not see them). Judged without the index, so a
    tracked file that a rule matches is ignored as well, and a negated rule
    does not count. Files ccpr keeps ignored itself (`*.lock`,
    `*.tmp`, findings in `inbox/incoming/`) are never candidates. Paths outside
    `.ccpr-state/` are not checked.
    """
    given = [posixpath.normpath(p) for p in paths]
    given = [rel for rel in given if _is_under_state(rel)]
    if not given:
        return
    candidates = set(given)
    if list_ignored_files:
        candidates.update(_ignored_files_under(repo_root, given))
    candidates = sorted(rel for rel in candidates if not _ccpr_keeps_ignored(rel))
    if not candidates:
        return
    result = run_git(
        ["git", "-C", str(repo_root), "check-ignore", "--no-index", "-v", "-z", "--stdin"],
        capture_output=True,
        input="\0".join(candidates).encode("utf-8", errors="surrogateescape") + b"\0",
    )
    if result.returncode != 0:  # 1: nothing matches; anything else: git add reports it as before
        return
    fields = [f.decode("utf-8", errors="surrogateescape") for f in result.stdout.split(b"\0")]
    reported = {}
    for source, line, pattern, path in zip(*(iter(fields),) * 4):
        if not pattern.startswith("!"):
            reported[path] = (source, line, pattern)
    for rel in candidates:
        if rel in reported:
            source, line, pattern = reported[rel]
            raise StateIgnoredError(
                f"cannot commit {rel}: git ignores it ({source}:{line}: {pattern}); ccpr's engine state under "
                f"{STATE_DIRECTORY}/ must be committed -- remove that rule and run the command again; "
                "nothing was committed"
            )


def _stage_existing(repo_root, paths):
    """`git add` the paths still in the working tree. A path removed from disk
    is not added: `git add` rejects one that is already gone from the index
    too, and `commit --only` takes the deletion by itself.
    """
    present = [p for p in paths if (Path(repo_root) / p).exists() or (Path(repo_root) / p).is_symlink()]
    if present:
        with _named_index_lock_failure(repo_root):
            run_literal(repo_root, ["add", "--", *present])


def _commit_only_paths(repo_root, message, paths):
    """`commit --only` the paths; if it fails or is interrupted, unstage them again (the index
    entries go back to `HEAD`, the files on disk stay) and re-raise. A failing
    cleanup never hides the commit's own error.
    """
    try:
        with _named_index_lock_failure(repo_root):
            try:
                run_literal(repo_root, ["commit", "--only", "-m", message, "--", *paths])
            except GitError as commit_error:
                raise GitError(
                    f"{commit_error} -- {_SEE_FULL_COMMIT_OUTPUT}", stderr=commit_error.stderr
                ) from commit_error
    except BaseException as exc:  # incl. an interrupt: the index must not keep the paths
        reset = run_git(
            ["git", "--literal-pathspecs", "-C", str(repo_root), "reset", "-q", "--", *paths],
            capture_output=True,
            text=True,
        )
        if reset.returncode != 0:
            command = f"git reset -- {' '.join(paths)}"
            if not isinstance(exc, Exception):  # an interrupt stays the interrupt
                hint = (
                    f"ccpr: the index could not be put back after the interrupt -- the human runs `{command}` "
                    f"(in Claude Code: `! {command}`)"
                )
                print(sanitize_for_terminal(hint), file=sys.stderr)
                raise
            reset_stderr = reset.stderr.strip()
            raise GitCleanupError(
                f"the commit failed ({exc}) and the index could not be put back ({first_stderr_line(reset_stderr)}) -- "
                f"the human runs `{command}` (in Claude Code: `! {command}`)",
                stderr=reset_stderr,
            ) from exc
        raise


def commit_removals(repo_root, paths, message):
    """Delete the files at `paths` (relative to `repo_root`, taken literally) and commit exactly
    those deletions in one commit with `message`, however many there are: the paths go through
    stdin, not the argument list. Anything else the caller has staged or modified stays as it
    is. A path already gone from the disk or the index is part of the commit too.

    If the commit fails or is interrupted before it was made (`HEAD` did not move), the files this
    call deleted are restored from the index; a file that was already missing stays missing, and
    the index is left as it was. After an interrupt that came when the commit stood, nothing is
    restored. Raises `GitError` (carrying git's stderr) for a failed commit, and `GitCleanupError`
    when the files could not be restored either: they are then deleted on disk but not committed.
    """
    ensure_git_idle(repo_root)
    rels = [str(p).replace("\\", "/") for p in paths]
    root = Path(repo_root)
    deleted = [rel for rel in rels if os.path.lexists(root / rel)]
    head_before = _head_or_none(repo_root)
    try:
        for rel in deleted:
            (root / rel).unlink()
        run_nul(
            repo_root,
            ["commit", "--only", "-m", message, "--pathspec-from-file=-", "--pathspec-file-nul"],
            names=rels,
            literal=True,
        )
    except BaseException as exc:  # incl. an interrupt: this call's deletions must not stay
        if deleted and _head_or_none(repo_root) == head_before:
            _restore_deleted(repo_root, deleted, exc)
        raise


def _head_or_none(repo_root):
    try:
        return rev_parse_head(repo_root)
    except GitError:
        return None


def _restore_deleted(repo_root, deleted, cause):
    """Put the files back from the index. When that fails, raise `GitCleanupError` (an interrupt stays
    the interrupt: it prints the same hint and returns)."""
    try:
        run_nul(repo_root, ["checkout", "--pathspec-from-file=-", "--pathspec-file-nul"], names=deleted, literal=True)
    except GitError as restore_error:
        reason = first_stderr_line(getattr(cause, "stderr", None) or str(cause)) or type(cause).__name__
        way_on = _way_on_after_unrestored_removal(repo_root, deleted)
        text = (
            f"the commit failed ({reason}) and the files could not be put back -- "
            f"they are deleted on disk but not committed; {way_on}"
        )
        if isinstance(cause, Exception):
            raise GitCleanupError(text, stderr=restore_error.stderr) from cause
        print(sanitize_for_terminal(f"ccpr: interrupted, {text}"), file=sys.stderr)


def _way_on_after_unrestored_removal(repo_root, deleted):
    again = "`ccpr cleanup --remove` again, which finishes the removal"
    targets = list(dict.fromkeys(rel.rpartition("/")[0] or rel for rel in deleted))
    if _changes_beyond(repo_root, targets, set(deleted)) is not False:
        return f"the human runs {again}"
    command = f"git checkout -- {' '.join(shlex.quote(target) for target in targets)}"
    return f"the human runs `{command}` (in Claude Code: `! {command}`) to get them back, or {again}"


def _changes_beyond(repo_root, directories, deleted):
    """Whether a tracked file under `directories` other than `deleted` differs from the index, or any
    file there is hidden from `git status` (assume-unchanged, skip-worktree): a checkout of the
    directories would reach it. `None` when git cannot say."""
    try:
        status = run_nul(
            repo_root,
            ["status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=no", "--", *directories],
            literal=True,
        )
        listing = run_nul(repo_root, ["ls-files", "-v", "-z", "--", *directories], literal=True)
    except GitError:
        return None
    edited = any(entry[3:] not in deleted and entry[1] != " " for entry in status)
    hidden = any(entry[0] != "H" for entry in listing)
    return edited or hidden


def show_head_content(repo_root, path):
    """The content of `path` as committed at `HEAD`, or `None` if it isn't there.

    "Not there" (never committed, deleted, no commits yet, not a repo) is an
    ordinary outcome, so it never raises; `ccpr.engine.integrity` reads it as
    "not committed".
    """
    rel = str(path).replace("\\", "/")
    result = run_git(
        ["git", "-C", str(repo_root), "show", f"HEAD:{rel}"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return None
    return result.stdout


def last_commit_subject(repo_root, path):
    """The subject line of the newest commit that touched `path`, or `None`
    if there is none (never committed, no commits yet, not a repo).

    A merge commit is listed only when the merge itself changed `path`
    relative to its parents, i.e. a hand-resolved conflict; a fast-forward
    keeps the original commit.
    """
    rel = str(path).replace("\\", "/")
    result = run_git(
        ["git", "--literal-pathspecs", "-C", str(repo_root), "log", "-1", "--format=%s", "--", rel],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def git_init(path):
    """Run `git init` in `path`. Returns the `CompletedProcess`."""
    return run_git(
        ["git", "init", str(path)],
        capture_output=True,
        text=True,
    )
