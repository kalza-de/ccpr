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
  - .ccpr-docs/project/plan.md
  - .ccpr-docs/project/architecture.md
outputs:
  - .ccpr-docs/project/sprint.md
  - .ccpr-docs/reviews/{run}-{phase}-{iteration}.md
  - .ccpr-docs/retros/{run}-{phase}-{iteration}.md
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
    path: .ccpr-docs/project/sprint.md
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
      the report's base_commit field is the start of the sprint's review
      range (see "The sprint's review range" below: `git merge-base <base>
      <head>` of the `review_range` of `ccpr status --json` for a sprint in its
      worktree, else this run's iteration_base), so the review actually covers
      the whole promised range, not just the latest commit, and its verdict
      holds: no unresolved Critical findings
    fresh: true
  - type: review
    by: qa-tester
    check: >-
      judging by `## Items`, `## Implementation` and `## Sprint Decision` of
      .ccpr-docs/project/sprint.md, every item of the sprint that is listed as done
      meets its acceptance criteria: for each one the document names the
      tests that show it and their result, and no criterion is left without
      evidence; every item that is not done is listed as returned to the
      backlog with the reason
    fresh: true
  - type: review
    by: code-reviewer
    check: >-
      no baseline rule (B<n>) and no Must rule of
      .claude/rules/constitution.md is broken by the diff or by a commit
      message of the sprint's review range (see "The sprint's review range"
      below; a rule about commits is otherwise unchecked); a project with no
      such file is checked against the baseline rules only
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
`discard-sprint` merges nothing (see "The sprint worktree").

It produces `.ccpr-docs/project/sprint.md` -- one per project, overwritten by
each sprint; git keeps the history of earlier sprints. The retro
(`.ccpr-docs/retros/{run}-p5-sprint-<iteration>.md`) is written per sprint, so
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
  (it creates the sprint worktree on the sprint branch, see "The sprint worktree"),
  `ccpr item set <id> --sprint <name>` for each confirmed item, and the
  resulting listing into `## Items`.
- `build` (orchestrator, **`unattended: true`**) takes the pickable items
  one after the other (`ccpr sprint next-item`: in the sprint, `ready`,
  every dependency `done`). Per item: `senior-developer` builds it test-first
  in a linked worktree on branch `item/<id>` that starts from the sprint branch,
  `code-reviewer` reviews
  `<sprint branch>..item/<id>` (at most three rounds), the full tests run, the item is
  `resolved`, `qa-tester` judges it against its acceptance criteria, and an
  accepted item is merged into the sprint branch in the sprint worktree (never into the base
  branch) and set `done` (`item accept`). Anything
  undecided becomes a question in the ticket (`item ask`) and the item goes
  back to `open`. The orchestrator records each item in `## Implementation`
  and `## Review`. The step ends when nothing is pickable. The flag
  `unattended` only says the step needs no human while it runs; the sprint
  runner refuses a step that does not declare it.
- `close-stories` (orchestrator) first lands the base branch in the sprint
  branch with `ccpr runs land` (a conflict goes to the human), then shows the human what is `done`, what is
  parked (open with questions) and anything else; every item that is not
  `done` leaves the sprint (`--clear-sprint`, state kept) and goes back into
  the backlog.
- `retro/reflect` and `holistic-review/review` are the shared steps
  of the `retro` and `holistic-review` phases: the reflection on this
  sprint, then a whole-sprint review over the sprint's review range (see "The
  sprint's review range"). The holistic review is last on purpose: it must see
  the final state, and the retro's instinct commits (they touch files outside
  `.ccpr-state/`) land before it.

## The sprint worktree

`ccpr sprint start` creates the worktree `../<project-folder>.worktrees/<run id>` on a new branch
`sprint/<sprint name>` (whitespace in the name becomes `-`), started from the branch that is checked out,
runs `commands.setup` in it and records `sprint_worktree` in the run file, next to the branch it started from
(`sprint_base`). The main checkout stays on the base branch. It refuses a dirty checkout, a detached HEAD, a git
operation in progress, a checkout that is already on a `sprint/*` or `item/*` branch and a run that builds in a
worktree of its own; if the worktree cannot be made or recorded after the sprint was created, it removes what it
made and names the way out. Code lands on the sprint branch only: the item branches start from it and are
merged into it in the sprint worktree. The engine's state (the run file, the items of the `files` provider, the
sprint list), the sprint document, the retro and the holistic report are committed on the base branch in the
main checkout.

`close-stories` runs `ccpr runs land`, which merges the base branch into the sprint branch in the sprint
worktree when the base changed in code since the sprint branch last had it. The last exit criterion
(`sprint-branch`) fails until the sprint worktree is on the sprint branch with no merge in progress and nothing
uncommitted, and the sprint branch has what the base branch changed in code. What the phase itself commits on the
base branch does not count as a change of the base: the documents it declares as `outputs`, what it may change
(`may_change`) and the agents' memory. Any other change on the base branch after `close-stories` fails the
criterion again; the way out is `ccpr runs land` and a new holistic review.

The human's `ccpr decide` (`next-iteration` or `phase-complete`) merges `sprint/<n>` into the base branch with
`--no-ff` from the main checkout, which stays on the base branch, records the decision there, then removes the
sprint worktree without `--force` and deletes the merged branch (`git branch -d`). A failure after the merge never
undoes it, and a worktree or branch that stays is named in the output. `decide` refuses first, with nothing
written, while the main checkout is not on the base branch, is dirty or is in the middle of a git operation, or
the sprint worktree is missing, has another branch checked out, has a merge in progress or has uncommitted
changes. The next `ccpr sprint start` makes a new worktree at the same path.

`discard-sprint` is the third option of that decision. It records the decision on the base branch, starts the
iteration again (its steps and its gate go with the sprint), removes the sprint worktree without `--force`
(one with uncommitted work stays and is named) and keeps `sprint/<n>` (deleting it is the human's step); nothing is
merged. Its output lists the sprint's items already `done` in the tracker, which stay as they are: with the
`files` provider they are committed on the base branch, with `youtrack` they are in the tracker.

`abort` of a three-failure gate decision and `ccpr runs abandon` close the run on the base
branch as always and remove the sprint worktree the same way; `sprint/<n>` is kept.

A run that started its sprint before the sprint moved into its own worktree (its run file has a `sprint` and no
`sprint_worktree`) finishes the old way: its sprint branch stays checked out in the main checkout,
`close-stories` merges the base branch with `git merge --no-ff refs/heads/<base>`, the `sprint-branch` criterion asks for
that checkout to be on the sprint branch with `sprint_base` merged in, and `decide`, `abort` and
`ccpr runs abandon` leave the sprint branch for the base branch as the handbook's "Ending a run" describes.
A writing command is not refused on that checkout while such a run is open. The next sprint of that run
starts in a worktree.

## The sprint's review range

For a sprint in its worktree (`ccpr status --json` has `sprint_worktree`) the review reads the `review_range`
of `ccpr status --json`: the commits `<base>..<head>` and the diff `<base>...<head>`, with `base` the branch checked
out in the main checkout and `head` the sprint branch `sprint/<n>`. What the base branch brought in, a base that
`close-stories` landed in the sprint branch included, is not in it. `base_commit` of the report is the output of
`git merge-base <base> <head>`, and `reviewed_head` is the full sha of `head`. For a sprint without
`sprint_worktree` the range is `iteration_base..HEAD` as before. The report's `fresh_head` criterion compares
`reviewed_head` with the tip of the sprint branch while the sprint worktree exists, with `HEAD` otherwise.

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
accepted item into the sprint branch in the sprint worktree and commits the sprint document on the base branch
in the main checkout after each item. `ccpr step done` of `close-stories` commits the last of it on the base
branch, before the retro. The engine commits its state
(`.ccpr-state/`: the sprint list, the tracker state, the run file) itself,
at every write; never commit it by hand.
The retro's instincts and its report are committed on the base branch before the holistic review
too (the step commits each instinct on its own, `ccpr step done reflect` then
commits the report).
The holistic report is only valid while nothing but engine state
(`.ccpr-state/`) and the report itself changed on the sprint branch since its `reviewed_head`
(`fresh_head`, which compares with the sprint branch, so what the phase commits on the base branch does not make
it stale). So commit no code on the sprint branch after the holistic review. The
report itself is committed on the base branch by the gate pass, which commits the phase's
declared documents after `fresh_head` was checked; that does not make it
stale.

## If the holistic review says "changes required"

The gate's `code-reviewer` criterion fails. Go back: `senior-developer`
fixes the findings in follow-up commits in the sprint worktree (the staging rule of `build`: explicit
paths, never `.ccpr-state/`), the orchestrator updates `## Implementation`
and `## Review` and commits them on the base branch,
then re-run `holistic-review/review` for a new report at the new tip of the sprint branch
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
`code-reviewer` check that no baseline rule (`B<n>`) and no **Must** rule is broken, by the diff or by a
commit message of the sprint's review range (see "The sprint's review range" above and "The constitution check" in
the manifest of the `holistic-review` phase). The judge has no shell, so at gate time
the orchestrator briefs it with the diff, the `git log` messages of the range
(read fresh) and the Must rules inline, or says explicitly "no constitution
file" (then only the baseline rules are checked). The baseline rules (`B<n>`)
need no hand-over: they are in the judge's start context. It is last among the judged ones so the
ids of the others stay put; the engine-checked `sprint-branch` criterion,
which needs no judge, is appended after it for the same reason.
