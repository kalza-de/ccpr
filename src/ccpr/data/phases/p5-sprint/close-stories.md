---
id: close-stories
agent: orchestrator
inputs:
  - docs/project/sprint.md
outputs:
  - docs/project/sprint.md
---
Close the sprint with the human. Performed by the orchestrator directly; the
states of the tracker are the source of truth for the gate. `done` is set by
`ccpr item accept` during `build`, not here.

1. Run `ccpr item list --epic <epic-id> --sprint "<name>"` and compare it
   with `## Implementation` and `## Review`. Show the human three groups:
   the items that are `done`, the items that are parked (`open` with
   questions in the ticket: show each question) and anything else
   (`ready`, `in-progress`, `resolved`: say why it was not finished).
2. The human may reopen a `done` item that is not right:
   `ccpr item set <id> --state open` (it then counts as not done) and say why
   in its ticket.
3. For every item that is not `done`, check whether its work already landed:
   `git branch --merged` lists `item/<id>` if it is reachable from the current
   branch, but a fresh branch with no commits of its own is listed too: it is
   merged only if `git log --merges --grep "(<id>)" --oneline` finds its merge
   commit. A merged branch on an item that is `open`, `in-progress` or
   `resolved` means a session merged it but died (or was stopped) before
   `ccpr item accept`; a runner's park text says so too ("branch item/<id> is
   merged into ..."). Tell the human; if they decide the work is accepted, run
   `ccpr item set <id> --state resolved` (skip it if the item is already
   `resolved`) and then `ccpr item accept <id>`. Without their word, leave it.
4. Every item that is not `done` leaves the sprint so it goes back into the
   backlog: `ccpr item set <id> --clear-sprint`. Keep its state and its
   questions: the next sprint plan reads them. A parked item's branch
   `item/<id>` and its worktree stay as they are.
5. Append `## Sprint Decision` to `docs/project/sprint.md`: what was done
   and what returned to the backlog, with the reason for each, the
   human's changes in their words, and the verbatim output of
   `ccpr item list --epic <epic-id> --sprint "<name>"` in a fenced block.
   Returned items no longer carry the sprint, so list them by id. Keep
   `## Open Questions` (add it with "none" if empty).
6. Commit what the agents learned during the sprint (this step stays interactive): `git status` lists changes
   under `.claude/agent-memory/`; commit each by explicit path
   (`git add -- <path>`, then `git commit -m "docs: agent memory" -- <path>`).
7. Do not commit `docs/project/sprint.md`: `ccpr step done close-stories`
   does. The sprint list and the tracker state files of the `files` provider
   are not yours to commit either: the engine commits them itself, at once.
