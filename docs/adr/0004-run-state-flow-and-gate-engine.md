# 0004 Run state, flow engine and gate engine

- Status: Accepted
- Date: 29.09.2026

## Context

A recipe run must survive session restarts, `/compact` and a
teammate's `git pull`, and the model must not be able to talk its way
past a phase. Letting the model decide "what is next" or "is this done"
gives no guarantee.

## Decision

**One run file is the source of truth.** `.ccpr-state/runs/<run>.md`:
YAML frontmatter for structured state, free Markdown for handover
prose. `ccpr.engine.runs` creates and rewrites it and pins
`recipe_version` and `ccpr_ref`. Boundaries are committed with
`gitops.commit_only()`, which restricts the commit to that one path so
unrelated staged or modified files are never swept in. Session-to-run
bindings live under the git common dir, never in the tree, so they are
local and never committed. Tamper handling: ADR 0001.

Two recorded commit facts avoid re-deriving bases from git log:

- `iteration_base`: `HEAD` when a phase or iteration starts (reset on
  each phase advance and each `next-iteration`). Used by scopes like
  `holistic-review`.
- `run_base`: `HEAD` when the run started, never changed. Used where the
  scope is everything the run changed (the `bugfix` review phase).

**The flow engine computes, it does not judge.** `flow.next_action()` is
a pure function from a resolved recipe and run state to one of:
`RunSteps`, `RecordOutcome`, `GateDue`, `DecisionPending`, `DodDue`,
`RunFinished`. Only four transitions change what comes next:
`step_done()` and `record_outcome()` accumulate facts;
`gate_passed()` and `decide()` cross a boundary and commit exactly one.
Phase order comes from the recipe, so skipping or going back is
structurally unreachable. A run may start at a later phase, only at a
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
  list, never through a shell.
- `read-only`, from a phase's `read_only: true`: the git tree hash of the
  working tree (excluding `.ccpr-state/` and `.claude/agent-memory/`) must be unchanged since phase
  entry. Content, not commit identity: a failed gate verdict commits the
  run file and moves `HEAD` without changing the tree.
- `review`/`manual`: reported `pending` with their judge.
- Regulatory packs (`regulatory/<name>.md`) add criteria to phases whose
  `tags` match.

`record_verdict()` re-runs the machine checks (a supplied judgement can
never override one), requires a judgement for every pending criterion,
and records the verdict. A pass advances the run; a failure is counted,
and the third in a row opens a decision (see ADR 0002).

**A run closes only through the gate.** A passed DoD, a passed phase
whose recorded outcome targets `end:<reason>` or `handoff:<recipe>`,
or `decide ... abort`. There is deliberately no `ccpr runs close`; a
direct close would be the raw state setter the CLI must not expose
(`tests/test_cli_engine_no_backdoor.py` checks this statically).

**The inbox collects, it does not block.** Agents file out-of-scope
findings as new files in `.ccpr-state/inbox/incoming/`. `inbox.ingest()`
validates each, deduplicates by a fingerprint over kind, location and
summary (bumping `occurrences`), and moves malformed ones to `rejected/`
with a `.reason` file so nothing vanishes. Session-start context shows
only counts, never entry text, which may be agent- or attacker-written.

## Consequences

- Resuming after restart, `/compact` or pull needs no memory of the model.
- Judgement calls stay with named judges; mechanical ones are not
  negotiable.
- Every new transition or criterion type needs engine code and tests.

## Accepted risks

- A `review` criterion is only as good as its judge; `fresh: true`
  forces a new session, not a different opinion.
- The inbox does not gate anything in v1; findings can sit unread.
- `command` criteria are only as trustworthy as the reviewed
  `ccpr.config.yml` (ADR 0003).
