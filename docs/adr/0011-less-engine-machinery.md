# 0011 Less engine machinery: claiming, resets, conditional passes, run-file trust, providers

- Status: Accepted, partly implemented (the provider interface is open)
- Date: 06.10.2026
- Amends: [ADR 0002](0002-work-items-and-conditional-gate-passes.md),
  [ADR 0004](0004-run-state-flow-and-gate-engine.md)

## Context

Besides the hooks ([ADR 0010](0010-wall-check-request.md)), the engine grew
complex from an unstated rule: **nothing may happen halfway.** Every
capability was built out for every conceivable interruption, above all
between git and the tracker. The result is claiming with refusals and
overrides, conditional resets, item creation inside the gate with its own
failure modes, and a "doubt" state for run files that blocks unrelated
commands.

Two principles replace that rule:

- **A capability stays only if someone uses it today.** Whatever is meant for
  later users is built when they exist. This is the cost rule for features,
  as "a wall must be cheap" is the cost rule for protection.
- **The tracker is informed, not kept in sync.** The engine writes its own
  state locally and atomically. When a tracker write fails, the engine warns
  and names the command that repairs it; there is no guarantee across both
  systems.

The core (evaluate criteria, record the verdict, move on) stays as it is.

## Decision

**Claiming goes away.** No refusal, no exit `4`, no `--take-over`
(`engine/claims.py` and its checks in `runs.start()` and `bind_work_item()`).
A run start still sets its item to `in-progress` and assigns it to the
person acting; with two people that visibility is enough.

**Resets without conditions.** When a run ends without a result (abort,
`end:<reason>`, `abandon`) and its item is `in-progress`, the item goes back
to `open`. No check for a foreign assignee or other open runs; the assignee
stays as it is.

**`pass-with-conditions` only with `--item`.** The gate no longer creates
items (`--defer` and `--milestone` go away, with the epic resolution for new
items and their error types). Whoever wants to record follow-up work creates
the item first and links it with `--item <id>`.

**No doubt logic.** A run file that does not load is reported; it no longer
blocks other operations (`doubts` in the run scan, the trust special cases
in `abandon`). `integrity.verify()` only warns.

**Engine commits: the invariant stays, the hardness goes.**

- Every engine command still commits its state at once; the run file is
  never dirty between two commands. Four things rest on this: `HEAD` as the
  run file's trust anchor, the clean checkout the sprint runner requires,
  recognising engine commits by their `chore(ccpr):` subject, and protection
  against losing state through `git stash` or `git reset`. Committing only at
  step and gate boundaries was considered and rejected, since it would break
  all four.
- A run file that differs from `HEAD` is a **warning**, not a stop of every
  command. There is no gate check for it: every engine command commits the
  whole run file, so a hand edit is committed by the next command and only the
  warning and the git history record it.
- A command with several changes commits once; `project-setup` produces one
  setup commit instead of many.
- The engine's git guard stays small: no writes during a merge or rebase,
  with a locked index, or on an `item/*` branch.

**Tracker errors** after an engine commit are a warning with a repair
command. This is already the behaviour and becomes the only rule.

**Work-item providers sit behind an interface in the core.** Both providers,
`files` and `youtrack`, ship in the one package
([ADR 0009](0009-installation-as-a-python-package.md)).

- The core picks the provider from a small `name → class` table, not through
  entry points.
- No `provider == "youtrack"` branches outside the provider module. Today's
  special cases (config validation, health check, setup questions, extra
  commands such as `propose-mappings`) become methods on the provider.
- Shared provider rules (shape validation, update merge, cross-references,
  filters) live in the core; contract tests run against both providers.
- A project names only `provider: youtrack` and an `instance:`; host and
  token stay user-local ([ADR 0003](0003-credentials-outside-the-repository.md)).

**Kept on purpose:** the `workitems` gate criteria, `fresh_head` for
reviews, starting in the middle of a recipe (`--at-phase`), the work-item
data model, milestones, sprints and run-to-item coupling of ADR 0002
(including `work_item.mode: later`, which `software-project` uses), and the
regulatory mechanism.

## Consequences

- Fewer exit codes and overrides for the orchestrator to explain and for
  the human to confirm.
- A broken run file affects only its own run.
- Two people working on the same item at the same time are not stopped;
  they see it in the tracker.
- A conditional pass is a two-step act (create the item, then link it).

## Accepted risks

- A tracker and the local state can disagree after a failed tracker write
  until the human runs the repair command the warning names.
- Without claiming, a colleague's run on the same item is noticed only
  through the tracker's assignee and state.

## Alternatives considered

- **A separate package per provider, loaded through entry points, with a
  version-equality check.** Rejected for now: it is infrastructure for later
  users. A provider is split out when it needs its own dependencies, a third
  provider arrives, or the core is published without it; thanks to the
  interface that is a move, not a rebuild.
- **Keep claiming as a warning only.** Rejected: the assignee already shows
  it, a second channel adds code without adding information.
