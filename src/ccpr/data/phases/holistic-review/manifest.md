---
id: holistic-review
title: Holistic Review
tags:
  - review
team:
  - code-reviewer
inputs: []
outputs:
  - .ccpr-docs/reviews/{run}-{phase}-{iteration}.md
steps:
  - review
exit:
  - type: artifact
    path: .ccpr-docs/reviews/{run}-{phase}-{iteration}.md
    sections:
      - Critical
      - Important
      - Notes
      - Verdict
    fresh_head: true
  - type: review
    by: code-reviewer
    check: >-
      the report's base_commit field is the start of this run's review range
      (see "Determining the range" below: this run's iteration_base, or for a
      sprint in its worktree the output of `git merge-base <base> <head>` for
      the `review_range` of `ccpr status --json`), so the review actually covers
      the whole promised range, not just the latest commit, and its verdict
      holds: no unresolved Critical findings
    fresh: true
  - type: review
    by: code-reviewer
    check: >-
      no baseline rule (B<n>) and no Must rule of
      .claude/rules/constitution.md is broken by the diff or by a commit
      message of the review range (see "Determining the range" below; a rule
      about commits is otherwise unchecked); a project with no such file is
      checked against the baseline rules only
    fresh: true
---
# Holistic review phase

A whole-iteration review, meant to be dropped into any recipe at the
end of a sprint iteration or before a release -- scope is never one
commit or one file list, it's everything the current phase/iteration
accumulated: from `RunState.iteration_base` (the commit recorded when
the phase/iteration began: when the run starts, and again each time
it enters a new phase or iteration)
to the project's current `HEAD`, or for a sprint in its worktree the review
range described under "Determining the range". Per-step reviews already happened
along the way; this catches what only shows up across the whole
range -- a fix in commit 3 that a later commit's refactor quietly
undoes, a cross-cutting concern no single diff made obvious.

## Determining the range

`ccpr status --json` says which range applies. For a sprint in its worktree
(`sprint_worktree` is present, `p5-sprint` between `ccpr sprint start` and `ccpr decide`)
the range is its `review_range`: the commits `<base>..<head>` and the diff `<base>...<head>`, with `base` the
branch checked out in the main checkout and `head` the sprint branch `sprint/<name>`. A base that
`close-stories` landed in the sprint branch does not reach it: what the base branch brought in is not the
sprint's own. `base_commit` of the report is the output of `git merge-base <base> <head>` and `reviewed_head` the
full sha of `head`. Without `sprint_worktree` (a phase that has no sprint branch, such as `p6-qa`, and a sprint
started before the sprint moved into its own worktree) the range is `iteration_base..HEAD`, `base_commit` is
`iteration_base` and `reviewed_head` is `HEAD`. The `fresh_head` criterion compares `reviewed_head` with the same
`head`: the tip of the sprint branch while the sprint worktree exists, `HEAD` otherwise.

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
`reviewed_head` matching the tip of the range, see "Determining the range") and covering the required section
headings is machine-checked by exit[0], so no `gate_by` fallback is
needed either.

## Why `base_commit` is a judged check, not a machine one

`fresh_head` (exit[0]) only proves the report is *current* -- that its
`reviewed_head` matches the tip of the range (`HEAD`, or the sprint branch) right now. It says nothing about
*range*: a report that reviewed only the latest commit, stamped with
the correct `reviewed_head`, passes exit[0] exactly as well as one
that genuinely covered the whole range (see "Determining the range") this
phase exists to catch. `ccpr gate`'s `fresh_head` check is
deliberately kept generic (any artifact criterion can use it, with no
assumption a `RunState.iteration_base` is even relevant to what it is
checking) rather than special-cased into also validating a
`base_commit` field -- so exit[1]'s fresh reviewer checks that
explicitly instead: `base_commit` must be the start of this run's range
(`iteration_base`, or the fork point `git merge-base <base> <head>` for a sprint in its worktree). A judged check can't be gamed by a report claiming a
range it didn't actually cover any more than a machine one that only
looks at the field's presence could -- verifying the field's *value*
still needs a reader who can tell whether the report's actual content
matches what it claims.

## The constitution check

The project's constitution (`.claude/rules/constitution.md`, `## Must` and
`## Should` bullets `- C<n>: <sentence>`, written by the human) binds the
whole range, so a judged criterion checks that no baseline rule (`B<n>`) and no **Must** rule is broken:
by the diff, and by the commit messages of the same range (a rule such as "no
internal information in commits" lives in the messages, not the diff). The
judge has no shell, so the orchestrator hands over `git log` messages next to
the diff; see the step. A **Should** rule is advice: it may show up as a
finding, never as a failed criterion.

The baseline rules (`B<n>`) that ccpr ships bind every project and the project
cannot weaken them: the same criterion checks that none is broken, by the diff
and by the commit messages, with or without a constitution file. They reach the
judge in its start context, so the orchestrator does not hand them over.

"A project with no such file is checked against the baseline rules only" is plain text in the `check`, not a mechanism:
criteria have no conditional form, the judge sees there is no file to hold the
diff against, and a conditional-criterion feature for one phase would cost
more than this sentence. The criterion is last, so the ids of the others stay
put.

## The report path: `{run}`/`{phase}`/`{iteration}` placeholders

`.ccpr-docs/reviews/{run}-{phase}-{iteration}.md` is a path template, not a
literal path -- `ccpr gate` substitutes the three placeholders
with the run currently being judged right before resolving exit[0]'s
`path`, so one manifest works for every run and every iteration
without the engine growing a phase-specific special case. The orchestrator
computes the exact same substitution (`ccpr status --json` already
returns `run`, `phase` and `iteration`) when it actually writes the
file below, since `code-reviewer` has no `Write` tool -- see the step.
