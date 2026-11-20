---
id: p6-qa
title: Quality assurance
tags:
  - qa
team:
  - qa-tester
  - senior-developer
  - code-reviewer
inputs:
  - .ccpr-docs/project/concept.md
  - .ccpr-docs/project/architecture.md
  - .ccpr-docs/project/security.md
  - .ccpr-docs/project/plan.md
outputs:
  - .ccpr-docs/project/qa.md
  - .ccpr-docs/reviews/{run}-{phase}-{iteration}.md
  - .ccpr-docs/retros/{run}-{phase}-{iteration}.md
may_change:
  - .claude/rules/**
steps:
  - plan
  - test
  - triage
  - fix
  - close-fixes
  - retro/reflect
  - holistic-review/review
exit:
  - type: artifact
    path: .ccpr-docs/project/qa.md
    sections:
      - Test Plan
      - Results
      - Findings
      - Fixes
      - QA Decision
      - Open Questions
  - type: command
    run: tests
  - type: workitems
    check: epic-done
  - type: artifact
    path: .ccpr-docs/retros/{run}-{phase}-{iteration}.md
    sections:
      - What happened
      - Went well
      - Went wrong
      - Instincts
      - Proposals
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
      the report's base_commit field equals this run's iteration_base (the
      review actually covers the whole promised range, not just the latest
      commit), and its verdict holds: no unresolved Critical findings
    fresh: true
  - type: review
    by: qa-tester
    check: >-
      judging by `## Test Plan`, `## Results`, `## Findings`, `## Fixes` and
      `## QA Decision` of .ccpr-docs/project/qa.md, every control listed in
      .ccpr-docs/project/security.md and every must-have feature of
      .ccpr-docs/project/concept.md has a case in `## Test Plan`, and every such
      case counts as covered: it passes in `## Results`, or it failed and
      its finding in `## Findings` is either fixed (named in `## Fixes`
      with the re-run test and a passing result) or recorded in
      `## QA Decision` as not release-blocking, confirmed by the human
    fresh: true
  - type: manual
    check: "The human confirmed for each finding in .ccpr-docs/project/qa.md whether it is release-blocking"
  - type: review
    by: code-reviewer
    check: >-
      no baseline rule (B<n>) and no Must rule of
      .claude/rules/constitution.md is broken by the diff or by a commit
      message of iteration_base..HEAD (a rule about commits is otherwise
      unchecked); a project with no such file is checked against the baseline
      rules only
    fresh: true
---
# Quality assurance phase

P6 of a software project: "is it stable enough to ship?" It produces one
document, `.ccpr-docs/project/qa.md` -- one per project, not per run. A follow-up
run overwrites it; git keeps the history.

The sprints built the stories and tested each against its own acceptance
criteria. This phase tests the whole: the features of the concept, the
test strategy of the architecture and every control of the security
document, together.

## Input

`concept.md` (features and their priorities), `architecture.md` (the test
strategy), `security.md` (the controls) and `plan.md` (the commands).

## Who does what

- `plan` (`qa-tester`, no shell) derives the test cases: from the features
  and acceptance criteria, from the test strategy, and at least one case
  for every control of `security.md`.
- `test` (`senior-developer`) automates and runs the cases, records the
  test name and result of each in `## Results`, and turns every failure
  into an entry in `## Findings`.
- `triage` (orchestrator) creates a bug work item under the run's epic for
  each finding and proposes per bug whether it blocks the release; the
  human confirms. A release-blocking bug stays under the epic. A
  non-blocking bug is moved out of the epic into the backlog.
- `fix` (`senior-developer`) fixes the blocking bugs test-first. It records
  the fixes in `## Fixes` and updates the `## Results` row of each fixed
  case (re-run test, pass). This role does not change work items.
- `close-fixes` (orchestrator) sets each fixed bug, and any other finished
  item of the epic, to `done` after the human confirms, pastes the final
  `ccpr item list --epic <epic-id>` into `## Fixes` (the end state; the
  listing in `## QA Decision` is the state before fixing) and commits
  `.ccpr-docs/project/qa.md`.
- `retro/reflect` (orchestrator) is the shared step of the
  `retro` phase (its manifest): the reflection on
  this phase, with each instinct committed on its own, then the report
  `.ccpr-docs/retros/{run}-{phase}-{iteration}.md`. The report is per phase and iteration
  (`{run}-p6-qa-<iteration>`): an earlier phase's or sprint's report never
  satisfies this gate.
- `holistic-review/review` is the shared step of the `holistic-review`
  phase: a whole-phase review over `iteration_base..HEAD`, last on
  purpose because it must see the final state.

## Release-blocking bugs and `epic-done`

`workitems: epic-done` is "no open release-blocking bug", and more: it
passes only when no item of the run's epic is open, in progress or resolved
(built, not yet accepted). A bug
that blocks the release stays under the epic until it is fixed and set to
`done`. A non-blocking bug leaves the epic (unparented, the epic named in
its body), so it does not block. The same holds for any story still open
after the last sprint: it blocks here until it is done or the human
deliberately moves it out of the epic.

## Commit order

The tests and the fixes are committed by `fix` and `test`, `.ccpr-docs/project/qa.md`
by `ccpr step done` of each step that writes it (the last one is `close-fixes`),
then the retro's instincts and its report (`retro/reflect`: each instinct
is its own commit, the report is committed by `ccpr step done reflect`), all
before the holistic review. The
instinct commits touch files outside `.ccpr-state/`, so they must land before
it. The holistic report is only valid while nothing but engine state
(`.ccpr-state/`) and the report itself changed since its `reviewed_head`
(`fresh_head`). So commit no other file after the holistic review. The
report itself is committed by the gate pass, which commits the phase's
declared documents after `fresh_head` was checked; that does not make it
stale.

## If the holistic review says "changes required"

The gate's `code-reviewer` criterion fails. Go back: `senior-developer`
fixes the findings in follow-up commits, the orchestrator updates
`## Fixes` and commits `.ccpr-docs/project/qa.md` by explicit path, then re-run `holistic-review/review` for a new
report at the new `HEAD` (the report file is overwritten) and retry the
gate. Do NOT repeat `retro/reflect` in this loop: its commits would
land after the holistic review and make that report stale.

## Judges: three criteria, three judges, no `gate_by`

- The holistic report is machine-checked (`fresh_head`); its verdict is
  judged by `code-reviewer` with `fresh: true`. `code-reviewer` is on the
  team, so only a new instance may judge, reading the committed report.
- `qa-tester` is on the team too (it planned the cases), so it judges with
  `fresh: true`: only a new instance may say that every control and every
  must-have feature has a passing case. It has no shell: the case names,
  results and fixes are written into the document.
- The blocking decision per finding is the human's (`manual`).

No phase-level `gate_by`: it would only label the `manual` criterion with
an agent judge.

## The constitution check

The project's constitution (`.claude/rules/constitution.md`, written by the
human) binds the whole iteration: the last criterion has a fresh
`code-reviewer` check that no baseline rule (`B<n>`) and no **Must** rule is broken, by the diff or by a
commit message of `iteration_base..HEAD` (see "The constitution check" in
the manifest of the `holistic-review` phase). The judge has no shell, so at gate time
the orchestrator briefs it with the diff, the `git log` messages of the range
(read fresh) and the Must rules inline, or says explicitly "no constitution
file" (then only the baseline rules are checked). The baseline rules (`B<n>`)
need no hand-over: they are in the judge's start context. It is last so the ids of the others stay
put.
