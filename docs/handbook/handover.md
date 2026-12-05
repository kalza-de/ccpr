# Handing a run over to another clone

A run that builds in its own worktree (`worktree: true` in its recipe, for
example [change](recipes/change.md) and [bugfix](recipes/bugfix.md)) can be
continued in another clone of the same repository, by you on another machine
or by a colleague. The run file and the inbox are committed on the integration
branch, the built work is on the branch `run/<run id>`; a handover moves both
with plain git and then makes the worktree in the other clone with
[`ccpr runs take-over`](commands.md#ccpr-runs-take-over).

**ccpr never pushes or fetches.** Every transfer below is a git command you
run yourself, so you stay in charge of the remote.

## Only at a step boundary

Hand a run over only when no step is half done: the last `ccpr step done`,
`ccpr gate` or `ccpr decide` has finished, and every commit of the agents is on
`run/<run id>`. Work that is not committed does not travel, and ccpr does not
check for it. The giving side's session must have stopped, because both clones
commit run state on the integration branch, and two clones that work on one run
collide there.

## The giving side

1. Finish the step. In the worktree (`.ccpr-worktrees/<run id>`) commit what is
   left, with `git status` clean.
2. Push the integration branch, which carries the run file, and the run
   branch, with its upstream set: `git push -u origin main run/<run id>`
   (adjust the remote and the branch names to your project).
3. End the session that works on the run, then remove the worktree with
   `git worktree remove .ccpr-worktrees/<run id>` (no `--force`: git refuses
   one with uncommitted work, which is the point).

The giving clone keeps the local branch `run/<run id>` and the open run file
until it pulls the closed run. Nothing removes them for you.

## The receiving side

1. Bring both branches in: `git pull` on the integration branch, and
   `git fetch` (or `git fetch origin run/<run id>`) for the run branch. It is
   enough for the remote-tracking branch `origin/run/<run id>` to exist.
2. `ccpr status`. Until the worktree exists, the line `review range: cannot be
   determined -- ...` says that the run branch exists only as
   `origin/run/<run id>` and names `ccpr runs take-over <run id>` as the way
   on. Without any remote-tracking branch the way out stays the `git reflog`
   restore.
3. `ccpr runs take-over <run id>`. It:
   - makes `.ccpr-worktrees/<run id>` on `run/<run id>`: on the local branch if
     there is one, else on a new local branch that tracks the remote-tracking
     branch;
   - runs `commands.setup` in a new worktree (and warns, as `runs start` does,
     when there is none), so ignored files such as a virtual environment exist;
   - binds the session when `CCPR_SESSION_ID` is set, like `runs select`;
   - sets the work item `in-progress` and assigns it to your tracker login
     (with the files provider there are no logins: the output says so).

   It writes no run state and makes no commit. A refusal changes nothing; a
   failing setup or an interrupt removes the worktree and only the branch
   take-over made.
4. `ccpr status` now shows the review range `main..run/<run id>`; carry on
   with `ccpr next`.

When the local `run/<run id>` and its remote-tracking branch differ, take-over
refuses and names the git command for the case (behind: move the local branch
forward; ahead: push it first; diverged: merge or reset by hand). The full list
of refusals is under [`ccpr runs take-over`](commands.md#ccpr-runs-take-over).

## Who owns the run

The run file records no owner, because logins stay out of committed state. The
owner is the assignee of the work item in the tracker, which take-over sets to
you. When you run `ccpr status` for an open run whose item is assigned to
someone else, it adds a warning that names the assignee and
`ccpr runs take-over <run id>` (`ownership_warning` inside `work_item` in
`--json`). There is no warning when your login is unknown, with the files
provider, for an unassigned item or when the tracker cannot be reached. The
session-start hook makes no tracker call and does not warn. The warning is
only a hint: nothing stops a second clone from working on the run.

## After landing: the remote branch

Landing deletes the local branch `run/<run id>` and leaves the remote one. When
the branch has an upstream, the output of the close (also of
[`ccpr runs abandon`](commands.md#ccpr-runs-abandon)) names the command that
removes it, with the real remote and branch name:

```
kept the remote branch of run/<run id> -- delete it with `git push origin --delete run/<run id>`
```

`--json` carries it as `delete_remote_branch` in `worktree_close`. ccpr does
not run it. The giving clone still has its own `run/<run id>`; delete it there
after pulling the closed run (`git branch -d run/<run id>`).
