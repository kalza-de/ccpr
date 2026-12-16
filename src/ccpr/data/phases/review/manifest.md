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
  - .ccpr-docs/reviews/{run}-review.md
steps:
  - review
  - address-findings
exit:
  - type: artifact
    path: .ccpr-docs/reviews/{run}-review.md
    sections:
      - Critical
      - Important
      - Notes
      - Verdict
  - type: review
    by: code-reviewer
    check: >-
      .ccpr-docs/reviews/{run}-review.md's base_commit correctly identifies
      the base of this run's review range (see "Determining the diff
      range" below; `base_commit` is the output of
      `git merge-base <base> <head>`: the run base for a run without a
      worktree, the fork point of the run branch for a run in a worktree),
      and re-reviewing that base against the range's *current* head
      -- which may include address-findings' own commits, made after
      the report was written -- turns up no unresolved Critical
      finding
    fresh: true
  - type: review
    by: code-reviewer
    check: >-
      no baseline rule (B<n>) and no Must rule of
      .claude/rules/constitution.md is broken by the diff or by a commit
      message of the review range, address-findings' own commits included (a
      rule about commits is otherwise unchecked); a project with no such file
      is checked against the baseline rules only
    fresh: true
---
# Review phase

`code-reviewer` reviews the run's diff (the review range, effectively
the fix phase's own work -- see "Determining the diff range" below)
for correctness, test quality and scope creep; `senior-developer`
resolves whatever Critical
or Important findings come back, then the phase's own gate re-checks
the result. This is the recipe's only quality gate before
the phases that follow it -- `retro`, and for a run in a worktree `landing` --
the recipe's `dod` (see the `bugfix` recipe) adds one more, independent check
after those.
Findings are fixed here, in `address-findings`, or after a failed gate
as described under "Why not `read_only`" below.

## Determining the diff range

There is no `iteration_base` shortcut here: `RunState.iteration_base`
resets to the current `HEAD` on *every* phase transition (see the
engine README, "Run state: the engine"), so by the time this phase
starts, its own `iteration_base` already equals the *end* of the fix
phase, not its start -- diffing from it would show nothing until
`address-findings` makes its own commits.

Use the review range the engine states instead: `ccpr status --json`'s
`review_range` field has `base` and `head`. The review reads the commits
`<base>..<head>` and the diff `<base>...<head>`. It is read from there
every time, so nothing is carried over from an earlier session and
nothing is recovered from git history.

For a run without a worktree `review_range` is `run_base..HEAD`: `base` is
`RunState.run_base`, the project's `HEAD` when the run itself started, set
once by `runs.start()` and never touched again by any later phase
transition (unlike `iteration_base`), and `head` is `HEAD`.

For a run in a worktree (`ccpr status --json` shows `worktree`) it is the
integration branch (the branch checked out in the main checkout) up to
`run/<run id>`: the commits on the run branch that the integration branch
does not reach. A commit that another run lands on the integration branch
while this run is paused, or that a pull brings in during the run, is not
in it. If the engine cannot determine it, `ccpr status` still shows
everything else, `review_range` is `null` and `review_range_error` has the
reason and the way out; the review does not start until it can.

If `review_range`'s `base` is `null` (a run without a worktree that started in
a repository without a commit, so `run_base` is null), the review range has no
base and the review does not start.

If the branch checked out in the main checkout does not contain the run's
start commit (`run_base`), `ccpr status` also has `review_range_warning`; the
review shows it to the human and goes on only after the human confirms this
range or has switched the main checkout.

`base_commit` is the output of `git merge-base <base> <head>` for that `base`
and `head`: the run base for a run without a worktree, the fork point of the
run branch for a run in a worktree.

The review range reviews the whole bugfix run, not just the fix
phase's own diff -- and that is exactly right here, not a
simplification that loses precision: `triage` (the only phase before
`fix`) writes nothing but a documentation note,
`.ccpr-docs/bugfix/{run}-triage.md` (see the manifest of the `triage` phase), never
production code, so the review range and "the fix phase's own base
commit..HEAD" cover the identical set of production-code changes.

The *target* is always `head` at review time, read fresh -- not a value
captured earlier -- since `address-findings` may move it during this same
phase.

## The constitution check (exit[2])

Same check as in the manifest of the `holistic-review` phase
("The constitution check"), over the review range: no baseline rule (`B<n>`) and no **Must** rule of the
project's `.claude/rules/constitution.md` is broken, by the diff or by a commit
message. The judge is a fresh `code-reviewer` for the same reason as exit[1];
it has no shell, so the orchestrator hands over the commit messages
(`git log`) next to the diff. The baseline rules (`B<n>`) that ccpr ships are
checked by the same criterion, with or without a constitution file; they reach
the judge in its start context, so the orchestrator does not hand them over.
No constitution file: only the baseline rules are checked (plain text in the
`check`, criteria have no conditional form).

## A Critical finding the human overruled

A Critical finding that the report's `### Human decisions` section records as
left unfixed on the human's explicit answer, with the reason as recorded, counts
as resolved for `exit[1]`; the criterion text does not change. The
orchestrator hands the fresh judge the whole report, that section included,
and says so. A Critical finding without such a record that the diff still
shows is unresolved. A Critical finding that breaks a Must rule of the
constitution is never overruled: it stays unresolved for `exit[1]` and
`exit[2]` while the diff shows it, whatever the report records. A Critical
finding that breaks a baseline rule (`B<n>`) is never overruled either, on the
same terms.

## Why not `read_only`, and why a second step instead of a gate retry

An earlier design considered keeping this phase `read_only: true`
(mirroring `tutor`'s `explain` phase) and letting a Critical finding
fail the gate, relying on the decision `ccpr gate` opens after three failed
attempts in a row (`retry`/`pass-with-conditions`/`abort`) to resolve it. That
does not work here: `retry` only clears `gate_attempts` and re-evaluates the
*same* criteria against the *same* unchanged state (`ccpr decide ... retry`
does nothing more) -- nothing in that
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
judge then finds an unresolved Critical finding (`exit[1]`) or a broken baseline
or Must rule (`exit[2]`), the gate fails and only counts the attempt; `step done`
refuses the step again because it is already done. The orchestrator then offers a
Critical finding that does not break a baseline rule or a Must rule of the
constitution to the human for overruling, as `review.md` says; otherwise it has `senior-developer`
fix the finding test-first in follow-up commits outside any step. The report
is not rewritten, except that an overrule is appended under
`### Human decisions`, and `ccpr gate` runs again with fresh judges. The third failed attempt in a row opens a decision.

## Judge: `exit[1]` needs `fresh: true`

`code-reviewer` is a member of this phase's `team` (it wrote the
report `review` step produces), so the recipe check (plain `ccpr check`, no path) and
`ccpr gate` both reject `exit[1]` naming it as
judge unless `fresh: true` -- the same rule, and the same reasoning, as
the shipped `holistic-review` phase's own `exit[1]` (see
the manifest of the `holistic-review` phase): the point isn't a different
*role*, it's a different *instance*, reading the current state of the
diff the same way anyone else would rather than trusting the report it
already wrote earlier in this same phase.
