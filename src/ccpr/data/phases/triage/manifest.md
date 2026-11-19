---
id: triage
title: Triage
tags:
  - bugfix
team:
  - debugger
inputs: []
outputs:
  - .ccpr-docs/bugfix/{run}-triage.md
steps:
  - reproduce
exit:
  - type: artifact
    path: .ccpr-docs/bugfix/{run}-triage.md
    sections:
      - Reproduction
      - Root Cause
      - Classification
  - type: review
    by: senior-developer
    check: >-
      the root cause is plausible given the evidence the note cites, the
      reproduction steps are concrete enough to act on without further
      digging, and the outcome recorded for this phase (bug /
      change_request / not_reproducible) matches what the note actually
      describes -- not a rubber stamp of whatever `debugger` concluded
---
# Triage phase

The entry point of the `bugfix` recipe: `debugger` reproduces the
report, finds the root cause, and classifies it into exactly one of
three outcomes -- `bug` (continue to the `fix` phase), `change_request`
(this isn't a bug, it's a feature/behaviour change; the run ends and a
work item is filed for it instead) or `not_reproducible` (the run ends;
see the step for what the note must show in that case). The outcome
itself is a fact the orchestrator records with `ccpr outcome <name>`
once the step is done -- it is not one of this phase's exit criteria,
it is a precondition for the gate (`flow.gate_passed()` requires an
outcome once the phase declares any).

The note also lists, next to the root cause, the open decisions the fix
needs, each with a recommendation; `bugfix` has no `plan` step, so triage is
where they are reported.
The orchestrator puts them to the human before the step is done and records the answers in the note's `Human Decisions` section.

## Judge: why `senior-developer`, not `debugger` itself

`debugger` is triage's only team member, so it can't judge its own
phase's review criterion without `fresh: true` -- and `fresh: true`
exists for a *different* problem (the same role re-reading its own
work with no memory of writing it), not for letting an agent grade
itself, which the recipe check (plain `ccpr check`, no path) and `ccpr gate` both still
forbid regardless. `senior-developer` is
deliberately picked, not an arbitrary "anyone else will do": it is the
very next phase's team member, about to build the fix on top of
whatever this note says -- confirming the note is actionable *before*
committing to build on it catches a bad triage where it is cheapest to
catch, and gives `senior-developer` a head start reading the bug before
its own phase even starts. No `fresh` is needed here since
`senior-developer` was never a member of *this* phase's team to begin
with.

## Why `change_request` and `not_reproducible` are dead ends, not loops

Nothing in how ccpr computes the next step can move a run backward or sideways
-- phase order comes only from the recipe's own `phases` list (see the
engine README section "Next-step computation"). So a triage outcome
that isn't `bug` cannot send the run back for "better" triage or hand
it to some other in-recipe remediation; it can only end the run
(`outcomes.change_request` / `outcomes.not_reproducible` both target
`end:...`, never `continue`). Getting the classification right the
first time is therefore what this phase's review criterion is for, not
a safety net that catches a wrong call downstream.
