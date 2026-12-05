"""The worktrees ccpr builds in: an item's (sprint build) and a run's.

`prepare_item_worktree` is the whole of build.md's "prepare the worktree":
the four cases (nothing yet, branch only, something else at the path, both)
and the setup. `create_run_worktree` makes a run's worktree, always new, on
`run/<run-id>`, and `remove_run_worktree` takes it away again. `run_setup` runs
the setup alone, for any worktree path.
Every git call names its directory with `-C`; nothing runs through a shell.
"""

import dataclasses
import os
import re
import shlex
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..errors import EngineError
from ..text_safety import sanitize_for_terminal
from . import gitops
from .commandrun import DEFAULT_COMMAND_TIMEOUT_SECONDS, CommandNotRunError, run_command_line

DEFAULT_SETUP_TIMEOUT_SECONDS = DEFAULT_COMMAND_TIMEOUT_SECONDS
_SETUP_OUTPUT_LINES = 20
_MAX_PATHS_SHOWN = 20
_ITEM_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")
_START_AGAIN = "start the run again, which picks another run id"
_REMOVE_IT = "remove it, or move it away"
_SPRINT_START_AGAIN = "run `ccpr sprint start` again"


WORKTREES_DIRNAME = ".ccpr-worktrees"


def worktrees_dir(project_root):
    """Where the worktrees live (see build.md): inside the project, in a directory `ccpr init` has git ignore."""
    return Path(project_root).resolve() / WORKTREES_DIRNAME


def legacy_worktrees_dir(project_root):
    """Where older ccpr versions kept the worktrees: next to the project, as `<project>.worktrees`. Only
    `ccpr init` (the entry an older init wrote into `settings.local.json`) and the refusal that names the
    move into `worktrees_dir` look at it; nothing is created there.
    """
    root = Path(project_root).resolve()
    return root.parent / f"{root.name}.worktrees"


def legacy_location_reason(project_root, name):
    """The refusal for the worktree `name` (a run id or an item id) that an older ccpr built in the sibling
    directory (`legacy_worktrees_dir`) and that is not in `worktrees_dir` yet: it names the two commands that
    move it. `None` when there is nothing to move: no old worktree, or one in the new place already. A worktree
    is where git registers it, not wherever a directory happens to be; git is asked (`git worktree list`) only
    when a directory exists at the old path.
    """
    old = legacy_worktrees_dir(project_root) / name
    new = worktrees_dir(project_root) / name
    if not old.is_dir():
        return None
    registered = _registered_worktrees(project_root)
    if old.resolve() not in registered or new.resolve() in registered:
        return None
    root = shlex.quote(str(Path(project_root).resolve()))
    return (
        f"the worktree of {name} is still in the old location {old}, but ccpr builds inside the project now, in "
        f"{WORKTREES_DIRNAME}/ -- move it with `mkdir -p {shlex.quote(str(worktrees_dir(project_root)))}` and "
        f"`git -C {root} worktree move {shlex.quote(str(old))} {shlex.quote(str(new))}`, then run this command again"
    )


def require_current_location(project_root, name):
    """Raise `LegacyWorktreeLocationError` (`legacy_location_reason`) for a worktree still in the old place."""
    reason = legacy_location_reason(project_root, name)
    if reason is not None:
        raise LegacyWorktreeLocationError(reason)


def require_worktrees_ignored(project_root, name):
    """Refuse, before anything is created, when git does not ignore `<project>/.ccpr-worktrees/<name>`: a worktree
    there would show as a change of the main checkout (and `git add -A` would stage it as a nested repository).
    """
    if gitops.is_ignored(project_root, f"{WORKTREES_DIRNAME}/{name}"):
        return
    raise WorktreeError(
        f"git does not ignore {WORKTREES_DIRNAME}/ in {project_root}, so a worktree there would show up as a "
        "change of the main checkout -- run `ccpr init`, which lists the directory in the managed block of "
        ".gitignore, commit .gitignore, then run this command again"
    )


def run_worktree_path(project_root, run_id):
    """The path of a run's worktree (`create_run_worktree`)."""
    return worktrees_dir(project_root) / run_id


def no_setup_warning(project_root, run_id):
    """The warning for the worktree of `run_id` that no `commands.setup` prepared."""
    path = run_worktree_path(project_root, run_id)
    return (
        f"the worktree {path} has no environment of its own: this project has no commands.setup -- if its tests "
        "need one (e.g. a virtual environment), add commands.setup with `ccpr config write`"
    )


@dataclass(frozen=True)
class RunCheckout:
    """Where a run's code lives while it has a worktree: the `branch` checked out in `path`."""

    branch: str
    path: Path


def run_branch(run_state):
    """The branch a run's code lives on: `run/<run id>` for a run that builds in a worktree, `sprint/<sprint>`
    for a run whose sprint lives in its sprint worktree, `None` for a run with neither.
    """
    if run_state.worktree:
        return f"{gitops.RUN_BRANCH_PREFIX}{run_state.run}"
    if run_state.sprint_worktree and run_state.sprint:
        return gitops.sprint_branch(run_state.sprint)
    return None


def run_checkout(project_root, run_state):
    """`RunCheckout` of a run (the branch of `run_branch` in the worktree path of `run_worktree_path`), or `None`.

    Raises `LegacyWorktreeLocationError` for a run whose worktree is still in the old sibling directory.
    """
    branch = run_branch(run_state)
    if branch is None:
        return None
    require_current_location(project_root, run_state.run)
    return RunCheckout(branch, run_worktree_path(project_root, run_state.run))


@dataclass(frozen=True)
class ReviewRange:
    """What a review of a run reads: the commits of `head` that `base` does not reach (`base..head`), the
    diff being `base...head`. Both are refs git resolves in the main checkout.
    """

    base: str | None
    head: str


def review_range(project_root, run_state):
    """The review range of a run: `run_base..HEAD` for a run without a worktree; for a run in one (its own or its
    sprint's), the commits of its branch (`run/<run id>`, `sprint/<sprint>`) that the integration branch (the
    branch checked out in the main checkout) does not reach, so what other runs land on it or a pull brings in
    is not the run's own.

    Raises `WorktreeError` for a run in a worktree when the main checkout is on a detached HEAD or the branch is
    missing, and a git error when the main checkout has a `run/*`, `sprint/*` or `item/*` branch checked out
    (it is then not the integration branch).
    """
    checkout = run_checkout(project_root, run_state)
    if checkout is None:
        return ReviewRange(run_state.run_base, "HEAD")
    gitops.ensure_not_on_run_branch(project_root)
    gitops.ensure_not_on_sprint_branch(project_root)
    gitops.ensure_not_on_item_branch(project_root)
    integration = _integration_branch(project_root)
    branch = checkout.branch
    if not gitops.branch_exists(project_root, branch):
        raise RunBranchMissingError(_missing_branch_reason(project_root, run_state, branch))
    return ReviewRange(_head_ref(integration), _head_ref(branch))


def _missing_branch_reason(project_root, run_state, branch):
    """Why the review range of a run whose `branch` is missing cannot be determined, with the way out: a run
    in its own worktree whose branch only exists as a remote-tracking branch (handed over from another clone)
    is continued with `ccpr runs take-over`, any other run restores the branch from the reflog.
    """
    cannot = f"the branch {branch} of run {run_state.run} does not exist, so its review range cannot be determined -- "
    remotes = gitops.remote_tracking_refs(project_root, branch) if run_state.worktree else []
    if remotes:
        held_by = ", ".join(f"{remote}/{branch}" for remote in remotes)
        return (
            f"{cannot}it exists as {held_by} only; continue the run in this clone with "
            f"`ccpr runs take-over {run_state.run}`"
        )
    return f"{cannot}restore it with `git branch {branch} <last commit of the run>` (`git reflog` lists the commit)"


def review_range_or_reason(project_root, run_state):
    """`(review_range, None)`, or `(None, reason)` when `review_range` refuses: the reason names what is
    wrong and the way out, for `ccpr status`, which shows everything else of the run all the same.
    """
    try:
        return review_range(project_root, run_state), None
    except (RunBranchMissingError, LegacyWorktreeLocationError) as exc:
        return None, str(exc)
    except (
        WorktreeError,
        gitops.RunBranchCheckedOutError,
        gitops.SprintBranchCheckedOutError,
        gitops.ItemBranchCheckedOutError,
    ) as exc:
        return None, f"{exc} (for example `git switch main` in the main checkout)"


def review_range_warning(project_root, run_state, run_range):
    """A warning for the range of a run in a worktree whose integration branch does not contain the run's
    start commit (the main checkout is on some other branch, so the range also holds commits that are not the
    run's), else `None`: for a run without a worktree, without a run base, or without a determinable range.
    """
    if run_range is None or run_checkout(project_root, run_state) is None or run_state.run_base is None:
        return None
    if gitops.is_ancestor(project_root, run_state.run_base, run_range.base):
        return None
    integration = run_range.base.removeprefix("refs/heads/")
    return (
        f"the main checkout is on branch {integration}, which does not contain the run's start commit "
        f"{run_state.run_base} -- the review range then also holds commits that are not this run's; switch back "
        "to the branch the run started from (for example `git switch main` in the main checkout) or confirm "
        "this range"
    )


class WorktreeError(EngineError):
    """The item's worktree cannot be prepared; nothing was changed unless the message says otherwise."""


class LegacyWorktreeLocationError(WorktreeError):
    """A worktree is still in the old sibling directory; its message names the commands that move it."""


class RunBranchMissingError(WorktreeError):
    """The branch of a run in a worktree does not exist."""


class WorktreeSetupError(WorktreeError):
    """`commands.setup` failed or could not run; the worktree stays."""


@dataclass(frozen=True)
class RunWorktree:
    worktree: str
    branch: str
    integration_branch: str
    setup: dict | None = None  # None without `commands.setup`, else {"command", "status": "ok"}
    branch_created: bool = True  # False for a branch that was there before (`remove_run_worktree` keeps it)


@dataclass(frozen=True)
class TakenOverWorktree(RunWorktree):
    """What `take_over_run_worktree` found or made: `source` is `existing-worktree`, `local-branch` or
    `remote-branch`, `remote` the remote of the remote-tracking branch a `remote-branch` was made from."""

    source: str = "local-branch"
    remote: str | None = None


@dataclass(frozen=True)
class ItemWorktree:
    worktree: str
    branch: str
    integration_branch: str
    created: bool
    rebased: bool
    commits: list = field(
        default_factory=list
    )  # item commits not on the integration branch: hash, subject; oldest first
    setup: dict | None = None  # None without `commands.setup`, else {"command", "status": "ok"}

    def to_dict(self):
        return asdict(self)


def prepare_item_worktree(
    project_root, item_id, setup_command=None, setup_timeout=DEFAULT_SETUP_TIMEOUT_SECONDS, integration_branch=None
):
    """Make `<project>/.ccpr-worktrees/<item_id>` a clean worktree of branch `item/<item_id>`,
    rebased onto `integration_branch` (the sprint branch of a sprint in its worktree) or, without it, onto
    the branch checked out in the main checkout, and run `setup_command` in it.

    Raises `WorktreeError` (refusals, before anything changed, a missing `integration_branch` among them; a
    rebase conflict, after it was aborted), `WorktreeSetupError` (setup failed, worktree kept) or
    `ItemBranchCheckedOutError`.
    """
    _require_plain_name(item_id, "item id")
    require_current_location(project_root, item_id)
    require_worktrees_ignored(project_root, item_id)
    if integration_branch is None:
        integration = _integration_branch(project_root)
    elif gitops.branch_exists(project_root, integration_branch):
        integration = integration_branch
    else:
        raise WorktreeError(
            f"the sprint branch {integration_branch} does not exist, so the branch of item {item_id} cannot start "
            f"from it -- restore it with `git branch {integration_branch} <last commit of the sprint>` "
            "(`git reflog` lists the commit)"
        )
    gitops.ensure_not_on_item_branch(project_root)

    branch = f"{gitops.ITEM_BRANCH_PREFIX}{item_id}"
    path = worktrees_dir(project_root) / item_id
    registered = _registered_worktrees(project_root)
    is_registered = path.resolve() in registered
    occupant = registered.get(path.resolve())
    retry = f"`git worktree remove {shlex.quote(str(path))}`, then `ccpr sprint worktree {item_id}`"

    if not is_registered:
        _refuse_unregistered_occupant(path, item_id)
        _refuse_branch_elsewhere(branch, registered, item_id)
        created = True
        if gitops.branch_exists(project_root, branch):
            gitops.run(project_root, ["worktree", "add", str(path), branch])
        else:
            gitops.run(project_root, ["worktree", "add", "-b", branch, str(path), _head_ref(integration)])
        rebased = _rebase(path, branch, integration)
    else:
        if occupant != branch:
            raise WorktreeError(
                f"{path} is a worktree on {_describe_checkout(occupant)}, not on branch {branch} -- "
                f"a human must look; to start over use {retry} again"
            )
        if not path.is_dir():
            raise WorktreeError(
                f"{path} is registered as a worktree but its directory is missing -- "
                "a human must look (`git worktree prune` forgets it)"
            )
        created = False
        dirty = dirty_paths(path)
        if dirty:
            raise WorktreeError(f"the worktree {path} has uncommitted or untracked files: {list_paths(dirty)}")
        rebased = _rebase(path, branch, integration)

    setup = run_setup(path, setup_command, setup_timeout) if setup_command is not None else None
    return ItemWorktree(str(path), branch, integration, created, rebased, _item_commits(path, integration), setup)


def create_run_worktree(project_root, run_id, setup_command=None, setup_timeout=DEFAULT_SETUP_TIMEOUT_SECONDS):
    """Make `<project>/.ccpr-worktrees/<run_id>` a new worktree on a new branch `run/<run_id>`, started from
    the branch checked out in the main checkout, and run `setup_command` in it.

    A run's worktree is always new: anything at the path, a registration of it or an existing
    `run/<run_id>` branch is refused, with nothing changed. A failing setup or an interrupt removes the worktree and
    branch again before it raises `WorktreeSetupError`, which says so. Raises `WorktreeError` for the
    refusals and for a removal that fails.
    """
    _require_plain_name(run_id, "run id")
    branch = f"{gitops.RUN_BRANCH_PREFIX}{run_id}"
    return _create_worktree(project_root, run_id, branch, setup_command, setup_timeout, _START_AGAIN, _START_AGAIN)


def create_sprint_worktree(
    project_root, run_id, sprint_name, setup_command=None, setup_timeout=DEFAULT_SETUP_TIMEOUT_SECONDS
):
    """Make `<project>/.ccpr-worktrees/<run_id>` a new worktree on a new branch `sprint/<sprint name>`
    (`gitops.sprint_branch`), started from the branch checked out in the main checkout, and run `setup_command` in it.

    Refuses, with nothing changed, anything at the path, a registration of it, an existing sprint branch and a name
    git rejects as a branch (`gitops.GitError`). A failing setup or an interrupt removes the worktree and branch
    again before it raises `WorktreeSetupError`, which says so.
    """
    _require_plain_name(run_id, "run id")
    branch = gitops.sprint_branch(sprint_name)
    gitops.ensure_valid_branch_name(project_root, branch)
    return _create_worktree(project_root, run_id, branch, setup_command, setup_timeout, _REMOVE_IT, _SPRINT_START_AGAIN)


def _create_worktree(project_root, run_id, branch, setup_command, setup_timeout, way_out, after_setup_failure):
    """`way_out` goes with a refusal (something is in the way), `after_setup_failure` with a failed setup, whose
    worktree and branch are removed again."""
    require_worktrees_ignored(project_root, run_id)
    integration = _integration_branch(project_root)
    path = run_worktree_path(project_root, run_id)
    _refuse_anything_at(path, project_root, way_out)
    if gitops.branch_exists(project_root, branch):
        raise WorktreeError(f"branch {branch} already exists -- {way_out}")

    created = RunWorktree(str(path), branch, integration)
    add = ["worktree", "add", "-b", branch, str(path), _head_ref(integration)]
    return _add_and_set_up(project_root, created, add, setup_command, setup_timeout, after_setup_failure)


def _add_and_set_up(project_root, created, add_args, setup_command, setup_timeout, after_setup_failure):
    """`git <add_args>` (a `worktree add` of `created`), then the setup. A failure after the add, an interrupt
    included, removes what `created` says was made (`_removal_outcome`); a refusal of the add itself removes nothing.
    Returns `created` with the setup result."""
    path = created.worktree
    setup_started = False
    try:
        gitops.run(project_root, add_args)
        if setup_command is None:
            return created
        setup_started = True
        setup = run_setup(path, setup_command, setup_timeout)
    except BaseException as exc:  # incl. an interrupt: the run was never written, so nothing may linger
        if isinstance(exc, gitops.GitError) and not setup_started:
            raise  # git refused the add itself, so it made nothing of ours to remove
        outcome = _removal_outcome(project_root, created, after_setup_failure)
        if isinstance(exc, WorktreeSetupError):
            raise WorktreeSetupError(f"{exc}\n{outcome}") from exc
        raise
    return dataclasses.replace(created, setup=setup)


def take_over_run_worktree(project_root, run_id, setup_command=None, setup_timeout=DEFAULT_SETUP_TIMEOUT_SECONDS):
    """Continue the run `run_id` in this clone: make `<project>/.ccpr-worktrees/<run_id>` a worktree on the
    existing branch `run/<run_id>`, or, when only a remote-tracking branch of it exists (the run was handed over from
    another clone and fetched), on a new local branch that tracks it, and run `setup_command` in it. A registered
    worktree on the run branch is reused as it is (only the setup runs). Never fetches or pushes.

    Refuses, with nothing changed (`WorktreeError`): a path that is not a worktree or one on another branch, a run
    branch checked out elsewhere, no branch at all (names `git fetch`), a local branch that differs from its
    remote-tracking branch (names the command for behind, ahead or diverged), several remotes holding the branch,
    a worktree in the old location, a directory git does not ignore, a detached main checkout. A failing setup or an
    interrupt removes the worktree and only a branch this call created before it raises `WorktreeSetupError`, which
    says so.
    """
    _require_plain_name(run_id, "run id")
    require_current_location(project_root, run_id)
    require_worktrees_ignored(project_root, run_id)
    integration = _integration_branch(project_root)
    branch = f"{gitops.RUN_BRANCH_PREFIX}{run_id}"
    path = run_worktree_path(project_root, run_id)
    again = f"run `ccpr runs take-over {run_id}` again"
    registered = _registered_worktrees(project_root)

    if path.resolve() in registered:
        return _reuse_registered_worktree(
            project_root, path, registered[path.resolve()], branch, integration, again, (setup_command, setup_timeout)
        )
    _refuse_anything_at(path, project_root, _REMOVE_IT)
    for other, checked_out in registered.items():
        if checked_out == branch:
            raise WorktreeError(
                f"branch {branch} is checked out in another worktree, {other} -- remove that worktree "
                f"(`git worktree remove {shlex.quote(str(other))}`) or switch it to another branch, then {again}"
            )

    remotes = gitops.remote_tracking_refs(project_root, branch)
    if gitops.branch_exists(project_root, branch):
        for remote in remotes:
            _refuse_when_different(project_root, branch, remote, again)
        created = TakenOverWorktree(str(path), branch, integration, branch_created=False)
        add = ["worktree", "add", str(path), branch]
    elif not remotes:
        raise WorktreeError(
            f"there is no branch {branch} here, neither local nor remote-tracking -- fetch it from the remote the run "
            f"was handed over to with `git fetch`, then {again}"
        )
    elif len(remotes) > 1:
        choices = " or ".join(f"`git branch {branch} {remote}/{branch}`" for remote in remotes)
        raise WorktreeError(
            f"{branch} exists on several remotes ({', '.join(f'{remote}/{branch}' for remote in remotes)}) -- "
            f"create the local branch from the right one with {choices}, then {again}"
        )
    else:
        remote = remotes[0]
        created = TakenOverWorktree(
            str(path), branch, integration, branch_created=True, source="remote-branch", remote=remote
        )
        add = ["worktree", "add", "--track", "-b", branch, str(path), f"refs/remotes/{remote}/{branch}"]
    return _add_and_set_up(project_root, created, add, setup_command, setup_timeout, again)


def _refuse_when_different(project_root, branch, remote, again):
    """Refuse a local `branch` whose commit is not the one of `remote/branch`, with the command for its case."""
    remote_ref = f"{remote}/{branch}"
    local_tip = gitops.run(project_root, ["rev-parse", f"refs/heads/{branch}"])
    remote_tip = gitops.run(project_root, ["rev-parse", f"refs/remotes/{remote_ref}"])
    if local_tip == remote_tip:
        return
    differ = f"{branch} and {remote_ref} point to different commits"
    quoted_remote = shlex.quote(remote)
    if gitops.is_ancestor(project_root, local_tip, remote_tip):
        raise WorktreeError(
            f"{differ}; the local branch is behind -- bring it up with `git branch -f {branch} {remote_ref}`, "
            f"then {again}"
        )
    if gitops.is_ancestor(project_root, remote_tip, local_tip):
        raise WorktreeError(
            f"{differ}; the local branch is ahead -- push it first with `git push {quoted_remote} {branch}`, "
            f"then {again}"
        )
    raise WorktreeError(
        f"{differ}; they have diverged -- see the difference with `git log --left-right --oneline "
        f"{branch}...{remote_ref}`, then a human merges or resets the local branch, and {again}"
    )


def _reuse_registered_worktree(project_root, path, occupant, branch, integration, again, setup):
    """The worktree registered at `path` is the run's when it has `branch` checked out; only its setup runs, and a
    failing setup removes nothing, since take-over made nothing."""
    if occupant != branch:
        raise WorktreeError(
            f"{path} is a worktree on {_describe_checkout(occupant)}, not on branch {branch} -- a human must look"
        )
    if not path.is_dir():
        raise WorktreeError(
            f"{path} is registered as a worktree but its directory is missing -- "
            "`git worktree prune` forgets it, then " + again
        )
    reused = TakenOverWorktree(str(path), branch, integration, branch_created=False, source="existing-worktree")
    setup_command, setup_timeout = setup
    if setup_command is None:
        return reused
    try:
        return dataclasses.replace(reused, setup=run_setup(path, setup_command, setup_timeout))
    except WorktreeSetupError as exc:
        raise WorktreeSetupError(
            f"{exc}\nnothing was removed: the worktree and its branch were there already -- fix the setup, then {again}"
        ) from exc


def remove_run_worktree(project_root, created):
    """Remove the worktree directory and the branch `create_run_worktree` made (`created` is its result).

    Raises `WorktreeError` naming what is left and how a human removes it, if either could not go.
    """
    path, branch = created.worktree, created.branch
    failures = []
    removals = [["worktree", "remove", "--force", path]]
    if created.branch_created:
        removals.append(["branch", "-D", branch])
    for args in removals:
        try:
            gitops.run(project_root, args)
        except gitops.GitError as exc:
            failures.append(str(exc))
    left = _what_is_left(project_root, path, branch if created.branch_created else None)
    if left:
        raise WorktreeError(
            f"the run's worktree could not be removed completely ({'; '.join(failures)}) -- still there: "
            f"{', '.join(what for what, _ in left)}; remove it by hand: " + ", then ".join(how for _, how in left)
        )


def _removal_outcome(project_root, created, after_setup_failure):
    try:
        remove_run_worktree(project_root, created)
    except WorktreeError as exc:
        return str(exc)
    if not created.branch_created:
        return (
            f"the worktree was removed, the branch {created.branch} stays -- fix the setup, then {after_setup_failure}"
        )
    return f"the worktree and branch were removed -- fix the setup, then {after_setup_failure}"


def _what_is_left(project_root, path, branch):
    """[(what, how to remove it)] for the directory, git's registration and the branch of a run worktree."""
    left = []
    if os.path.lexists(path):
        left.append((f"the directory {path}", f"delete the directory {path}"))
    if Path(path).resolve() in _registered_worktrees(project_root):
        left.append(("its registration as a git worktree", "run `git worktree prune`"))
    if branch is not None and gitops.branch_exists(project_root, branch):
        left.append((f"branch {branch}", f"run `git branch -D {branch}`"))
    return left


def _refuse_anything_at(path, project_root, way_out):
    if os.path.lexists(path):
        raise WorktreeError(f"{path} already exists -- {way_out}")
    if path.resolve() in _registered_worktrees(project_root):
        raise WorktreeError(f"{path} is still registered as a git worktree -- {way_out}")


def _require_plain_name(name, what):
    if not _ITEM_ID.match(name) or ".." in name or name.endswith((".lock", ".")):
        raise WorktreeError(
            f"invalid {what} {name!r}: letters, digits, '.', '_' and '-' only, starting with a letter or digit"
        )


def _integration_branch(project_root):
    branch = gitops.current_branch(project_root)
    if branch is None:
        raise WorktreeError(
            f"the main checkout {project_root} is on a detached HEAD, not on a branch -- "
            "check out the integration branch first"
        )
    return branch


def run_setup(worktree, command, timeout=DEFAULT_SETUP_TIMEOUT_SECONDS):
    """Run the project's setup `command` in `worktree`. Returns `{"command", "status": "ok"}`;
    `WorktreeSetupError` for a non-zero exit (with its status and the last lines of its output)
    or a command that could not run (unparsable, empty, not startable, timed out).
    """
    try:
        outcome = run_command_line(command, worktree, timeout)
    except CommandNotRunError as exc:
        raise WorktreeSetupError(f"setup `{command}` could not run in {worktree}: {exc}") from exc
    if outcome.returncode != 0:
        lines = outcome.output_tail.splitlines()[-_SETUP_OUTPUT_LINES:]
        raise WorktreeSetupError(
            f"setup `{command}` failed in {worktree} with exit status {outcome.returncode}"
            + ("\n" + "\n".join(lines) if lines else "")
        )
    return {"command": command, "status": "ok"}


def _registered_worktrees(project_root):
    """{resolved path: checked-out branch, or None for a detached HEAD} of every worktree of the repository."""
    result = gitops.run_git(
        ["git", "-C", str(project_root), "worktree", "list", "--porcelain", "-z"], capture_output=True
    )
    if result.returncode != 0:
        raise WorktreeError(
            "cannot list the git worktrees: " + gitops.first_stderr_line(result.stderr.decode(errors="replace"))
        )
    worktrees = {}
    current = None
    for entry in result.stdout.split(b"\0"):
        text = entry.decode("utf-8", errors="surrogateescape")
        if text.startswith("worktree "):
            current = Path(text.removeprefix("worktree ")).resolve()
            worktrees[current] = None
        elif text.startswith("branch refs/heads/") and current is not None:
            worktrees[current] = text.removeprefix("branch refs/heads/")
    return worktrees


def _head_ref(branch):
    """The full ref of a local branch, so a tag of the same name cannot take its place as a revision."""
    return f"refs/heads/{branch}"


def _describe_checkout(branch):
    return "a detached HEAD" if branch is None else f"branch {branch}"


def _refuse_unregistered_occupant(path, item_id):
    if not path.exists() and not path.is_symlink():
        return
    if path.is_dir() and not path.is_symlink():
        entries = len(list(path.iterdir()))
        if entries == 0:
            return  # `git worktree add` accepts an empty directory
        what = f"a directory with {entries} entries"
    else:
        what = "a file"
    raise WorktreeError(
        f"{path} exists but is not a git worktree (it is {what}) -- move it away, "
        f"then run `ccpr sprint worktree {item_id}` again"
    )


def _refuse_branch_elsewhere(branch, registered, item_id):
    for other, checked_out in registered.items():
        if checked_out == branch:
            raise WorktreeError(
                f"branch {branch} is checked out in another worktree, {other} -- "
                f"a human must look; `ccpr sprint worktree {item_id}` expects it at its own path"
            )


def dirty_paths(worktree, exclude=None):
    """The paths `git status` shows as changed in `worktree`, leaving out the directory `exclude` if given."""
    pathspec = ["--", ".", f":(exclude){exclude}"] if exclude else []
    listing = gitops.run_nul(worktree, ["status", "--porcelain", "-z", *pathspec])
    paths = []
    entries = iter(listing)
    for entry in entries:
        paths.append(entry[3:])
        if entry[0] in "RC" or entry[1] in "RC":
            next(entries, None)  # the origin path of a rename or copy
    return paths


def list_paths(paths):
    shown = [sanitize_for_terminal(p) for p in paths[:_MAX_PATHS_SHOWN]]
    more = len(paths) - len(shown)
    return ", ".join(shown) + (f" (and {more} more)" if more else "")


def _rebase(worktree, branch, integration):
    """Rebase `branch` (checked out in `worktree`) onto `integration`; True if the branch moved.
    On a failure the rebase is aborted; the error says so only when the abort was checked.
    """
    before = gitops.run(worktree, ["rev-parse", "HEAD"])
    result = gitops.run_git(
        ["git", "-C", str(worktree), "rebase", _head_ref(integration)], capture_output=True, text=True
    )
    if result.returncode != 0:
        conflicting = conflicting_paths(worktree)
        aborted = _abort_rebase(worktree, before)
        reason = (
            f"conflicts in {list_paths(conflicting)}"
            if conflicting
            else f"failed: {gitops.first_stderr_line(result.stderr.strip())}"
        )
        outcome = (
            "the rebase was aborted and the branch is as it was"
            if aborted
            else f"the rebase could not be aborted -- {worktree} may be stopped in the middle of it, "
            "a human must finish or abort it there"
        )
        raise WorktreeError(f"rebasing {branch} onto {integration} {reason}; {outcome}")
    return gitops.run(worktree, ["rev-parse", "HEAD"]) != before


def conflicting_paths(worktree):
    try:
        return gitops.run_nul(worktree, ["diff", "--name-only", "--diff-filter=U", "-z"])
    except gitops.GitError:
        return []


def _abort_rebase(worktree, head_before):
    """True if no rebase is left in progress and the branch is at `head_before`.

    `rebase --abort` is tried but its exit status does not decide: a rebase that failed before it
    started has nothing to abort, and git's own state is what says whether the branch is as it was.
    """
    gitops.run_git(["git", "-C", str(worktree), "rebase", "--abort"], capture_output=True, text=True)
    try:
        return not _rebase_in_progress(worktree) and gitops.run(worktree, ["rev-parse", "HEAD"]) == head_before
    except gitops.GitError:
        return False


def _rebase_in_progress(worktree):
    for name in ("rebase-merge", "rebase-apply"):
        path = Path(gitops.run(worktree, ["rev-parse", "--git-path", name]))
        if (path if path.is_absolute() else Path(worktree) / path).exists():
            return True
    return False


def _item_commits(worktree, integration):
    entries = gitops.run_nul(worktree, ["log", "-z", "--reverse", "--format=%H %s", f"{_head_ref(integration)}..HEAD"])
    return [dict(zip(("hash", "subject"), entry.split(" ", 1))) for entry in entries]
