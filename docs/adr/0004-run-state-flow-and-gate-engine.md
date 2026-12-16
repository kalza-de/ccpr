# 0004 Run state, flow engine and gate engine

- Status: Accepted, partly superseded by [ADR 0011](0011-less-engine-machinery.md) (implemented) and [ADR 0009](0009-installation-as-a-python-package.md) (implemented)
- Date: 29.09.2026

> **Partly superseded.** Version pin and drift (implemented): see the note below and [ADR 0009](0009-installation-as-a-python-package.md). Run-file trust (implemented): a run file that differs from `HEAD` is a warning only, with no gate check and no stop, and the doubt logic is gone ([ADR 0011](0011-less-engine-machinery.md)). Immediate engine commits stay.

> **Note 2026-10-22 (IC-192), see [ADR 0009](0009-installation-as-a-python-package.md), Addendum 14.10.2026:** The version pin and drift is implemented as described in the note at "Version pin and drift" below (`ccpr_version` replaces `ccpr_ref`; `runs upgrade` is removed).

## Context

A recipe run must survive session restarts, `/compact` and a
teammate's `git pull`, and the model must not be able to talk its way
past a phase. Letting the model decide "what is next" or "is this done"
gives no guarantee.

## Decision

**One run file is the source of truth.** `.ccpr-state/runs/<run>.md`: the
run state is its YAML frontmatter, the commit history of that file and the
work items; nothing else carries state. `ccpr.engine.runs` creates and
rewrites it and pins `recipe_version` and `ccpr_ref`. Every write is committed at once with
`gitops.commit_only()`, restricted to the run file (`chore(ccpr): <run id>
<event>`), so unrelated staged or modified files are never swept in and
the run file is never dirty between commands. Another run's `runs/*.md` is
never touched. *Superseded by [ADR 0011](0011-less-engine-machinery.md): `HEAD` is no longer a gate for reads; a run file that differs from it only warns. The rest of this paragraph is kept as history.* `HEAD` was the only trust anchor (a read accepted a run file
whose frontmatter equals the one at `HEAD`; the subject of its last commit
only decides whether a warning is emitted), so committing another run's file
under this run's subject would launder a tampered file into `HEAD`. A run
file with unchanged frontmatter but a hand-edited body is accepted and
carried into the next engine commit. Every engine write runs the project's
commit hooks (never `--no-verify`); a rejecting hook makes the write fail and
`update()` and `start()` put the previous state back.
Run state is single-writer by convention: only engine commands, run by the
orchestrator one at a time, write it, so neither `bind` (attaching a work item
to a `later` run) nor `sprint start` takes a lock. That means one orchestrator
session per run (`runs select` can bind a second session to a run; doing so
concurrently is outside the contract). (They used to hold a per-run lock file; it only guarded two concurrent
writers of one run, a case the convention rules out, and it was the only code
that needed lock-file cleanup on close.) The work-item store keeps its lock
(`.ccpr-state/workitems.lock`, never committed): writing an item is genuinely
cross-session, and any session may write the store. Session-to-run
bindings live under the git common dir, never in the tree, so they are
local and never committed. Run-file trust: [ADR 0011](0011-less-engine-machinery.md).

Two recorded commit facts avoid re-deriving bases from git log:

- `iteration_base`: `HEAD` when a phase or iteration starts. Entering a
  phase or starting the next iteration resets the run state in one place
  (`flow._fresh_phase_state()`: steps, outcome, gate flag, attempt budget,
  sprint, read-only baseline and this base), so nothing leaks between
  phases or iterations. Used by scopes like `holistic-review`.
- `run_base`: `HEAD` when the run started, never changed. Used where the
  scope is everything the run changed (the `bugfix` review phase).

**Version pin and drift.** The run records `ccpr_ref`, the `HEAD` of the
ccpr checkout when it started (`runs.start()`). While a run is open and the
checkout's `HEAD` differs, `status` and the session start warn, and every
command that writes the run or acts for it refuses with exit `4` before it
writes anything (`runs.refuse_on_ccpr_drift()`). A human then runs `ccpr runs
upgrade`, which re-pins `ccpr_ref` and `recipe_version` in one commit, or
abandons the run and restarts it at a phase when its recipe or phase is gone
from the new checkout. A closed run never drifts. Project-local recipes under
`.ccpr-local/` are not pinned: editing one is not drift and applies at once. *19.11.2026: superseded in part by [ADR 0014](0014-project-file-layout.md): the project's own recipes and phases are in `.ccpr-custom/` now.*
`recipe_version` is stored and shown; it never triggers drift or a refusal. How the checkout itself
is pinned (the submodule pointer) is [ADR 0006](0006-installation-model.md);
the commands are in the [handbook](../handbook/commands.md#ccpr-runs-upgrade).

> **Note 2026-10-22 (IC-192), see [ADR 0009](0009-installation-as-a-python-package.md), Addendum 14.10.2026:** The version pin and drift mechanism described above is replaced: the project's `ccpr_version` in `ccpr.config.yml` (set only by `ccpr config pin-version`, a human-only action) and the version recorded in each run file (`ccpr_version` instead of `ccpr_ref`) replace the git `HEAD` of the checkout, and `ccpr runs upgrade` is removed. Exit `4` now means a version refusal: the installed ccpr is older than the project's `ccpr_version` or than the version the open run recorded, or the run's recipe or phase is gone (way out: `ccpr runs abandon` plus `ccpr runs start --at-phase`). A newer installed ccpr only warns. Run files that still carry `ccpr_ref` stay valid.

**The flow engine computes, it does not judge.** `flow.next_action()` is
a pure function from a resolved recipe and run state to one of:
`RunSteps`, `RecordOutcome`, `GateDue`, `DecisionPending`, `DodDue`.
Any open decision comes first, whatever raised it. A decision has a
`kind` (`repeat`, `phase-gate`, `dod-gate`) and a counter id
(`decision-<n>`, unique within the run, checked when the run file is
validated). Transitions that change what comes next:
`step_done()` and `record_outcome()` accumulate facts, one commit each
(`step_done()` first commits the step's declared `outputs:` as a separate
`docs(ccpr):` commit, by explicit path, and refuses while one is missing:
phase documents are written by agents that often have no shell, and nothing
else would commit them. Doc commit first, run-file commit second, so a crash
in between only leaves the step unrecorded and `step done` can be repeated;
`gate_passed()` does the same for the phase's outputs, the manifest's plus its
steps', on every path through it (advance, repeat decision, final phase, close by
outcome), before the run-file commit, so a document edited after the last step,
such as evidence brought after the verdict or the holistic report, is committed.
It skips an output that does not exist, because the artifact criteria check
existence and a sub-phase's document may not be there, and refuses a directory,
a symlink and an ignored path. `fresh_head` is evaluated before the pass, and
the report itself may change after its review, so on success this commit
cannot make a report stale; if the run-file commit then fails, it does, and the
retry needs a new review. `pass-with-conditions` checks the outputs before it
writes the decision);
`gate_passed()` and `gate.decide()` (the one entry that resolves a decision
of any kind) cross a boundary and commit it, with a single exception:
`pass-with-conditions` commits the decision, then the advance or close. A
gate result is one commit: `last_gate` rides in the commit of the advance or
of the recorded failure, and a run that closes records none.
A failure in the second step raises an error naming the linked items
rather than pretending nothing happened. `bind` and `sprint start` commit
their own run-file change. Phase order comes from the recipe, so skipping or going
back is structurally unreachable. A run may start at a later phase, only at a
boundary and with a recorded reason.

**The gate engine judges what flow says is due.** `gate.evaluate()`
runs every machine-checkable criterion and never writes:

- `artifact`: file or heading exists (a heading, never a substring).
  `path` supports `{run}`, `{phase}`, `{iteration}` by plain string
  replacement; `fresh_head: true` requires frontmatter `reviewed_head` to
  be a full 40-character sha that equals the current `HEAD`, or is an
  ancestor of it with every path changed in `reviewed_head..HEAD` under
  `.ccpr-state/` or the report file itself (a failed gate attempt commits
  engine state; the report may be committed after its review). Paths come
  from `git diff --name-only -z --no-renames`, so a rename counts as its
  old and new path. Any other changed path, a non-ancestor or an unknown
  commit makes the report stale.
- `command`: a command named in `ccpr.config.yml`, run as an argument
  list, never through a shell. A name the config lacks is an `error` at the
  gate, not a `ccpr check` failure: `commands` stays empty until planning
  writes it, so a static check could not tell a typo from "not yet configured".
- `read-only`, from a phase's `read_only: true`: the git tree hash of the
  working tree (excluding `.ccpr-state/` and `.claude/agent-memory/`) must be unchanged since phase
  entry. Content, not commit identity: a failed gate verdict commits the
  run file and moves `HEAD` without changing the tree. It runs as the
  special case of the `unchanged` criterion with the whole project as its path
  (see ADR 0010).
- `workitems`: a fixed set of seven checks on the run's epic, milestone and
  sprint through the configured work-item provider (ADR 0002): `epic-done`,
  `epic-planned`, `epic-bound`, `milestone-done`, `milestone-exists`,
  `sprint-planned`, `sprint-done`. An unreachable tracker is an error, not a
  failed attempt.
- `inbox`: no inbox entry is `open` and no finding waits in `incoming/`.
- `review`/`manual`: reported `pending` with their judge.
- Regulatory packs (`regulatory/<name>.md`) are project-wide, listed under
  `regulatory:` in `ccpr.config.yml`, and add criteria to phases whose `tags`
  match the criterion's tags. The package ships the packs `gdpr` and
  `accessibility` under `src/ccpr/data/regulatory/`.

  > **Note 2026-12-03 (IC-436):** a project can also ship its own packs in
  > `.ccpr-custom/regulatory/<name>.md`, listed under `regulatory:` like a shipped
  > one. A project pack whose name is a shipped pack's is an error (no shadow, no
  > merge); its review judges must be shipped agents. For every pack, shipped or
  > not, `id` must equal the file name. `ccpr check`, `ccpr config write` and the
  > gate apply the same loader.

So there are seven declared criterion types (`artifact`, `command`, `review`,
`manual`, `workitems`, `inbox`, `unchanged`) and one derived from the phase, `read-only`.

**Reviews are run by the orchestrator, not the engine.** A `review` criterion
names its judge; the orchestrator launches that reviewer agent and records the
verdict with `ccpr gate --judge <id>=pass|fail[:note]`. The engine starts no
`claude` process for this. The only code that does is the sprint runner
(below) and `ccpr start`, which opens an interactive session for the human
(`src/ccpr/engine/sprintrun.py`, `src/ccpr/commands/start_cmd.py`).

`evaluate()` returns an `Evaluation`; `record(evaluation, config,
judgements)` records from that same evaluation, so the criteria run once
per `ccpr gate`. A judgement is accepted only for a criterion that was
`pending` in that evaluation, so it can never override a machine result.
`record()` requires a judgement for every pending criterion and records the
verdict. A pass advances the run; a failure is counted, and the third in a
row opens a `phase-gate` or `dod-gate` decision (`retry`,
`pass-with-conditions`, `abort`; see ADR 0002). `retry` renews the attempt
budget, and a later failure streak opens a new decision.

**A run closes only through the gate.** A passed DoD, a passed phase
whose recorded outcome targets `end:<reason>` or `handoff:<recipe>`,
or `decide ... abort`. Each is a single commit that sets `status: closed`
(`runs.close()`, an ordinary `update()` with event `close`); the run file stays
as history, so git history and the working tree both keep it (pruning only if
that ever hurts). The commit body records recipe, result, handoff, the work item
and the requested tracker mirror (so a mirror lost to a crash can be read from
`git log`), the phase and outcome of an ending outcome, or the aborted
decision; a gate-driven close records `last_gate` in the same commit. Every
writer refuses a closed run, listings count only open runs, and a run id is
never reused. If the commit fails the previous file is put back, so the
run stays open in its pre-close state and `ccpr gate` or `decide` can be run
again; a provider check that fails before the commit has the same effect.
Apart from the `pass-with-conditions` exception above, the one thing that
can be left half done is the tracker mirror, which is best effort after the
commit: its failure raises `WorkItemMirrorError` naming the fix (`ccpr item
set <id> --state ...`), and the commit body names the item and the mirror. There is
deliberately no `ccpr runs close`; a direct close would be the raw state
setter the CLI must not expose (`tests/test_cli_engine_no_backdoor.py`
checks this statically). The one exception is `ccpr runs abandon <run>
--reason`, human only (an `ask` rule raises a permission prompt; inside a subagent this was observed for `decide` only, in auto mode, with Claude Code 2.1.294; [ADR 0010](0010-wall-check-request.md)): a run may need to end without completing (wrong
recipe, changed mind), and a run file written by an older ccpr or otherwise
broken no longer loads, so nothing else could end it. It is not a raw state
setter: it takes no field value from the caller, only ever writes `closed`
(an open, trusted run, mirrored back like an abort) or deletes the file
(anything that cannot be trusted; HEAD's history keeps it), never goes through
the run-file read it is the way out of, and records the reason in its commit.

> **Note 2026-12-16 (IC-452), see [storage](../handbook/storage.md#what-stays-current-what-is-a-log-what-can-go):** `ccpr cleanup` removes the files of closed runs from the working tree; git history keeps them.

**The inbox collects; it blocks a gate only where a recipe asks for it.** Agents file out-of-scope
findings as new files in `.ccpr-state/inbox/incoming/`. `ccpr inbox
ingest` (the orchestrator runs it; `ccpr inbox` itself only reads)
validates each, deduplicates by a fingerprint over kind, location and
summary (bumping `occurrences`), and moves malformed ones to `rejected/`
with a `.reason` file so nothing vanishes; a run that rejected a file exits
non-zero. A summary over 200 characters is truncated, not rejected, and the
fingerprint is taken from the truncated text. Session-start context shows
only counts, never entry text, which may be agent- or attacker-written.

**The sprint runner.** A step file may declare `unattended: true` (only an
`orchestrator` step; a recipe cannot). `ccpr sprint run`, started by a human
from a terminal (a request: never from a Claude Code session, [ADR 0010](0010-wall-check-request.md)),
works only while the run's current step declares it. It is a loop in the
engine, not a model: per pickable item (`sprintitems`) it starts one fresh
`claude -p --permission-mode acceptEdits --allowedTools <rules>` session
that follows the step file for exactly that item; afterwards it judges only
the item: `done` is done, `open` with a new question is parked, anything else
is parked by the runner ("session ended without result"). Nothing runs in
parallel or is retried; an item starts at most once per invocation, and the runner stops on a
failing write, on a checkout a session left changed (other branch, dirty, `item/*`), on a non-engine
commit that touched protected paths, and on an item that reads `done` without its branch merged. When nothing is pickable
one closing session completes the step (`ccpr step done`), which the runner
verifies. Sessions are bound to the run through the existing session binding
(`--session-id`), and their output goes to a log under the git common dir.

*04.12.2026 (IC-441): worktrees moved from the sibling directory into `.ccpr-worktrees/` inside the project.*

> **Note 01.12.2026 (IC-320):** the old layout described in the two notes below (a sprint branch checked out in the main checkout, `flow.apply_repeat_decision`, `flow.discard_sprint`, `flow.close_leaving_the_sprint_branch`) is removed; see the note under decision 9 of [ADR 0013](0013-one-worktree-per-run.md).

**Note 01.11.2026: the sprint branch.** `RunState` gets `sprint_base`, the
branch that was checked out when `ccpr sprint start` created and checked out
`sprint/<sprint name>`; it is reset together with `sprint`. A new engine-checked
criterion type, `sprint-branch`, appended last to the exit criteria of
`p5-sprint`, passes only on the run's sprint branch with `sprint_base` an
ancestor of `HEAD`. A repeat decision (`next-iteration`, `phase-complete`,
and `discard-sprint`, which is offered only when the run has a sprint and a base)
of a run with `sprint_base` is refused, with nothing written, unless the
checkout is on the sprint branch; there it records the decision and
then checks out the base and merges the sprint branch with `--no-ff`
(`flow.apply_repeat_decision`); before it writes anything it refuses unless the
checkout is clean and the base is merged into the sprint branch, and a failure
after the record leaves everything as it is and names how to finish by hand. `discard-sprint` is applied by `flow.discard_sprint`:
the same refusals except that the base need not be merged in, then the decision
is recorded on the sprint branch and the base is checked out; nothing is merged,
the base gets no commit and the sprint branch is kept. It lists the sprint's items
the tracker reads as `done` (read before the write, so an unreachable tracker
refuses it). A decision taken on the base branch, which does not know the sprint
or its decision, looks the run's open decision up in the `sprint/*` branches and
names the branch to check out; when several branches hold it as open, it names
all of them, sorted, and leaves the choice to the human. The
runner's session marker gains `start_branch`; a marker without it keeps today's
meaning. The runner itself is unchanged.

**Note 02.11.2026: closing a run on the sprint branch.** `sprint start`
commits the sprint and its base only on the sprint branch, so the run file on
the base branch stays open, in the sprint phase, without a sprint. `decide ...
abort` and `runs abandon`, taken on the sprint branch of a run, therefore close
the run on both branches (`flow.close_leaving_the_sprint_branch`): the same
refusals as `discard-sprint` first, with nothing written (a dirty checkout,
agent memory included, a busy git, a missing base branch; the base need not be
merged in, and a missing base branch is refused with the commit `sprint start`
branched from, so it can be recreated: the parent of the sprint commit, else the
`branch: Created from HEAD` entry of the sprint branch's own reflog (the line `sprint
start` writes; a branch recreated by hand can carry it with another commit, so check the sha; a later switch or squash cannot change it; HEAD checkout
lines are no source, as a later switch carries the sprint tip), else the message
names that reflog and line), then the close on the sprint branch as
before but without the tracker mirror, then the base is checked out and its copy
is closed in one more commit, also without a mirror. A copy that is already
closed or missing is skipped and reported. Only then is the work item mirrored,
once, on the base branch (with the `files` provider the item commit lands on the
base, so the base gets the close commit and the item commit; with `youtrack`
nothing is committed). The mirror comes after the base close because the `files`
provider commits on the checked-out branch, and on the sprint branch that left
the base showing the item `in-progress`. A failure after the first commit undoes
nothing and no mirror has happened; the error names `git checkout <base>`, then
`ccpr runs abandon` on the base (which also resets the item), or
`ccpr item set <id> --state open` when the base copy is already closed. A base
copy that does not load gets three steps: `git checkout <base>`,
`ccpr runs abandon` (deletes the broken copy, no item reset), then
`ccpr item set <id> --state open`. A tracker failure of the mirror is raised last. The sprint branch is kept. `runs abandon` on another branch names the `sprint/*`
branches whose copy of the run is still open (the same lookup as the decision's
branch hint). Both commands print the result as text and `--json`.

## Consequences

- Resuming after restart, `/compact` or pull needs no memory of the model.
- Judgement calls stay with named judges; mechanical ones are not
  negotiable.
- Every new transition or criterion type needs engine code and tests.

## Accepted risks

- A `review` criterion is only as good as its judge; `fresh: true`
  forces a new session, not a different opinion.
- The inbox gates nothing by itself; findings can sit unread unless a recipe
  or phase declares the `inbox` criterion.
- `command` criteria are only as trustworthy as the reviewed
  `ccpr.config.yml` (ADR 0003).
