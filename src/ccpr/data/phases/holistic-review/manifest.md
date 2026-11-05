---
id: holistic-review
title: Holistic Review
tags:
  - review
team:
  - code-reviewer
inputs: []
outputs:
  - docs/reviews/{run}-{phase}-{iteration}.md
steps:
  - review
exit:
  - type: artifact
    path: docs/reviews/{run}-{phase}-{iteration}.md
    sections:
      - Critical
      - Important
      - Notes
      - Verdict
    fresh_head: true
  - type: review
    by: code-reviewer
    check: >-
      the report's base_commit field equals this run's iteration_base (the
      review actually covers the whole promised range, not just the latest
      commit), and its verdict holds: no unresolved Critical findings
    fresh: true
  - type: review
    by: code-reviewer
    check: >-
      no Must rule of .claude/rules/constitution.md is broken by the diff or
      by a commit message of iteration_base..HEAD (a rule about commits is
      otherwise unchecked); a project with no such file passes this
      criterion
    fresh: true
---
# Holistic review phase

A whole-iteration review, meant to be dropped into any recipe at the
end of a sprint iteration or before a release -- scope is never one
commit or one file list, it's everything the current phase/iteration
accumulated: from `RunState.iteration_base` (the commit recorded when
the phase/iteration began: when the run starts, and again each time
it enters a new phase or iteration)
to the project's current `HEAD`. Per-step reviews already happened
along the way; this catches what only shows up across the whole
range -- a fix in commit 3 that a later commit's refactor quietly
undoes, a cross-cutting concern no single diff made obvious.

## Judge: why a fresh review criterion, not `gate_by`

`team` is `[code-reviewer]` -- the same role that writes the report --
so `gate_by` can't be `code-reviewer` (a phase's judge must not also
be a member of its own team). Rather than pick an unrelated agent as
`gate_by` just to have one, this phase's only criterion that actually
needs a judgement call (exit[1]) names its own judge directly: a
*fresh* `review` criterion (`fresh: true`) run by `code-reviewer`
again, in a new session with no memory of writing the report.
`fresh: true` is what makes this legal despite `code-reviewer` being
on the team (the recipe check and `ccpr gate` both accept a
`fresh: true` review judge who is on the team) -- the point
isn't a different *role*, it's a different *instance*, reading the
committed report the same way anyone else would rather than trusting
its own earlier judgement. The report existing, being current (its
`reviewed_head` matching `HEAD`) and covering the required section
headings is machine-checked by exit[0], so no `gate_by` fallback is
needed either.

## Why `base_commit` is a judged check, not a machine one

`fresh_head` (exit[0]) only proves the report is *current* -- that its
`reviewed_head` matches `HEAD` right now. It says nothing about
*range*: a report that reviewed only the latest commit, stamped with
the correct `reviewed_head`, passes exit[0] exactly as well as one
that genuinely covered the whole `iteration_base..HEAD` range this
phase exists to catch. `ccpr gate`'s `fresh_head` check is
deliberately kept generic (any artifact criterion can use it, with no
assumption a `RunState.iteration_base` is even relevant to what it is
checking) rather than special-cased into also validating a
`base_commit` field -- so exit[1]'s fresh reviewer checks that
explicitly instead: `base_commit` must equal this run's
`iteration_base`. A judged check can't be gamed by a report claiming a
range it didn't actually cover any more than a machine one that only
looks at the field's presence could -- verifying the field's *value*
still needs a reader who can tell whether the report's actual content
matches what it claims.

## The constitution check

The project's constitution (`.claude/rules/constitution.md`, `## Must` and
`## Should` bullets `- C<n>: <sentence>`, written by the human) binds the
whole range, so a judged criterion checks that no **Must** rule is broken:
by the diff, and by the commit messages of the same range (a rule such as "no
internal information in commits" lives in the messages, not the diff). The
judge has no shell, so the orchestrator hands over `git log` messages next to
the diff; see the step. A **Should** rule is advice: it may show up as a
finding, never as a failed criterion.

"No constitution file passes" is plain text in the `check`, not a mechanism:
criteria have no conditional form, the judge sees there is no file to hold the
diff against, and a conditional-criterion feature for one phase would cost
more than this sentence. The criterion is last, so the ids of the others stay
put.

## The report path: `{run}`/`{phase}`/`{iteration}` placeholders

`docs/reviews/{run}-{phase}-{iteration}.md` is a path template, not a
literal path -- `ccpr gate` substitutes the three placeholders
with the run currently being judged right before resolving exit[0]'s
`path`, so one manifest works for every run and every iteration
without the engine growing a phase-specific special case. The orchestrator
computes the exact same substitution (`ccpr status --json` already
returns `run`, `phase` and `iteration`) when it actually writes the
file below, since `code-reviewer` has no `Write` tool -- see the step.
