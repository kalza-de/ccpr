"""Landing a run that builds in a worktree (its own, or its sprint's): bring the integration branch into the run branch
(`land`), say whether that is done (`not_landed_reason`, behind the `landed` gate criterion),
merge the run branch into the integration branch when the run closes (`merge_run_branch`) and
take the worktree away again (`remove_worktree`, `delete_branch`).

The integration branch is the branch checked out in the main checkout (`worktrees.review_range`).
It counts as brought in when it has no change outside `.ccpr-state/` that the run branch lacks: the
engine commits its own state on the integration branch all the time, and that must not demand a merge.
Every git call names its directory with `-C`; nothing runs through a shell.
"""

import dataclasses
import shlex
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..errors import EngineError
from ..text_safety import sanitize_for_terminal
from . import gitops, readonly, runs, sprintrun, worktrees

_STATE_DIR = ".ccpr-state"
# What other runs commit on the integration branch themselves: their review report, triage note, retro and test
# environment record, and the agents' memory. Exact patterns, not all of `.ccpr-docs/`: other documents there are no run's own output.
OUTPUTS_OF_OTHER_RUNS = (
    ":(glob).ccpr-docs/reviews/*-review.md",
    ":(glob).ccpr-docs/bugfix/*-triage.md",
    ":(glob).ccpr-docs/retros/*-*-[0-9]*.md",
    ":(glob).ccpr-docs/test-env/*-test-env.md",
    gitops.AGENT_MEMORY_DIR,
)
_SHORT_SHA = 7


class LandingError(EngineError):
    """The landing was refused or failed; the message names the cause and the way out."""


class LandingConflictError(LandingError):
    """Merging the integration branch into the run branch conflicts; the merge is left open in the
    worktree. `landing` is the (unmerged) `Landing` with the conflicting paths.
    """

    def __init__(self, message, landing):
        super().__init__(message)
        self.landing = landing


class RunMergeError(LandingError):
    """Merging the run branch into the integration branch failed; the run stays open."""


@dataclass(frozen=True)
class Landing:
    """What `land` found or did: `merged` is whether it made a merge commit (`merge_commit`) in the worktree."""

    run: str
    worktree: str | None  # `None` (with `branch` and `integration_branch`) for a run without a worktree
    branch: str | None
    integration_branch: str | None
    merged: bool
    merge_commit: str | None = None
    conflicts: list = field(default_factory=list)
    protected: list = field(default_factory=list)  # [{"sha", "path"}]; refused, so only ever empty in a result

    def to_dict(self):
        return asdict(self)


@dataclass(frozen=True)
class RunClosure:
    """What closing or abandoning a run in a worktree did to its branch and worktree. `left` holds what
    could not be removed, each `{"what", "how"}`, `how` being the way to remove it by hand.
    """

    branch: str
    worktree: str
    integration_branch: str | None = None  # set when the run branch was merged into it
    merge_commit: str | None = None  # None: nothing needed merging
    worktree_removed: bool = False
    branch_deleted: bool = False
    left: list = field(default_factory=list)
    delete_remote_branch: str | None = None  # the command that deletes the branch's upstream; set only with one

    def to_dict(self):
        data = asdict(self)
        if self.delete_remote_branch is None:
            del data["delete_remote_branch"]
        return data

    def lines(self):
        return closure_lines(self.to_dict())


def closure_lines(closure):
    """One line per fact of a `RunClosure.to_dict()`, safe to print."""
    lines = []
    if closure["integration_branch"] is not None:
        if closure["merge_commit"] is None:
            lines.append(f"nothing to merge: {closure['branch']} is already in {closure['integration_branch']}")
        else:
            lines.append(f"merged {closure['branch']} into {closure['integration_branch']} ({closure['merge_commit']})")
    if closure["worktree_removed"]:
        lines.append(f"removed worktree {closure['worktree']}")
    if closure["branch_deleted"]:
        lines.append(f"deleted branch {closure['branch']}")
    lines.extend(f"left {item['what']} -- remove it by hand: {item['how']}" for item in closure["left"])
    if closure.get("delete_remote_branch"):
        lines.append(
            f"kept the remote branch of {closure['branch']} -- delete it with `{closure['delete_remote_branch']}`"
        )
    if closure.get("branch_kept"):
        lines.append(f"kept branch {closure['branch']} -- delete it with `{closure['delete_branch']}`")
    return [sanitize_for_terminal(line) for line in lines]


# -- what the landing needs to hold -------------------------------------------------------------------------------


def nothing_to_land_reason(run_state):
    """Why a run without a worktree has nothing to land, e.g. one started before its recipe set `worktree: true`."""
    return f"run {run_state.run} has no worktree, so there is nothing to land"


def _worktree_and_range(project_root, run_state):
    """`(worktree path, ReviewRange)`; `LandingError` for a run without a worktree or an undeterminable range."""
    checkout = worktrees.run_checkout(project_root, run_state)
    if checkout is None:
        raise LandingError(nothing_to_land_reason(run_state))
    run_range, reason = worktrees.review_range_or_reason(project_root, run_state)
    if run_range is None:
        raise LandingError(reason)
    return checkout.path, run_range


def _integration(run_range):
    return run_range.base.removeprefix("refs/heads/")


def _quoted(path):
    return shlex.quote(str(path))


def _missing_worktree_reason(project_root, path, run_state):
    if Path(path).is_dir():
        return None
    in_the_old_location = worktrees.legacy_location_reason(project_root, run_state.run)
    if in_the_old_location is not None:
        return in_the_old_location
    root = _quoted(project_root)
    return (
        f"the worktree {path} of run {run_state.run} is missing -- `git -C {root} worktree prune` forgets it, then "
        f"`git -C {root} worktree add {_quoted(path)} {worktrees.run_branch(run_state)}` restores it"
    )


def _wrong_checkout_reason(path, run_state):
    branch = worktrees.run_branch(run_state)
    checked_out = gitops.current_branch(path)
    if checked_out == branch:
        return None
    what = "a detached HEAD" if checked_out is None else f"the branch {sanitize_for_terminal(checked_out)}"
    return (
        f"the worktree {path} has {what} checked out, not {branch} -- `git -C {_quoted(path)} switch {branch}` "
        "checks it out, then run the command again"
    )


def _merge_in_progress(path):
    git_path = Path(gitops.run(path, ["rev-parse", "--git-path", "MERGE_HEAD"]))
    return (git_path if git_path.is_absolute() else Path(path) / git_path).exists()


def _merge_in_progress_reason(path):
    if not _merge_in_progress(path):
        return None
    quoted = _quoted(path)
    return (
        f"a merge is in progress in {path} -- after resolving it finish it with `git -C {quoted} commit --no-edit`, "
        f"or give it up with `git -C {quoted} merge --abort`"
    )


def _uncommitted_reason(path, then):
    if not gitops.has_uncommitted_changes(path):
        return None
    quoted = _quoted(path)
    return (
        f"the worktree {path} has uncommitted changes: {worktrees.list_paths(worktrees.dirty_paths(path, exclude=gitops.AGENT_MEMORY_DIR))} -- commit them "
        f"(`git -C {quoted} add <paths>`, `git -C {quoted} commit -m <message>`) or discard them, then {then}"
    )


def _protected_changes(project_root, run_range):
    """`[(sha, path, is_merge)]` of protected paths the run branch changes against the integration branch: by
    a commit (`sprintrun.protected_path_changes`; the engine never commits on a run branch, so an engine
    subject is no excuse) or by the resolution of a merge in it (what a merge commit
    differs from both its parents in), which the commit scan does not see.
    """
    commits = sprintrun.protected_path_changes(project_root, *_bounds(run_range), skip_engine_commits=False)
    found = [(sha, path, False) for sha, path in commits]
    merges = gitops.run_nul(project_root, ["log", "-z", "--merges", "--format=%H", "..".join(_bounds(run_range))])
    for sha in merges:
        resolved = gitops.run_nul(project_root, ["diff-tree", "-r", "--cc", "--name-only", "-z", "--no-commit-id", sha])
        found.extend((sha, path, True) for path in resolved if sprintrun.is_protected_path(path))
    return found


def _bounds(run_range):
    return run_range.base, run_range.head


def _protected_reason(path, run_state, found):
    if not found:
        return None
    listing = ", ".join(f"{sha[:_SHORT_SHA]} {sanitize_for_terminal(changed)}" for sha, changed, _merge in found)
    merge = next((sha for sha, _changed, is_merge in found if is_merge), None)
    undo = (
        f"; if the merge commit {merge[:_SHORT_SHA]} is the tip of {worktrees.run_branch(run_state)}, it is undone with "
        f"`git -C {_quoted(path)} reset --keep {merge}^1`, to resolve the conflict again without them"
        if merge
        else ""
    )
    return (
        f"the branch {worktrees.run_branch(run_state)} changes protected paths, which only a human changes: {listing} -- take "
        f"these changes out of the branch (a human rewrites its commits in {path}) or land them outside the run, "
        f"then run `ccpr runs land` again{undo}"
    )


def _moved_in_code(project_root, run_range, ignore_paths=()):
    """Whether the integration branch has a change outside `.ccpr-state/` and `ignore_paths` (pathspecs)
    that the run branch lacks.
    """
    fork = gitops.run(project_root, ["merge-base", run_range.base, run_range.head])
    ignored = [readonly.exclude_pathspec(path) for path in ignore_paths]
    changed = gitops.run(
        project_root,
        ["diff", "--name-only", fork, run_range.base, "--", ".", f":(exclude){_STATE_DIR}", *ignored],
    )
    return bool(changed)


def brought_in_integration(project_root, run_state):
    """The full ref of the integration branch when the run branch has all its changes outside `.ccpr-state/`,
    which is what a landing merge leaves, else `None`; also `None` when that cannot be told (the strict
    reading then applies). The `unchanged` check of the worktree does not count a path that has this content
    as changed.
    """
    try:
        _path, run_range = _worktree_and_range(project_root, run_state)
        return None if _moved_in_code(project_root, run_range) else run_range.base
    except EngineError:
        return None


# -- ccpr runs land -----------------------------------------------------------------------------------------------


def land(project_root, run_state):
    """Bring the integration branch into the run branch, in the run's worktree, when it has moved in code.

    A run without a worktree has nothing to land: the result has `merged` false and nothing else set, and nothing
    is changed. Refuses (`LandingError`, nothing changed) an undeterminable range, a missing worktree directory,
    a worktree without the run branch checked out, a merge already in progress there, uncommitted changes there
    and protected paths in the branch diff. A conflict leaves the merge open in the worktree (`LandingConflictError`); a resolution
    that touches a protected path is refused, and the merge commit stays.
    """
    if worktrees.run_checkout(project_root, run_state) is None:
        return Landing(run_state.run, None, None, None, merged=False)
    path, run_range = _worktree_and_range(project_root, run_state)
    _refuse_first(
        lambda: _missing_worktree_reason(project_root, path, run_state),
        lambda: _wrong_checkout_reason(path, run_state),
        lambda: _merge_in_progress_reason(path),
        lambda: _uncommitted_reason(path, "run `ccpr runs land` again"),
    )
    _refuse_protected(project_root, path, run_state, run_range)

    landing = Landing(run_state.run, str(path), worktrees.run_branch(run_state), _integration(run_range), merged=False)
    if not _moved_in_code(project_root, run_range):
        return landing
    _merge_integration(path, run_state, run_range, landing)
    _refuse_protected(project_root, path, run_state, run_range)
    return dataclasses.replace(landing, merged=True, merge_commit=gitops.run(path, ["rev-parse", "HEAD"]))


def _merge_integration(path, run_state, run_range, landing):
    """`git merge --no-ff` of the integration branch in the worktree; `LandingConflictError` leaves it open."""
    integration = landing.integration_branch
    message = f"Merge branch '{integration}' into {worktrees.run_branch(run_state)}"
    merge = gitops.run_git(
        ["git", "-C", str(path), "merge", "--no-ff", "-m", message, run_range.base], capture_output=True, text=True
    )
    if merge.returncode == 0:
        return
    conflicts = worktrees.conflicting_paths(path)
    if not conflicts:
        raise LandingError(
            f"merging {integration} into {worktrees.run_branch(run_state)} failed in {path}: "
            f"{gitops.first_stderr_line(merge.stderr.strip())}"
        )
    quoted = _quoted(path)
    raise LandingConflictError(
        f"merging {integration} into {worktrees.run_branch(run_state)} conflicts in {worktrees.list_paths(conflicts)} -- the "
        f"merge is left open in {path}: resolve the files there, then `git -C {quoted} add <files>` and "
        f"`git -C {quoted} commit --no-edit`, and run `ccpr runs land` again (`git -C {quoted} merge --abort` "
        "gives it up)",
        dataclasses.replace(landing, conflicts=conflicts),
    )


def _refuse_first(*checks):
    """Run each check, a callable returning a reason or `None`, until one refuses."""
    for check in checks:
        reason = check()
        if reason:
            raise LandingError(reason)


def _refuse_protected(project_root, path, run_state, run_range):
    reason = _protected_reason(path, run_state, _protected_changes(project_root, run_range))
    if reason:
        raise LandingError(reason)


# -- the `landed` criterion ---------------------------------------------------------------------------------------


def worktree_not_ready_reason(project_root, run_state, then):
    """Why the run's worktree cannot be merged from yet, or `None`: its directory is missing, it has another
    branch checked out than the run's, a merge is in progress there, or it has uncommitted changes (agent memory
    excepted). `then` ends the uncommitted-changes message: what to do once they are dealt with.
    """
    path = worktrees.run_worktree_path(project_root, run_state.run)
    return (
        _missing_worktree_reason(project_root, path, run_state)
        or _wrong_checkout_reason(path, run_state)
        or _merge_in_progress_reason(path)
        or _uncommitted_reason(path, then)
    )


def not_landed_reason(project_root, run_state, ignore_paths=()):
    """Why the run is not landed, with the way out, or `None` when it is: it has no worktree (nothing to land)
    or it has a determinable range, its worktree directory with the run branch checked out, no merge in progress and no uncommitted
    changes there (agent memory excepted), the integration branch has no change outside `.ccpr-state/` and
    `ignore_paths` (glob pathspecs, the paths a phase commits on the integration branch itself) that the run
    branch lacks and the branch diff holds no protected path.
    Raises on a git failure, which is no answer.
    """
    if worktrees.run_checkout(project_root, run_state) is None:
        return None
    try:
        path, run_range = _worktree_and_range(project_root, run_state)
    except LandingError as exc:
        return str(exc)
    integration = _integration(run_range)
    not_ready = worktree_not_ready_reason(project_root, run_state, "run the gate again")
    if not_ready:
        return not_ready
    if _moved_in_code(project_root, run_range, (*OUTPUTS_OF_OTHER_RUNS, *ignore_paths)):
        then = (
            "the holistic review again (`holistic-review/review`), then the gate again"
            if run_state.sprint_worktree
            else "the gate again"
        )
        return (
            f"the integration branch {integration} has changes the run branch {worktrees.run_branch(run_state)} "
            f"lacks -- run `ccpr runs land`, then {then}"
        )
    return _protected_reason(path, run_state, _protected_changes(project_root, run_range))


# -- close: merge into the integration branch, then clean up -------------------------------------------------------


def merge_run_branch(project_root, run_state):
    """Merge the run's branch (`run/<run id>`, or `sprint/<name>` for a sprint in its worktree) into the integration
    branch in the main checkout with a merge commit; returns `(integration branch, merge commit)`, the commit `None`
    when the branch is already in it. On a failure a merge in progress is aborted and `RunMergeError` says what and
    how to go on; the run stays open.
    """
    run_range = worktrees.review_range(project_root, run_state)
    integration = _integration(run_range)
    if gitops.is_ancestor(project_root, run_range.head, run_range.base):
        return integration, None
    branch = worktrees.run_branch(run_state)
    lines = [f"Merge branch '{branch}' into {integration}", "", f"run: {run_state.run}"]
    if run_state.sprint_worktree:
        lines.append(f"sprint: {run_state.sprint}")
    if run_state.work_item is not None:
        lines.append(f"work-item: {run_state.work_item}")
    try:
        gitops.merge_no_ff(project_root, branch, "\n".join(lines))
    except gitops.GitError as exc:
        raise RunMergeError(_merge_failure_message(project_root, run_state, integration, exc)) from exc
    return integration, gitops.rev_parse_head(project_root)


def _merge_failure_message(project_root, run_state, integration, error):
    conflicts = worktrees.conflicting_paths(project_root)
    cause = f"conflicts in {worktrees.list_paths(conflicts)}" if conflicts else str(error)
    aborted = _abort_merge(project_root)
    again = "decide again" if run_state.sprint_worktree else "`ccpr gate` again"
    way_out = (
        f"run `ccpr runs land` (it merges the integration branch into the run branch), then {again}"
        if conflicts
        else f"fix the cause, then {'' if run_state.sprint_worktree else 'run '}{again}"
    )
    return (
        f"run {run_state.run} stays open: merging {worktrees.run_branch(run_state)} into {integration} failed: "
        f"{cause}; {aborted} -- {way_out}"
    )


def _abort_merge(project_root):
    """What became of a merge that failed in the main checkout, as a clause for the message."""
    gitops.run_git(["git", "-C", str(project_root), "merge", "--abort"], capture_output=True, text=True)
    if _merge_in_progress(project_root):
        return "the merge could not be aborted, a human must finish or abort it with `git merge --abort`"
    return "nothing was merged"


def remove_worktree(project_root, run_state):
    """Remove the run's worktree with `git worktree remove`, without force, so one with uncommitted or
    untracked files stays. Returns `[{"what", "how"}]` for what is left, empty when it is gone.
    """
    path = worktrees.run_worktree_path(project_root, run_state.run)
    old_path = worktrees.legacy_worktrees_dir(project_root) / run_state.run
    if worktrees.legacy_location_reason(project_root, run_state.run) is not None:
        how = (
            f"look at what is in it, then `git -C {_quoted(project_root)} worktree remove --force {_quoted(old_path)}`"
        )
        return [{"what": f"the worktree {old_path}", "how": how}]
    try:
        gitops.run(project_root, ["worktree", "remove", str(path)])
    except gitops.GitError:
        how = f"look at what is in it, then `git -C {_quoted(project_root)} worktree remove --force {_quoted(path)}`"
        return [{"what": f"the worktree {path}", "how": how}]
    return []


def delete_branch(project_root, run_state, merge_commit):
    """`git branch -d` of the run branch, which deletes only a merged one. Returns `[{"what", "how"}]` for
    what is left, empty when the branch is gone.
    """
    branch = worktrees.run_branch(run_state)
    try:
        gitops.run(project_root, ["branch", "-d", branch])
    except gitops.GitError:
        recorded = f" (its merge is {merge_commit})" if merge_commit else ""
        how = f"`git -C {_quoted(project_root)} branch -D {branch}`, once the worktree is gone{recorded}"
        return [{"what": f"branch {branch}", "how": how}]
    return []


def delete_remote_branch_command(project_root, branch):
    """The command that deletes the upstream of the local `branch` on its remote, or `None` when the branch has
    none. Read before the local branch goes: deleting it drops the setting that names the upstream.
    """
    upstream = gitops.upstream_of(project_root, branch)
    if upstream is None:
        return None
    remote, remote_branch = upstream
    return f"git push {shlex.quote(remote)} --delete {shlex.quote(remote_branch)}"


def close_worktree(project_root, run_state, integration, merge_commit):
    """After the run is closed: remove its worktree, then delete its branch; each failure is named in the
    result and never undoes the merge. The result names the command that deletes the remote branch when the
    run branch had an upstream.
    """
    remote_delete = delete_remote_branch_command(project_root, worktrees.run_branch(run_state))
    worktree_left = remove_worktree(project_root, run_state)
    branch_left = delete_branch(project_root, run_state, merge_commit)
    return RunClosure(
        branch=worktrees.run_branch(run_state),
        worktree=str(worktrees.run_worktree_path(project_root, run_state.run)),
        integration_branch=integration,
        merge_commit=merge_commit,
        worktree_removed=not worktree_left,
        branch_deleted=not branch_left,
        left=[*worktree_left, *branch_left],
        delete_remote_branch=remote_delete,
    )


def delete_branch_command(project_root, branch):
    """The command that deletes the run branch `branch` of an abandoned run, which `abandon_worktree` leaves."""
    return f"git -C {_quoted(project_root)} branch -D {branch}"


def mirror_failure_after_cleanup(project_root, run_state, failure):
    """`failure`, the `WorkItemMirrorError` of a close without a passed definition of done, once the cleanup
    that close owes is done: the run is closed and only the tracker mirror failed, so a run in a worktree still
    has its worktree removed (`abandon_worktree`) and the returned error names what was removed, left and kept.
    A run without a worktree gets `failure` back unchanged.
    """
    if worktrees.run_branch(run_state) is None:
        return failure
    told = str(failure).rstrip(".")
    try:
        closure = closure_lines(abandon_worktree(project_root, run_state))
    except Exception as exc:  # the mirror error and "the run is closed" must not be lost behind a cleanup error
        return runs.WorkItemMirrorError(f"{told}. Cleaning up its worktree failed too: {exc}")
    return runs.WorkItemMirrorError(f"{told}. Its branch and worktree: {'; '.join(closure)}")


def abandon_worktree(project_root, run_state):
    """After a run is closed without a passed definition of done (abandoned, aborted, ended by an outcome):
    remove its worktree without force; the branch always stays. Returns the `RunClosure` as data, with
    `branch_kept` and `delete_branch`, the command that deletes the branch, which `closure_lines` prints, and
    the command that deletes its upstream when it has one.
    """
    branch = worktrees.run_branch(run_state)
    remote_delete = delete_remote_branch_command(project_root, branch)
    left = remove_worktree(project_root, run_state)
    closure = RunClosure(
        branch=branch,
        worktree=str(worktrees.run_worktree_path(project_root, run_state.run)),
        worktree_removed=not left,
        left=left,
        delete_remote_branch=remote_delete,
    )
    return {
        **closure.to_dict(),
        "branch_kept": True,
        "delete_branch": delete_branch_command(project_root, closure.branch),
    }
