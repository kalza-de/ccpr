# Interrupting and ending a run

What happens when a ccpr command is interrupted or fails, how a run ends, and
what the sprint runner leaves behind when it stops. Written for the person
who runs ccpr in a project.

- Command syntax, flags, exit codes, who may run what: [commands](commands.md).
- Where the files live and how they are protected: [storage](storage.md).

## 1. The model

ccpr is built so that an interruption normally leaves nothing to clean up.

- **Every write to run files, work items, milestones, sprints and the inbox
  commits its own files at once**, and only those files. Anything else you
  staged or changed stays as it was. `ccpr config write` never commits.
  Subjects look like `chore(ccpr): <run id> <event>` and
  `chore(ccpr): item <id> set`; see [storage](storage.md).
- **One exception to "only state files".** `ccpr step done` and a passing
  `ccpr gate` first commit the output documents the step or phase declares
  (`docs(ccpr): <run id> <step> outputs` or `<phase> outputs`), by explicit
  path, then the run file.
- **`HEAD` is the reference, not a lock.** The engine compares a run file's
  frontmatter with the frontmatter at `HEAD`. Edits to the Markdown body do
  not count. A run file is therefore never "dirty" between two commands. If it
  differs, was never committed, or the last commit that touched it does not
  carry the engine's subject (`chore(ccpr): <run id> <event>`), the file is
  still accepted, but every read warns. The next writing command commits the
  whole file, so after that only the git history records a hand edit.
- **A failed or interrupted commit undoes itself.** The previous content is
  written back and the paths leave the index. "Nothing happened" is the normal
  outcome of Ctrl-C or a rejected commit.
- **ccpr never pushes** and never skips your commit hooks (no `--no-verify`).
- **A writing command refuses while git is busy** (merge, rebase, cherry-pick,
  revert, `am`, `index.lock`, unmerged paths) **or while an `item/<id>` branch
  is checked out** in the project directory, and changes nothing. Every command not on
  the not-guarded list in [commands](commands.md) is guarded.
- **A hard kill is the case the model cannot clean up.** It leaves a run file
  that differs from `HEAD`, or a new file never committed. The engine does not
  guess whether an interrupted command or a hand edit caused it; it warns on
  every read and the next writing command commits the file as it is
  (section 2.1).
- **Version mismatch.** A run records the ccpr version it started under. If
  the installed ccpr is older, or the run's recipe or phase is gone from it,
  commands that advance the run refuse with exit 4 (2.3).

**Who runs a repair.** Inside Claude Code, the deny rule on
`.ccpr-state/runs/**` can refuse a repair that writes a run file; run it with
the `!` prefix, for example
`! git checkout -- .ccpr-state/runs/bugfix-3f2a.md`; see
[storage](storage.md#protection). In a normal terminal no prefix is needed.

## 2. What happens in which situation

A run id looks like `bugfix-3f2a`; its file is `.ccpr-state/runs/bugfix-3f2a.md`.

### 2.1 Interrupted or failed writes

| Situation | What you see | What to do |
| --- | --- | --- |
| **Ctrl-C or an exception during a write** | A `KeyboardInterrupt` or `ccpr <cmd>: error: ...`. Previous content is back; a new run file `runs start` had not committed is deleted. `ccpr gate` evaluates before it writes, so an interrupt there writes nothing. | Nothing to clean up. Repeat the command. (The exit code after Ctrl-C is Python's default, not set by ccpr, except for `sprint run`.) |
| **Hard kill between writing and committing a run file** | Every command reading this run warns and carries on: `run file .ccpr-state/runs/<id>.md differs from the last commit; the next ccpr command commits it as it is`. | `git diff -- <file>` to look. `git checkout -- <file>` drops the change; otherwise the next writing command commits it. Or abandon the run (3.4). |
| **Hard kill during `runs start`, before the run commit** | Reads warn `run file ... is not committed; the next ccpr command commits it as it is`. The file is complete or missing, never partial. | Carry on (the next writing command commits it), `rm <file>` and start again, or `ccpr runs abandon <id> --reason <why>` (removes it without a commit). |
| **Kill between the outputs commit and the run commit** (`step done`, passing gate) | Documents are committed, the step or pass is not recorded. No error. | Repeat the command; the engine now records it. With a `fresh_head` gate the outputs commit counts as a change after the review, so the repeated gate needs a new review. |
| **Failed commit** (hook rejects, disk full) | `ccpr ...: error:` with git's first line and "to see git's full output, repeat the commit in a terminal"; content restored, nothing staged. | Fix the cause, repeat. |
| **Failed commit because of `index.lock`** | `git index is locked: <path>. If no git process is running, the human deletes it`. | Make sure no git process runs, then `rm .git/index.lock`. ccpr never removes a lock. |
| **Failed commit and the index could not be reset** | `... the index could not be put back (...) -- the human runs git reset -- <paths>` | Run that `git reset`. Files on disk keep their state. Repeat. |
| **Kill during `init`, `config write`, `item ...`, `milestone add`, `milestone release`** | Files are replaced atomically, so none is half-written, but a written, uncommitted file can remain. | Check `git status`. Repeat the command. Specifics: `init` can leave `.gitkeep` files, `.ccpr-state/.gitignore` and `.ccpr-state/inbox/incoming/.gitignore` untracked (a second run does not commit them; commit them yourself; an empty `.ccpr-state/.gitignore` must be deleted and `init` run again, it needs `*.lock` and `*.tmp`). `config write` may leave the new config without the credentials entry; `ccpr config show` says whether one exists, and you commit `ccpr.config.yml` yourself. A new item file stays untracked until you commit it or a later write to it commits it. |
| **Left-over temp files** `.<name>.<pid>.<uuid>.tmp` | Ignored inside `.ccpr-state/` (`*.tmp`, `*.lock`). Elsewhere they show in `git status`. | Safe to delete. |

### 2.2 git is busy, or the wrong branch is checked out

| Situation | What you see | What to do |
| --- | --- | --- |
| Merge, rebase, cherry-pick, revert or `am` in progress | `a merge is in progress in <dir> -- finish it (...) or abort it (...) first; ccpr writes nothing until then` | Finish or abort it, repeat. Read-only commands work meanwhile. |
| Unmerged paths without an operation marker (after `git stash pop`) | `unresolved conflicts in <files> -- ...` | Resolve, `git add`, repeat. |
| Conflict markers in a run file | `resolve the merge conflict in <path>` from every command naming the run | Resolve the file, keeping the frontmatter of the branch whose run is further along. `git add`, finish the merge. |
| Conflict in `milestones.yml`, `sprints.yml` or an inbox entry | Ordinary git conflict. | YAML files: keep the entries of both lists. Inbox entries with the same fingerprint: keep one file, set `occurrences` to the sum. |
| Writing command with an `item/<id>` branch checked out (or `--project <worktree>`) | `branch item/<id> is checked out in <dir> -- ccpr commits its state on the checked-out branch, so run ccpr in the main checkout, never in an item's worktree` | Check out the integration branch in the main checkout, or run ccpr from there. |

### 2.3 The installed ccpr cannot continue the run

`ccpr status` shows a `ccpr versions:` line (installed, project pin, version the
run started under). `step done`, `outcome`, `gate`, `gate-manual`, `decide`,
`runs bind`, `sprint start` and `sprint run` refuse with exit 4 and write
nothing in two cases.

The installed ccpr is older than the version the run started under:

```
run '<id>' needs ccpr >= <run-version>, installed is <installed>; a human ends it with `ccpr runs abandon <id> --reason <why>`
```

- **Continue:** upgrade ccpr with `uv tool upgrade ccpr` (or install the newer
  tag, if you installed a concrete tag; see
  [Updating ccpr](commands.md#updating-ccpr)). Nothing in the run changes.
- **Give up:** abandon, then `ccpr runs start <recipe> --work-item <id>
  --at-phase <phase> --reason <why>` (also `--iteration` for a
  `repeat: per-sprint` phase).

The recipe or the current phase is gone from the installed ccpr (`next` and
the commands above refuse; `status` shows it):

- The message names `ccpr runs abandon` plus a restart with `--at-phase`. If
  the recipe is gone, pick an existing one.

A newer ccpr never refuses a run. A closed run is never refused. A run file
written before `ccpr_version` existed (legacy field `ccpr_ref`) skips the
version check but not the recipe and phase check.

### 2.4 Tracker and work-item gaps

The run file is committed before the tracker is updated, so a kill in between
leaves a run and a work item that disagree. The run is authoritative.

| Situation | What you see | What to do |
| --- | --- | --- |
| **Kill during the start update** (`runs start`, `runs bind`) | The run is open and committed. If the item is still `open` or `ready`, `ccpr status` says: `work item <id> is open, not in-progress -- the start may have been interrupted before the tracker was updated; fix it with ccpr item set <id> --state in-progress`. No hint for other states or an item held by someone else. A kill after the state update but before the assignee update leaves the item `in-progress` and unassigned, and `status` shows nothing. A tracker error gives `run ... was created, but marking work item ... in-progress and assigning it to you failed` (`runs start`) or `was updated, but marking work item ...` (`runs bind`) with the repair. | `ccpr item set <id> --state in-progress` (main session or a human terminal; subagents are asked not to set it). Do not start a second run for the item; the same command also sets the assignee when the tracker knows your login. |
| **Kill between the close commit and the tracker update** (gate close, `end:`/`handoff:` outcome, `decide ... abort`, `runs abandon`) | The run says `status: closed`; the item keeps its old state. `status` shows no hint for a closed run. The close commit body records the intention as `work-item: <id>` and `mirror: done` or `open`. | `git log -1 --format=%B -- .ccpr-state/runs/<id>.md`, then `ccpr item set <id> --state done` (main session or human) or `--state open`. |
| **`decide ... pass-with-conditions --item` fails after recording** | Message (class name is not printed): `pass-with-conditions ... was recorded ..., but closing the run failed`. The decision is recorded and the linked items are untouched. | Retry with an ordinary `ccpr gate`; link the items again with `--item <id>` if a new gate decision opens. After a hard kill in this window no rule covers it: look at the run file and the tracker first. |

### 2.5 Other commands

| Situation | What you see | What to do |
| --- | --- | --- |
| **Kill during `sprint start`** | Up to three steps in this order: the sprint in `sprints.yml` (a commit with `files`), the worktree `<project>.worktrees/<run id>` on the new branch `sprint/<name>`, then the run file commit on the base branch. A kill after the first leaves a sprint no run holds; a kill after the second leaves the worktree and branch without a recorded sprint; a kill before the first leaves `sprints.yml` modified. | Remove a leftover worktree (`git worktree remove --force <path>`) and its `sprint/<name>` branch (`git branch -D`), and run `sprint start` again; it creates the next sprint, one number is skipped (harmless). A modified `sprints.yml` is committed by the next sprint write. Remove an unwanted sprint from `sprints.yml` by hand before the next start; with the tracker provider delete it in the tracker. |
| **Kill during `inbox ingest`** | The entry is written before the incoming file is removed. `ccpr inbox` shows `N incoming, not yet ingested -- run ccpr inbox ingest`. | Run `ccpr inbox ingest` again. It converges to one entry per finding and commits what is uncommitted under `entries/` and `rejected/`. `occurrences` may be one too high. |
| **Kill during `inbox resolve`** | Like any write; after a hard kill the entry file differs from `HEAD`. Entries have no tamper check. | `git status`; if the entry shows the new status, commit it, else repeat. A resolved entry is final. |

### 2.6 A session binding points at a run file that is gone

A pull, branch switch, stash or clean can hide the run file a session was bound
to. That is not an error; the session reads as unbound.

- One run open: commands select it for that call without binding again, so the
  binding survives if the file returns.
- Several open: `multiple open runs (...) -- pass --run <id> to disambiguate`.
  The orchestrator asks which to continue.
- A binding to a closed run is replaced by the next automatic bind or
  `runs select`. A binding to a missing run file stays until `runs select` or
  `runs start`. A colleague's close does not remove your binding.

Use `ccpr runs`, then `ccpr runs select <run-id>` (main session; needs
`CCPR_SESSION_ID`, exported by the session-start hook), or `--run <id>`.

## 3. Ending a run

A run ends in exactly one of the ways below. There is deliberately no
`ccpr runs close`. A session cannot end a run on its own: `decide`
and `runs abandon` are human-only (a permission prompt in the
main session, denied where no prompt can be shown, such as the runner's headless sessions; see
[commands](commands.md)). For `decide`, in auto mode with Claude Code 2.1.294, the
prompt was also observed inside a subagent, and headless `claude -p` sessions refused all cases that were
tried.

### 3.1 The ways a run ends

| Way | Trigger | Recorded result | Work item |
| --- | --- | --- | --- |
| Definition of done passes | `ccpr gate` on the last phase; also `decide <id> pass-with-conditions` on that gate (a run in a worktree is merged first, 3.1.1) | `done` | `done` |
| Phase passes with an ending outcome | `ccpr outcome <name>` (the recipe maps it to `end:<reason>` or `handoff:<recipe>`), then the phase gate passes | `<reason>`, or `handoff` with `handoff: <recipe>` | `end:` back to `open`; `handoff:` unchanged |
| Abort | `ccpr decide <decision-id> abort` (on the sprint branch also closes the run on the base branch, 3.2.3) | `aborted` | back to `open` |
| Abandon | `ccpr runs abandon <run-id> --reason <text>` (on the sprint branch also closes the run on the base branch, 3.2.3; a run in a worktree loses its worktree and keeps its branch, 3.1.1) | `abandoned`; a run file that does not load is deleted instead (3.4) | back to `open` (not for a deleted file) |

- Result and handoff are recorded in the close commit body (`recipe:`,
  `result:`, `handoff:`, `work-item:`, `mirror:`), not in the run file, which
  only gets `status: closed`. `ccpr gate` prints `run closed: <result>`, with
  `(handoff: <recipe>)` appended for a handoff.
- An ending outcome closes the run only once the phase's exit criteria pass.
  `pass-with-conditions` on such a phase is refused; use `abort` or `retry`.
- A **handoff only recommends** the follow-up recipe; nothing starts it. The
  item stays `in-progress`. Start the follow-up with
  `ccpr runs start <recipe> --work-item <id>`. No shipped recipe uses
  handoff; this applies to a project's own recipes.

### 3.1.1 A run in a worktree

- A passed definition of done merges `run/<run id>` into the integration branch before the close commit, then removes
  the worktree and deletes the branch. A merge that fails leaves the run open and the merge aborted. A worktree or
  branch that cannot be removed stays and is named; the merge is never undone. Details and the output:
  [commands](commands.md#closing-a-run-in-a-worktree).
- `ccpr runs abandon` removes the worktree unless it holds uncommitted work and always keeps `run/<run id>`; the output
  names the branch and the command that deletes it.
- `ccpr decide ... abort` and an ending outcome (`end:`, `handoff:`) close a run in a worktree like `ccpr runs
  abandon`: the worktree is removed unless it holds uncommitted work, `run/<run id>` is kept and the output names the
  command that deletes it.

### 3.2 When abort is offered

`abort` is an option of a gate decision only. It opens after the third failed
gate attempt in a row (`retry`, `pass-with-conditions`, `abort`). A
`repeat: per-sprint` phase opens a different decision after its gate passes
(`next-iteration`, `phase-complete`, and `discard-sprint` while the run has a sprint). Deciding it merges the sprint branch into the base branch, or with `discard-sprint` throws the sprint away (below). To end a run that cannot go on, was
started with the wrong recipe, or has a broken file, use `runs abandon`.

### 3.2.1 The sprint's end: the merge in `decide`

`ccpr decide <id> next-iteration|phase-complete` for a sprint in its worktree
(`sprint_worktree`) refuses first, writing nothing, if the main checkout is not on the base branch
(`sprint_base`), is dirty or in the middle of a git operation, or the sprint worktree is missing, has another
branch checked out, has a merge in progress or has uncommitted changes; each message ends with what deciding
merges. Otherwise it merges `sprint/<name>` into the base branch with `--no-ff` from the main checkout, which
stays on the base branch, records the decision there, then removes the sprint worktree without `--force` and deletes
the merged branch with `git branch -d`. A merge that conflicts is aborted, nothing is recorded, and the error names
`ccpr runs land` (it merges the base branch into the sprint branch in the sprint worktree) and deciding again. If
recording the decision fails after the merge, the merge stays, the command exits `1` and deciding again goes on
from it. A worktree or branch that could not be removed is named in the output, with the command that removes it
by hand; the merge and the decision stay.

For a sprint that recorded its base (`sprint_base`) but no `sprint_worktree` (its branch is checked out in the main
checkout), `decide` refuses first, writing nothing, if the checkout is not on
the sprint branch (on another branch or a detached HEAD; the message gives
`git checkout sprint/<name>`, then decide again), is dirty (uncommitted agent memory under `.claude/agent-memory/` counts here, and the message names the files), git is busy, or the base branch is not merged into the
sprint branch (`git merge --no-ff refs/heads/<base>`; `close-stories` does that, and the
`sprint-branch` gate criterion fails until it is done). Merging the base into the
sprint branch brings any change the base has made to `.ccpr-custom/` or
`ccpr.config.yml` into the sprint, and the default `unchanged` gate criterion,
which compares those paths with the phase start (the sprint phase's `may_change`
names `.claude/rules/**`, which exempts only the constitution), then reports them as changed. Otherwise it records the
decision (a commit on the sprint branch), checks out the base and merges
`sprint/<name>` into it with `--no-ff`; the sprint branch stays. If the checkout
or the merge fails after the decision was recorded, the command exits `1` and
says which branch is checked out and what to run by hand
(`git checkout <base>`, `git merge --no-ff sprint/<name>`, after a
`git merge --abort` if a merge is in progress); nothing is undone, and the
decision stays recorded.

### 3.2.2 Discarding a sprint: `discard-sprint`

`ccpr decide <id> discard-sprint` is the third option of the same decision and
is offered only while the run has a sprint. For a sprint in its worktree it merges nothing: it records the
decision on the base branch, starts the iteration again (the sprint's steps and its gate go with it) so you can
start a new sprint, removes the sprint worktree without `--force` (one with uncommitted work stays and is named)
and keeps `sprint/<name>`; deleting it is your step. With the `files` provider the finished items it lists are
committed on the base branch and keep their state, so you reopen what should be built again; with
`youtrack` they stay `done` in the tracker. For a sprint branch checked out in the main checkout it refuses on the same
conditions as the merge above (wrong checkout, dirty checkout, busy git,
missing base branch), writing nothing, except that the base branch need not be
merged into the sprint branch: nothing is merged. Otherwise it records the
decision in one commit on `sprint/<name>` and checks out the base branch. The
base branch gets no commit, and `sprint/<name>` is kept; deleting it is your
step. If the checkout fails after the record, the command exits `1` with the
branch that is checked out and `git checkout <base>` to finish; nothing is
undone. The run on the base branch is back in the sprint phase without a sprint,
as before `sprint start`, so you can start a new sprint.

The command lists the sprint's items the tracker already reads as `done`. What
that means depends on the work-item provider:

| Provider | The finished items | What to do |
| --- | --- | --- |
| `youtrack` | stay `done` in the tracker, which the branch does not quarantine | clean them up in the tracker |
| `files` | live in `.ccpr-state/workitems/` on the sprint branch and go with it; the base branch shows their state from before the sprint | nothing |

With the `files` provider one trace stays on the base branch: `sprint start`
committed the sprint's entry in `.ccpr-state/sprints.yml` there before the
branch existed. It is not removed; delete the entry by hand if the sprint should
not appear in the list.

### 3.2.3 Abort and abandon on the sprint branch

For a sprint in its worktree the run file on the base branch records the sprint, so `ccpr decide <id> abort` of
a three-failure gate decision and `ccpr runs abandon` close the run there as for any other
run, and the sprint worktree is removed without `--force` like the worktree of a run (one with uncommitted work
stays and is named); `sprint/<name>` is kept and deleting it is your step. What follows is the old layout, a
sprint branch checked out in the main checkout.

During such a sprint the run file on `sprint/<name>` records the sprint and its base
branch; on the base branch it is still the copy from before the sprint, open
and without a sprint. So a close on the sprint branch alone would leave the
base branch showing the run open. `ccpr decide <id> abort` of a three-failure
gate decision and `ccpr runs abandon`, taken on the sprint branch of the run,
close it on both:

1. Before anything is written they refuse, as `discard-sprint` does, while the
   checkout is dirty (also the agent memory), git is busy or the base branch is
   missing; the base need not be merged into the sprint branch. The message
   names the reason and the way out: commit or stash, finish or abort the git
   operation, or recreate the base branch where the sprint started
   (`git branch <base> <commit>`, the commit is in the message: the parent of
   the commit that recorded the sprint, or, when the sprint branch no longer
   shows that commit, the `branch: Created from HEAD` line of the sprint branch's own
   reflog, `git reflog show sprint/<name>`, the line `sprint start` writes; a sprint branch
   recreated by hand can carry the same line with another commit, so check the sha). If
   ccpr could not read that line, the message names the reflog and the line, and
   you pick its sha yourself; it ends with a pointer to this section for the case
   that the line is gone. If the entry has expired, find the pre-sprint commit
   another way, for example `git reflog --all` or the `Deleted branch <base> (was
   <sha>)` output of the branch deletion. The run stays
   open until the obstacle is gone; then run the same command again.
2. The run is closed on `sprint/<name>` as before (same commit, same result),
   but the tracker is not touched yet.
3. The base branch is checked out and its copy of the run file is closed in
   one more commit with the same result, again without a tracker update.
   `sprint/<name>` is kept, and deleting it is your step.
4. If the base branch's copy is already closed or missing, nothing is
   committed there and the output says so; that is not an error.
5. Last, on the base branch, the work item is set back to `open` once (an item
   that is `in-progress`, as in 3.4). With the `files` provider the base branch
   gets two commits, the run close and the item state; with `youtrack` nothing
   is committed for the item. Step 5 runs whether step 3 closed the copy or
   skipped it. A tracker error is raised at the very end, after both closes
   (3.3).

`ccpr runs abandon` on the base branch (or any other branch) while a
`sprint/*` branch still shows the run as open closes the run there as usual,
switches nothing, and names those branches in its output (text and `--json`,
`sprint_branches_open`): the run still looks open on them and they can be
deleted. If the sprint branches cannot be read, the abandon stands (exit 0) and
the output says so with the reason (`--json`: `sprint_branches_error`); check
the branches by hand. A run file that does not load is deleted as before, with
no branch handling.

### 3.3 Interruption of the close itself

If the close commit fails, the previous file is back and the run stays open, so
`gate` or `decide` can be repeated. After the commit, session bindings are
removed (best effort) and the tracker is updated. A tracker error at this point
leaves the run closed and prints the repair (section 2.4).

For a sprint branch checked out in the main checkout (the old layout) the close has two commits on the sprint branch and the base branch, and then the item reset (3.2.3).
If the checkout of the base branch or the second close fails after the first
commit (or the process is killed between them), the run is closed on
`sprint/<name>` and still open on the base branch, and the work item is not
reset yet; nothing is undone. The error says what is done, which branch is
checked out now and the way out: `git checkout <base>`, then
`ccpr runs abandon <run> --reason <why>` on the base branch, which also resets
the item. If the base branch's copy is already closed, run
`ccpr item set <id> --state open` instead (only if the item is still
`in-progress`). If the base branch's copy does not load, the error says so and
names three steps: `git checkout <base>`, `ccpr runs abandon <run> --reason
<why>` (it removes the broken copy but does not reset the item), then
`ccpr item set <id> --state open` (only if the item is still `in-progress`).
A tracker error of the reset (with the `files` provider also a failed commit of
the item state) comes after both closes; the error says the run is closed on both
branches and the base branch is checked out, and names
`ccpr item set <id> --state open`. The close commit on the base branch
carries `mirror: open`, although the reset runs only afterwards, so the repair
in section 2.4 shows it after a kill between the two. If the base branch's copy
is closed or missing, the only close commit, the one on `sprint/<name>`, carries
`mirror: open` instead; otherwise the sprint-branch commit carries no `mirror:`
line. If git fails while reading the base branch's copy, the error is raised
before anything is written. A run without a work item records none.

### 3.4 `ccpr runs abandon` and the item reset

- `--reason` is required and recorded in the commit. It never picks a run for
  you and ignores `--run`.
- **Run file loads and is open:** closed like an
  abort in one commit (`chore(ccpr): <run> abandon`); on the sprint branch of
  the run also on the base branch (3.2.3). The work item is reset
  as described below. The provider is resolved and health-checked before
  anything is written: for an open run that has a work item, a
  missing `work_items` config or a tracker that is down refuses the abandon
  and changes nothing.
- **Already closed:** refused.
- **File does not load** (old format, schema error, conflict markers): the file is deleted
  (in a commit with the reason if it was committed, otherwise simply removed;
  bindings go too). The tracker is not touched. If the text still shows a
  `work_item:`, a notice names the item and the
  `ccpr item set <id> --state open` to run by hand if it is still
  `in-progress` for this run. `HEAD` keeps the history.
- **Item reset (abandon, abort, `end:` alike):** an `in-progress` item goes back
  to `open`, whoever is assigned and whatever other runs reference it. The
  assignee stays. An item in any other state is left alone.

### 3.5 What remains after a run ends

- The run file stays in `.ccpr-state/runs/` with `status: closed`, and in git
  history. Only a file that abandon had to delete is kept by history alone.
- `ccpr runs` does not list closed runs. Writers refuse them. A run id is
  never reused.
- `ccpr status --run <id>` still shows a closed run; `ccpr next` refuses it.
- **To work on the same item again, start a new run.** After a passed
  definition of done the item is `done`, and `ccpr runs start <recipe>
  --work-item <id>` refuses `done` and `wont-do` items. Reopen it first:
  `ccpr item set <id> --state open` (main session or human).
  After abort, `end:` or abandon the item is already `open` if
  the reset ran. Neither the reset nor `item set --state open` clears the
  assignee; the new run assigns the item to the person who starts it.

### 3.6 What a close writes into the work item body

After the item's state is set, a close writes into the body of the bound work item; a run without a work item
writes nothing, and neither does a `handoff:` outcome.

- A definition of done that passes (`ccpr gate`) ticks every open acceptance box: a line whose first non-blank characters
  are `- [ ]` or `* [ ]` becomes `- [x]` or `* [x]`, and no other character of the body changes. The match is line based, so it ticks such lines in every section and
  inside code fences.
- It then appends the close note as `ccpr item note` does (`- <today>: <text>`, under a new `## Notes` heading when the
  last heading is a managed section): `Closed by run <run id>: definition of done passed; review report
  .ccpr-docs/reviews/<run id>-review.md.` The review report clause is left out when that file does not exist in the project.
- The item is read again before that write, as `ccpr item note` does, up to three attempts: if its body changed in the
  meantime, the ticking and the note are built from the fresh text, so a concurrent edit stays, and a box added
  concurrently is ticked as well. A change that lands after the last read and before the write can still be lost.
- `decide ... pass-with-conditions` on the definition of done sets the item `done` but ticks no box; its note reads
  `Closed by run <run id>: pass-with-conditions; items <ids>.`
- Abort, abandon and an `end:` outcome tick no box and append `Run <run id> ended: <result>.`, whether or not the item was
  `in-progress`. Only a passed definition of done ticks boxes.
- If writing the body fails, the run is closed anyway and the error says `closed, but writing the close note into work item`
  and names `ccpr item note <id> '<note>'` to run from the main session or a human terminal; when boxes were due, it
  also says to tick the acceptance boxes by hand: no command ticks them, so edit the body and run
  `ccpr item set <id> --body-file <file>`. When the body changed on every attempt, the error says
  `someone edited the item at the same time` and to run `ccpr item note <id> '<note>'` again; for any other failure it
  says to fix the cause first. With the `files` provider the state and the body are two commits.
- If setting the item's state fails, the run is closed as well and the error says `closed, but updating work item`
  (`closed, but the commit of work item` when the files provider's commit failed). It names, in this order,
  `ccpr item set <id> --state <state>`, then `ccpr item note <id> '<note>'` with the exact close note this close would
  have written, and, only after a passed definition of done, that the acceptance boxes are to be ticked by hand: no
  command ticks them, so edit the body and run `ccpr item set <id> --body-file <file>`. A `pass-with-conditions` whose
  state mirror fails says the same and offers no gate retry, because the run is closed.
- A close of a `files` provider item whose file has a dangling reference (an unknown `parent`, `milestone`, `sprint` or
  `depends_on`) is refused before any write with `the work-item tracker is not reachable/usable: ...`; the run stays
  open until the item file is repaired.

## 4. The sprint runner: interruption and stops

`ccpr sprint run` runs one headless `claude` session per item, one after the
other. A human starts it in a terminal, never a Claude Code session.
The runner keeps no state between calls except one marker while a session
runs. It leaves the item states in the tracker, the branches `item/<id>` and
worktrees `../<project>.worktrees/<id>`, the sprint document, and one log per
session under `<git common dir>/ccpr/runner/<run id>/` (local, never
committed). Before each session (items and the closing session) the runner
writes `session.json` next to the logs: the session's process group (`pid`,
`pgid`), the `item` (`final` for the closing session), the `head_before` it
started from and the `start_branch` the runner started on. For a sprint in its own worktree it also holds `sprint_head_before`, the head of the sprint worktree before the session. The runner removes it once the checks after that session ran
(4.2), also when they stop the run. A run that ends by an interrupt or a kill
leaves it, because those checks did not run.

A new run takes the next pickable item: `ready`, in the sprint, all
dependencies `done`. An `open` (parked), `in-progress` or `resolved` item is
not pickable, so a new run never resumes it.

Each session is a `claude -p` call with `--permission-mode acceptEdits` and an
allow-list of Bash commands; a command outside it is denied and becomes a
question in the ticket. How that behaves at runtime (rule matching, hooks in
headless mode, subagents under `acceptEdits`) is not verified live.

A session may also read, and only read, the directories the recipe steps come
from when they lie outside the project (the ccpr data directory,
`recipe_sources` entries) and, for a directory reached through a symlink, the
link path as well as its target. That read access was verified live with
Claude Code 2.1.322 for the installed ccpr data directory, directly and
through a symlink.

Before the first session the runner reads Claude Code's user config file,
`.claude.json` (never writes it). The file is in the directory named by the
environment variable `CLAUDE_CONFIG_DIR` when that is set and not empty, else
in the home directory. If the file is a symlink, the runner reads its target.
Claude Code records the trust under the root of the project's main checkout,
also when the project is started in a subdirectory, and the runner looks it
up there. If Claude Code has not trusted the project,
the sessions ignore the project's allow rules in `.claude/settings.json`, and
the runner prints a warning naming the project root and goes on; start Claude
Code once interactively in the project and accept the trust dialog. If the
file cannot be read or has an unknown format, the runner prints a notice that
the trust could not be checked and goes on. If the file is missing, the notice
also names that way out: start Claude Code once interactively in the project
and accept the trust dialog.

### 4.1 Situations

| Situation | What you see | What to do |
| --- | --- | --- |
| **Ctrl-C, SIGTERM or SIGHUP on the runner** (a closed terminal sends SIGHUP) | The session's process group gets SIGTERM, and SIGKILL once the leader exits or after 5 seconds, so no grandchild survives. The summary prints `stopped: interrupted` and, if a session ran, `interrupted while working on <id>: it is left as the session left it (usually in-progress); a human must look`. Exit `130`. | The marker `session.json` stays, so the next start prints `a previous session ended uncleanly; re-checked <head_before>..HEAD: clean` (or refuses, see the next row) and re-checks. Look at that item, its branch and worktree. Nothing is repaired automatically; a new run leaves the item alone, `sprint next-item` lists it as in progress. An interactive build without an item id parks such leftovers with a question, and `close-stories` shows them. To park it yourself: `ccpr item ask <id> "<question>"` (the item must be in the sprint). |
| **Hard kill of the runner** (SIGKILL, power loss) | No summary, and `session.json` stays (a SIGKILL in the instant between the session's start and the marker write leaves no marker). The session is in its own process group and may keep running. | Restart the runner. If the marker's process group is still alive it refuses (`a session of this run is still running (pid <pid>, item <id>)`); wait for the session or stop it. After a reboot or power loss the recorded group may belong to an unrelated process: check `ps` for the pid, and if no session of this run runs, the marker is stale and may be removed by hand. If the session is gone, the runner first runs the checks that follow a session over `<head_before>..HEAD` (clean checkout on the branch it starts on, no protected paths changed by a non-engine commit, and for an item marker: `done` only with its merge). For a sprint in its own worktree it runs them on the sprint worktree too, over `<sprint_head_before>..HEAD`, and the merge of a `done` item must be in the sprint branch. Clean: it says `a previous session ended uncleanly; re-checked <head_before>..HEAD: clean` (for a sprint in its own worktree with ` (sprint worktree <sprint_head_before>..HEAD)` added), removes the marker and carries on. Otherwise it refuses with the reason (4.2) and the marker stays. The marker records the branch the runner started on (`start_branch`: the sprint branch for a sprint checked out in the main checkout, the base branch for a sprint in its own worktree), and the restart requires the checkout to be on it: a session that switched branches before the kill makes the runner refuse with `the main checkout is on '<current>', the runner started on '<start_branch>'`. A marker written by an older version has no `start_branch`; for it the branch checked out at the restart counts as before. A marker of a sprint in its own worktree without `sprint_head_before` makes the runner refuse, naming the marker (4.2). |
| **A session exceeds `--timeout`** (default 10800 s) | Its process group is killed. The runner judges the item like any other: usually `session ended without result (exit timeout, state in-progress); <branch note>; log: <path>`, and parks it with `item ask`. | Read the log. The item is `open` with this question. |
| **A session crashes or ends without a result** | The same park text, with exit code, item state and a branch note: `merged into <branch> and deleted`, `is merged into <branch>`, `is not merged`, `exists with no commits of its own`, `does not exist`. For a sprint in its own worktree `<branch>` is the sprint branch and the merge is looked up in the sprint worktree. After the branch note comes `log: <path>`, the session log relative to the git directory; the park text carries no part of the session output, so a host, address or token the session printed does not reach the work item. | The note tells whether the work landed. |
| **A session died between `git merge` and `item accept`** | The runner parks it: `session ended without result ... branch item/<id> is merged into <branch>`. The item is now `open` with that question. | `close-stories` names it. If the human decides the work is accepted: `ccpr item set <id> --state resolved`, then `ccpr item accept <id>`. Without their word, leave it. |
| **A session asks a question** | `<id>: parked with a question`. The item is `open` with a dated line under `## Open Questions`; branch and worktree stay. | The human answers in the next planning and moves the entry to `## Answered Questions`; only then can the item be set `ready` again. |
| **A session removed the item from the sprint or set it `wont-do`** | Summary: `ended <id>: left the sprint` or `closed by session: wont-do`. | Decide in the next planning. |
| **The runner stops** | `stopped: <reason>`, exit `1`. | Fix the cause (4.2), run again. |

### 4.2 `stopped:` reasons

The runner stops; it never parks an item because of a bad checkout or a failed
write.

| Message contains | Cause | Fix |
| --- | --- | --- |
| the main checkout has uncommitted changes | A session left it dirty (`.claude/agent-memory/` does not count) | Clean up; read the log named |
| the main checkout is on '<branch>', the runner started on '<branch>'; on a detached HEAD; branch item/<id> is checked out | A session switched branches | Check out the starting branch |
| a merge is in progress (or another git operation, index lock) | A session left git busy | Finish or abort it (2.2) |
| the sprint worktree <path> has uncommitted changes | A sprint in its own worktree: a session left the sprint worktree dirty (`.claude/agent-memory/` does not count) | Commit or stash there; read the log named |
| the sprint worktree <path> is on '<branch>', not on the sprint branch '<sprint branch>' (or: is on a detached HEAD) | A session switched branches in the sprint worktree | Check out the sprint branch there |
| the sprint worktree <path>: (the git operation, for example a merge is in progress) | A session left git busy in the sprint worktree | Finish or abort it there (2.2) |
| the sprint worktree <path> does not exist -- a human must restore it | The sprint worktree is gone, at the start or after a session | Restore the sprint worktree on the sprint branch by hand, then start again |
| the main checkout is on '<branch>', not on the sprint's base branch '<base>' | A start for a sprint in its own worktree found the main checkout on another branch than the run's `sprint_base`. Nothing was started. | Check out the base branch |
| run '<run>' has its sprint in a worktree but records no sprint_base | The run file of a sprint in its own worktree lacks `sprint_base`. Nothing was started. | Look at the run file; a human decides |
| a session changed protected paths (<paths>); a human must look | A non-engine commit touched `.ccpr-state/`, `.claude/` (not agent memory, not a rule other than the constitution), `.ccpr-custom/`, `ccpr.config.yml`, merged-in commits included | `git log -- <path>`, decide. Only a human changes these. |
| a session changed protected paths in the sprint worktree (<paths>); a human must look | The same for a commit on the sprint branch, where no commit counts as the engine's own because the engine commits only on the main checkout's branch | `git -C <sprint worktree> log -- <path>`, decide. Only a human changes these. |
| a session of this run is still running (pid <pid>, item <id>) | A start found a marker whose process group is alive: a session of an earlier runner (killed) still runs. Nothing was started or changed. | Wait for it or stop it, then start again |
| a previous session ended uncleanly and its re-check failed: <reason>; marker: <path> | A start found a marker whose session is gone, and the checks over `head_before..HEAD` (the reasons above and below) failed. Nothing was started; the marker stays. | Dirty or busy checkout: fix it and start again; the re-check runs again and passes, so do not remove the marker. Protected paths or done without a merge: after a human looked at the commits, remove the marker file by hand and start again |
| a previous session ended uncleanly and its marker <path> has no sprint_head_before | A start for a sprint in its own worktree found a marker without `sprint_head_before`. Nothing was started; the marker stays. | Look at the sprint worktree, then remove the marker by hand and start again |
| a previous session ended uncleanly and item <id> could not be read for the re-check: <error>; marker: <path> | A start found a marker whose session is gone, and the tracker could not return its item (an error or an unknown id). Nothing was started; the marker stays. | Fix the tracker or the item, then start again; the re-check runs again |
| the session marker <path> is unreadable or malformed | `session.json` is not the JSON object the runner writes (`start_branch` or `sprint_head_before`, if present, must be a non-empty string) | Look at the file; remove it only if no session of the run is running |
| <id> is done but item/<id> is not merged into '<branch>' | Set `done` without a merge commit naming `(<id>)` in the sprint (for a sprint in its own worktree: in the sprint branch of the sprint worktree, a merge in the main checkout does not count) | Check it; `close-stories` can reopen it with `item set <id> --state open` |
| loop guard: <id> was already started in this run | An item started in this call is pickable again | Find out why it is `ready` again |
| step 'build' was marked done by a session while <id> is still pickable | A session ran `step done` too early | Read the logs |
| run '<run>' is 'closed', not open | Closed during the call | Nothing more to run |
| could not park <id> | The `item ask` write failed | Fix the cause; the item stays as the session left it |
| step 'build' is not done after the closing session | The closing session did not finish | Read the log, finish the step interactively |
| <ExceptionType>: <message> | Unexpected error in the runner; the summary still prints | Read the message |

Before starting anything the runner refuses (exit `1`) if: no `claude` binary
is found (`CCPR_CLAUDE_BIN`, then `PATH`); the run is not open or not at a
step that declares `unattended: true`; no sprint is recorded; the tracker
cannot write `open`, `in-progress`, `resolved` and `done` (with `youtrack`:
missing `state_map` entries, each named); or the checkout is not clean on a
branch, git is busy, or an `item/*` branch is checked out. For a sprint in its own worktree it also refuses if the main checkout is not on `sprint_base` or the sprint worktree is missing, dirty, busy or not on the sprint branch. A run the installed ccpr cannot continue gives
exit 4. A non-positive `--timeout` or a missing `ccpr.config.yml` is a usage
error (exit 2).

## 5. Quick reference: message to repair

| Message contains | Repair |
| --- | --- |
| differs from the last commit (warning) | `git diff -- <file>`; `git checkout -- <file>` drops the change |
| is not committed (warning) | Nothing: the next writing command commits it; or `rm <file>` |
| resolve the merge conflict in | Resolve, `git add`, finish the merge |
| to give the run up, ccpr runs abandon | `ccpr runs abandon <id> --reason <why>` ends the run and deletes the file |
| git index is locked | `rm .git/index.lock` if no git process runs |
| the index could not be put back | The `git reset -- <paths>` it prints |
| is in progress (merge, rebase, ...) | Finish or abort the git operation |
| unresolved conflicts in | Resolve and `git add` |
| multiple open runs | `ccpr runs select <id>` or `--run <id>` |
| several open runs have a sprint | `--run <id>` (`ccpr sprint run` only) |
| could not be committed ... run ccpr inbox ingest again | Run `ccpr inbox ingest` again |
| the start may have been interrupted before the tracker was updated | `ccpr item set <id> --state in-progress` |
| was created, but marking work item / was updated, but marking work item | The repair in the message |
| closed, but updating work item | Fix the tracker, then run what the message names in order: `ccpr item set <id> --state done` or `open`, then `ccpr item note <id> '<note>'`; after a passed definition of done also tick the acceptance boxes by hand (3.6) |
| closed, but the commit of work item | Fix the cause the message names (e.g. a pre-commit hook), then the same way out: `ccpr item set <id> --state done` or `open`, then `ccpr item note <id> '<note>'` (3.6) |
| the work-item tracker is not reachable/usable | The run is still open: repair the item file (a dangling reference), then repeat the command (3.6) |
| closed, but writing the close note into work item | Fix the cause, then `ccpr item note <id> '<note>'` as the message says; if it says someone edited the item at the same time, run that command again (3.6) |
| is closed on sprint/..., but checking out / closing the run on ... failed | `git checkout <base>`, then `ccpr runs abandon <run> --reason <why>` on the base branch; with an unloadable base copy also `ccpr item set <id> --state open` (3.3) |
| the base branch ... no longer exists -- recreate it | Run the `git branch <base> <commit>` it names, then repeat the command (3.2.3) |
| run ... needs ccpr >= ..., installed is ... | Run `uv tool upgrade ccpr` (or install the newer tag), or abandon and `runs start --at-phase` |
| no longer has the recipe / phase ... that run ... needs | `ccpr runs abandon`, then `runs start --at-phase` |
| is checked out in ... never in an item's worktree | Check out the integration branch in the main checkout |
| is already closed / not open | The run has ended; start a new one (3.5) |
| is already 'done' -- cannot start a run against it | `ccpr item set <id> --state open` first |
| session ended without result | Read the log and the branch note; the item is `open` with this question |
| cannot set 'ready' while the ticket has N open question(s) | Answer each, move it to `## Answered Questions`, then set `ready` |
| stopped: ... (runner) | See 4.2 |
