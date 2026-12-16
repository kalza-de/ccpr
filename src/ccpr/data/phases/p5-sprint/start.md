---
id: start
agent: orchestrator
inputs:
  - .ccpr-docs/project/sprint.md
outputs:
  - .ccpr-docs/project/sprint.md
---
Start the sprint with the human. Performed by the orchestrator directly;
subagents must not run `ccpr sprint start`, set an item `ready` or give an
item any state but `open`.

1. Show the human `## Sprint Goal`, `## Proposal` and `## Open Questions`.
   Collect corrections (items dropped, added, re-ordered, another goal) and
   the answers to the open questions. Before you write an answer or a
   correction anywhere, replace each secret value and each piece of personal
   data in it by its role (for example 'the API token', 'the reporter'). Record each answer in the item's ticket:
   move the question's entry from `## Open Questions` to `## Answered Questions`
   (create it if missing) as `- <date>: <question> -- Answer: <text>`, by
   editing the full body of `ccpr item show <id>` into a file and running
   `ccpr item set <id> --body-file <path>`. Write that file outside the
   project (the temporary directory), or the checkout is dirty and the runner
   refuses to start. Only `## Open Questions` entries count as open: an item
   that still has one cannot be set `ready`. Then update the sections so they
   match what the human confirmed.
2. Set the dependencies the human confirmed: `ccpr item set <id> --depends-on <other-id>`
   (repeat the flag for several; it replaces the list; `--clear-depends-on`
   empties it). The engine refuses unknown ids and cycles. A dependency must
   be in this sprint or already `done`; otherwise the item waits for
   it the whole sprint and is not built.
3. The main checkout must be clean first, because `ccpr sprint start`
   refuses a dirty checkout: commit
   what step 1 changed in the sprint document by explicit path
   (`git add .ccpr-docs/project/sprint.md`, then
   `git commit -m "docs: sprint proposal" -- .ccpr-docs/project/sprint.md`).
   Then run `ccpr sprint start --json` and read the `sprint` and `sprint_worktree` fields.
   It creates the sprint and its worktree `.ccpr-worktrees/<run-id>` (inside the project) on a new branch
   `sprint/<name>`, started from the branch that is checked out (the base branch,
   recorded as `sprint_base`), and runs `commands.setup` in it; the main checkout stays on
   the base branch. It is idempotent within an iteration: a re-run returns the sprint already
   recorded and changes no branch and no worktree. Use that exact name below. The
   sprint worktree stays until `ccpr decide` merges the sprint branch into the base
   branch and removes it, or discards the sprint (`discard-sprint`, which removes the
   worktree and keeps the sprint branch).
4. For each confirmed item run `ccpr item set <id> --sprint "<name>"`.
   Re-entrant: skip items that already carry the sprint.
5. Definition of Ready: for each confirmed item the human says that nothing
   about it is undecided (acceptance criteria clear, questions answered,
   dependencies set). Only then `ccpr item set <id> --state ready`. An item
   that is not ready stays `open` and is not built; `ccpr sprint next-item`
   says why.
6. Append `## Items` to `.ccpr-docs/project/sprint.md`: the verbatim output of
   `ccpr item list --epic <epic-id> --sprint "<name>"` in a fenced block
   (the epic id is the run's bound work item, see `ccpr runs --json`), except that each secret value and each piece of personal data is replaced by its role first (a finding keeps its location and kind), so
   a reviewer without a shell can check it. The sprint list that
   `ccpr sprint start` writes is committed by the engine itself; do not
   commit it by hand. `ccpr step done start` commits `.ccpr-docs/project/sprint.md`.
7. Hand-off: tell the human they may now run ccpr sprint run in a terminal (it
   cannot be started from a Claude Code session; do not run it yourself), and that nobody should work
   in the main checkout or in the sprint worktree while it runs.
