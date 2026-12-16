---
id: change
version: 1
title: Planned change
summary: Implement one planned work item (story or task) test-first, review it, reflect.
work_item:
  mode: required
  types:
    - story
    - task
worktree: true
phases:
  - use: change-build
  - use: review
  - use: retro
  - use: landing
dod:
  - type: command
    run: tests
  - type: command
    run: lint
  - type: review
    by: code-reviewer
    check: >-
      No unresolved Critical findings remain in this run's review
      report(s). A Critical finding that the report's `### Human
      decisions` section records as left unfixed on the human's explicit
      answer, with the reason as recorded, counts as resolved. A Critical
      finding that breaks a Must rule of the constitution is never
      resolved that way. A Critical finding that breaks a baseline rule
      (`B<n>`) is never resolved that way either.
  - type: review
    by: qa-tester
    check: >-
      Every acceptance criterion of the run's work item that this run took on
      is met by the run's review range (the `review_range` of
      `ccpr status --json`); criteria left out are named with the reason
      in the review report or in a follow-up work item
---
# Change recipe

Implement one already planned work item -- a story or task from the
tracker -- outside the `software-project` flow: no discovery, no concept,
no sprint. The work item is the specification; its acceptance criteria
are what the run is judged against.

Four phases, built in the run's own worktree `.ccpr-worktrees/<run-id>` inside the project on
the branch `run/<run-id>` (the session stays in the main checkout):

- `change-build`: `senior-developer` first plans the item (`plan`: what
  changes, what stays, every open decision with a recommendation, shown to
  the human, nothing committed), then implements it test-first (`build`). Its gate re-runs tests and lint, and `qa-tester` checks the
  diff against the item's acceptance criteria and scope.
- `review` (shared with `bugfix`): `code-reviewer` reviews the run's
  review range, `senior-developer` addresses findings, a fresh
  `code-reviewer` re-checks, including the baseline rules and the project
  constitution.
- `retro` (shared): reflection and instincts.
- `landing` (shared): `ccpr runs land` brings the integration branch into
  the run branch; a conflict is resolved by `senior-developer` and reviewed
  by a fresh `code-reviewer`.

The definition of done repeats the mechanical checks on the final state
and adds an independent acceptance check across the whole run. A passed
DoD merges `run/<run-id>` into the integration branch (`--no-ff`), removes
the worktree, deletes the branch and sets the work item to `done`.

## When not to use it

- A bug: use `bugfix`.
- Work that needs design decisions nobody has made yet: the item is not
  ready. Clarify it in the tracker first, or use `software-project`.
- An epic: pick its items one by one.

## Briefing the judges

`qa-tester` and `code-reviewer` have no shell. The orchestrator hands them
the work item's text (`ccpr item show <id>`), the diff of the run's
review range (`review_range` of `ccpr status --json`: the commits
`<base>..<head>`, the diff `<base>...<head>`; `run_base..HEAD` for a run
without a worktree) and, for the constitution check, the commit messages.
It also hands both the developer's report of the `build` step, and of
`address-findings` once it has run, as a file outside the worktree, not
committed. Before the report is handed over, replace each secret value and each piece of personal data in it, recorded command output included, by its role (for example 'the API token'); the judges' review report is committed. The report's statements are claims to check, not evidence;
command output recorded in it counts as a recorded run.
