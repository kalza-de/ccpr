---
id: p5-sprint
title: Sprint
tags:
  - implementation
team:
  - project-planner
  - senior-developer
  - code-reviewer
  - qa-tester
inputs:
  - docs/project/plan.md
  - docs/project/architecture.md
outputs:
  - docs/project/sprint.md
  - docs/reviews/{run}-{phase}-{iteration}.md
  - docs/retros/{run}-{phase}-{iteration}.md
may_change:
  - .claude/rules/**
steps:
  - plan
  - start
  - build
  - close-stories
  - retro/reflect
  - holistic-review/review
exit:
  - type: artifact
    path: docs/project/sprint.md
    sections:
      - Sprint Goal
      - Proposal
      - Items
      - Implementation
      - Review
      - Sprint Decision
      - Open Questions
  - type: workitems
    check: sprint-planned
  - type: workitems
    check: sprint-done
  - type: command
    run: tests
  - type: artifact
    path: docs/retros/{run}-{phase}-{iteration}.md
    sections:
      - What happened
      - Went well
      - Went wrong
      - Instincts
      - Proposals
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
    by: qa-tester
    check: >-
      judging by `## Items`, `## Implementation` and `## Sprint Decision` of
      docs/project/sprint.md, every item of the sprint that is listed as done
      meets its acceptance criteria: for each one the document names the
      tests that show it and their result, and no criterion is left without
      evidence; every item that is not done is listed as returned to the
      backlog with the reason
    fresh: true
  - type: review
    by: code-reviewer
    check: >-
      no Must rule of .claude/rules/constitution.md is broken by the diff or
      by a commit message of iteration_base..HEAD (a rule about commits is
      otherwise unchecked); a project with no such file passes this
      criterion
    fresh: true
  - type: sprint-branch
---
# Sprint phase

P5 of a software project: "build the next slice." One iteration of this
phase is one sprint; the recipe entry has `repeat: per-sprint`, so it is a
single entry that runs once per sprint. When the gate passes, the engine
opens a decision: `next-iteration` starts another sprint, `phase-complete`
moves on, `discard-sprint` throws the sprint away. Only the human decides
that. The first two also merge the sprint into the branch it started from;
`discard-sprint` merges nothing (see "The sprint branch").

It produces `docs/project/sprint.md` -- one per project, overwritten by
each sprint; git keeps the history of earlier sprints. The retro
(`docs/retros/{run}-p5-sprint-<iteration>.md`) is written per sprint, so
an earlier sprint's or phase's report never satisfies the gate.

## Input

`plan.md` (the backlog's order and rationale, the commands) and
`architecture.md`. The items themselves live in the work-item tracker
under the run's epic.

## Who does what

- `plan` (`project-planner`, no shell) proposes the sprint from the open
  items of the epic: which items, in which order, a sprint goal, and the
  dependencies between items (`depends_on`, each with its reason). The
  orchestrator pastes the output of `ccpr item list --epic <epic-id>` into
  its briefing, since the planner cannot run it. It also lists every open
  item that carries `## Open Questions` entries, so the human can answer them.
- `start` (orchestrator) shows the proposal and, with the human, answers the
  questions in the tickets, sets the dependencies, and sets the items the
  human confirmed to `ready` (Definition of Ready: the human confirmed that
  nothing is undecided). Then, from a clean checkout, `ccpr sprint start`
  (it creates and checks out the sprint branch, see "The sprint branch"),
  `ccpr item set <id> --sprint <name>` for each confirmed item, and the
  resulting listing into `## Items`.
- `build` (orchestrator, **`unattended: true`**) takes the pickable items
  one after the other (`ccpr sprint next-item`: in the sprint, `ready`,
  every dependency `done`). Per item: `senior-developer` builds it test-first
  in a linked worktree on branch `item/<id>`, `code-reviewer` reviews
  `<sprint branch>..item/<id>` (at most three rounds), the full tests run, the item is
  `resolved`, `qa-tester` judges it against its acceptance criteria, and an
  accepted item is merged into the sprint branch (never into the base
  branch) and set `done` (`item accept`). Anything
  undecided becomes a question in the ticket (`item ask`) and the item goes
  back to `open`. The orchestrator records each item in `## Implementation`
  and `## Review`. The step ends when nothing is pickable. The flag
  `unattended` only says the step needs no human while it runs; the sprint
  runner refuses a step that does not declare it.
- `close-stories` (orchestrator) first merges the base branch into the sprint
  branch (a conflict goes to the human), then shows the human what is `done`, what is
  parked (open with questions) and anything else; every item that is not
  `done` leaves the sprint (`--clear-sprint`, state kept) and goes back into
  the backlog.
- `retro/reflect` and `holistic-review/review` are the shared steps
  of the `retro` and `holistic-review` phases: the reflection on this
  sprint, then a whole-sprint review over `iteration_base..HEAD`. The
  holistic review is last on purpose: it must see the final state, and the
  retro's instinct commits (they touch files outside `.ccpr-state/`)
  land before it.

## The sprint branch

`ccpr sprint start` creates `sprint/<sprint name>` (whitespace in the name
becomes `-`) from the branch that is checked out and checks it out; the run
records that branch as `sprint_base`. It refuses a dirty checkout, a detached
HEAD, a git operation in progress and a checkout that is already on a
`sprint/*` or `item/*` branch. Everything of the sprint (items, the sprint
document, the engine's run and `files` provider commits) lands on the sprint
branch; the base branch stays as it was. `close-stories` merges the base
branch into the sprint branch, and the last exit criterion (`sprint-branch`)
fails until the checkout is on the sprint branch with `sprint_base` merged in,
so the gate covers `<base>..sprint/<n>`. The human's `ccpr decide`
(`next-iteration` or `phase-complete`) then records the decision on the sprint
branch, checks out the base branch and merges the sprint branch into it with
`--no-ff`; the sprint branch is kept. `decide` refuses first, with nothing
written, while the checkout is not on the sprint branch (on the base, another
branch or a detached HEAD: check out `sprint/<n>` and decide again), is dirty,
or the base is not merged into the sprint branch.

`discard-sprint` is the third option of that decision. It records the decision
on the sprint branch, checks out the base branch and keeps `sprint/<n>`
(deleting it is the human's step); the base branch gets no commit. It refuses
on the same conditions as above, except that the base need not be merged into
the sprint branch. Its output lists the sprint's items already `done` in the
tracker. With the `youtrack` provider they stay `done` there and the human
cleans them up; with the `files` provider the items live on the sprint branch
and go with it, so the base branch shows their state from before the sprint,
and the sprint's entry in `.ccpr-state/sprints.yml` stays on the base branch
(`sprint start` committed it there before the branch existed).

`abort` of a three-failure gate decision and `ccpr runs abandon` on the sprint
branch close the run there as always, without touching the tracker yet, then
check out the base branch and close the run there in one more commit.
`sprint/<n>` is kept (deleting it is the human's step). Only then, on the base
branch, the work item is set back to `open` once (an item that is
`in-progress`): with the `files` provider the base branch gets the run close
commit and the item commit, with `youtrack` nothing is committed for it. They
refuse, writing nothing, on the same conditions as `discard-sprint` (a dirty
checkout, a busy git, a missing base branch); the base need not be merged into
the sprint branch. A copy of the run on the base branch that is already closed
or missing is skipped, and the output says so; the work item is reset all the
same. If the checkout or the second close fails after the first close, nothing
is undone and the work item is not reset yet; the error names `git checkout
<base>`, then `ccpr runs abandon <run> --reason <why>` on the base branch, which
also resets the work item, or `ccpr item set <id> --state open` when the copy
there is already closed. If the copy of the run on the base branch does not load,
the error says so and names `git checkout <base>`, `ccpr runs abandon <run>
--reason <why>` (which removes the broken copy) and then `ccpr item set <id>
--state open`. A tracker failure of that reset is raised last, after
both closes, and names `ccpr item set <id> --state open`. `ccpr runs abandon`
on the base branch while `sprint/<n>` still shows the run open closes the run
there and names that branch, which can be deleted.

## Why these sections

`## Sprint Goal` and `## Proposal` come from `plan`; `## Items` is the
tracker listing pasted by `start`; `## Implementation` is what `build`
records per item (done or parked and why, commits, tests and their result);
`## Review` is the review rounds, their findings and the `qa-tester` verdict
per item;
`## Sprint Decision` is the close summary of `close-stories` (final
listing, what was done, what went back to the backlog);
`## Open Questions` collects unknowns.

## Commit order

The code is committed per item, in its worktree branch; `build` merges an
accepted item into the sprint branch and commits the sprint document on it
after each item. `ccpr step done` of `close-stories` commits the last of it, before the retro. The engine commits its state
(`.ccpr-state/`: the sprint list, the tracker state, the run file) itself,
at every write; never commit it by hand.
The retro's instincts and its report are committed before the holistic review
too (the step commits each instinct on its own, `ccpr step done reflect` then
commits the report).
The holistic report is only valid while nothing but engine state
(`.ccpr-state/`) and the report itself changed since its `reviewed_head`
(`fresh_head`). So commit no other file after the holistic review. The
report itself is committed by the gate pass, which commits the phase's
declared documents after `fresh_head` was checked; that does not make it
stale.

## If the holistic review says "changes required"

The gate's `code-reviewer` criterion fails. Go back: `senior-developer`
fixes the findings in follow-up commits (the staging rule of `build`: explicit
paths, never `.ccpr-state/`), the orchestrator updates `## Implementation`
and `## Review` and commits them,
then re-run `holistic-review/review` for a new report at the new `HEAD`
(the report file is overwritten) and retry the gate. Do NOT repeat
`retro/reflect` in this loop: its commits would land after the
holistic review and make that report stale.

## A sprint whose items all return to the backlog

`sprint-planned` needs at least one item that still carries the sprint, and
`close-stories` clears the sprint of every item that is not `done`. A sprint in
which nothing is finished therefore cannot pass. The way out is the gate's
own: after three failed attempts it opens a decision (`retry`,
`pass-with-conditions`, `abort`), and the human decides.

## Judges: two criteria, two judges, no `gate_by`

- The holistic report is machine-checked (`fresh_head`: it must review the
  current state, see "Commit order"). Its verdict is judged by
  `code-reviewer` with `fresh: true`, the same check as the
  `holistic-review` phase's own: `code-reviewer` is on the team, so only a
  new instance may judge, reading the committed report.
- `qa-tester`, on the team (the `build` step needs it to judge each item, and the
  team guard only lets a team member or an exit judge start), judges at the gate,
  as a new instance (`fresh: true`, like every judge on the team), whether the
  done items meet their acceptance criteria. It has no shell: the item listing, the test names
  and results are pasted into the document. During `build` it also judges
  each item once, before the merge; the orchestrator carries out its
  verdict.
- The retro is machine-checked: the report with its five sections.
  No judge, no human confirmation; the human sees what was written at the
  end of the step.

No phase-level `gate_by`: there is no `manual` criterion left for it to
label.

## The constitution check

The project's constitution (`.claude/rules/constitution.md`, written by the
human) binds the whole iteration: the last judged criterion has a fresh
`code-reviewer` check that no **Must** rule is broken, by the diff or by a
commit message of `iteration_base..HEAD` (see "The constitution check" in
`phases/holistic-review/manifest.md`). The judge has no shell, so at gate time
the orchestrator briefs it with the diff, the `git log` messages of the range
(read fresh) and the Must rules inline, or says explicitly "no constitution
file" (then the criterion passes). It is last among the judged ones so the
ids of the others stay put; the engine-checked `sprint-branch` criterion,
which needs no judge, is appended after it for the same reason.
