---
id: review
title: Review
tags:
  - bugfix
  - review
team:
  - code-reviewer
  - senior-developer
inputs: []
outputs:
  - docs/reviews/{run}-review.md
steps:
  - review
  - address-findings
exit:
  - type: artifact
    path: docs/reviews/{run}-review.md
    sections:
      - Critical
      - Important
      - Notes
      - Verdict
  - type: review
    by: code-reviewer
    check: >-
      docs/reviews/{run}-review.md's base_commit correctly identifies
      this run's run_base (see "Determining the diff range" below),
      and re-reviewing that base against the project's *current* HEAD
      -- which may include address-findings' own commits, made after
      the report was written -- turns up no unresolved Critical
      finding
    fresh: true
  - type: review
    by: code-reviewer
    check: >-
      no Must rule of .claude/rules/constitution.md is broken by the diff or
      by a commit message of run_base..HEAD, address-findings' own commits
      included (a rule about commits is otherwise unchecked); a project with
      no such file passes this criterion
    fresh: true
---
# Review phase

`code-reviewer` reviews the run's diff (`run_base..HEAD`, effectively
the fix phase's own work -- see "Determining the diff range" below)
for correctness, test quality and scope creep; `senior-developer`
resolves whatever Critical
or Important findings come back, then the phase's own gate re-checks
the result. This is the recipe's only quality gate before
`retro` closes the run out -- the recipe's `dod` (see
`recipes/bugfix.md`) adds one more, independent check after that.
Findings are fixed here, in `address-findings`, or after a failed gate
as described under "Why not `read_only`" below.

## Determining the diff range

There is no `iteration_base` shortcut here: `RunState.iteration_base`
resets to the current `HEAD` on *every* phase transition (see the
engine README, "Run state: the engine"), so by the time this phase
starts, its own `iteration_base` already equals the *end* of the fix
phase, not its start -- diffing from it would show nothing until
`address-findings` makes its own commits.

Use `RunState.run_base` instead: the project's `HEAD` when the run
itself started, set once by `runs.start()` and never touched again by
any later phase transition (unlike `iteration_base`). Read it with
`ccpr status --json`'s `run_base` field -- it holds the same value for
the whole life of the run, so there is nothing to carry over from an
earlier session and nothing to recover from git history.

`run_base..HEAD` reviews the whole bugfix run, not just the fix
phase's own diff -- and that is exactly right here, not a
simplification that loses precision: `triage` (the only phase before
`fix`) writes nothing but a documentation note,
`docs/bugfix/{run}-triage.md` (see `phases/triage/manifest.md`), never
production code, so `run_base..HEAD` and "the fix phase's own base
commit..HEAD" cover the identical set of production-code changes.

The *target* is always the project's current `HEAD` at review time,
read fresh -- not a value captured earlier -- since `address-findings`
may move it during this same phase.

## The constitution check (exit[2])

Same check as in `holistic-review` (`phases/holistic-review/manifest.md`,
"The constitution check"), over `run_base..HEAD`: no **Must** rule of the
project's `.claude/rules/constitution.md` is broken, by the diff or by a commit
message. The judge is a fresh `code-reviewer` for the same reason as exit[1];
it has no shell, so the orchestrator hands over the commit messages
(`git log`) next to the diff. No constitution file: the criterion passes
(plain text in the `check`, criteria have no conditional form).

## Why not `read_only`, and why a second step instead of a gate retry

An earlier design considered keeping this phase `read_only: true`
(mirroring `tutor`'s `explain` phase) and letting a Critical finding
fail the gate, relying on the decision `ccpr gate` opens after three failed
attempts in a row (`retry`/`pass-with-conditions`/`abort`) to resolve it. That does not work here: `retry` only clears
`gate_attempts` and re-evaluates the *same* criteria against the *same*
unchanged state (`ccpr decide ... retry` does nothing more) -- nothing in that
option lets anyone actually act on the finding, and `read_only: true`
would make it a rule violation to fix it even if someone tried, since
the gate's own `read-only` criterion fails the moment the working tree
changes during the phase. That is a dead end sitting on top of a rule
that has no way to save itself, not a genuine choice for a human to
make.

Instead, `team` includes `senior-developer` and the phase is not
`read_only`: `address-findings` is *always* a step (steps in a phase
manifest cannot be conditional), but its own instructions make it a
documented no-op when there is nothing to fix -- and the fresh review
at `exit[1]` is what actually re-checks whether that was the right
call, not a self-report the step gets to make unchallenged.

`address-findings` runs once, before the first gate attempt. If a fresh
judge then finds an unresolved Critical finding (`exit[1]`) or a broken Must
rule (`exit[2]`), the gate fails and only counts the attempt; `step done`
refuses the step again because it is already done. The orchestrator then has
`senior-developer` fix the finding test-first in follow-up commits outside any
step, the report is not rewritten, and `ccpr gate` runs again with fresh
judges. The third failed attempt in a row opens a decision.

## Judge: `exit[1]` needs `fresh: true`

`code-reviewer` is a member of this phase's `team` (it wrote the
report `review` step produces), so the recipe check (plain `ccpr check`, no path) and
`ccpr gate` both reject `exit[1]` naming it as
judge unless `fresh: true` -- the same rule, and the same reasoning, as
the shipped `holistic-review` phase's own `exit[1]` (see
`phases/holistic-review/manifest.md`): the point isn't a different
*role*, it's a different *instance*, reading the current state of the
diff the same way anyone else would rather than trusting the report it
already wrote earlier in this same phase.
