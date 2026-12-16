---
id: close-stories
agent: orchestrator
inputs:
  - .ccpr-docs/project/sprint.md
outputs:
  - .ccpr-docs/project/sprint.md
---
Close the sprint with the human. Performed by the orchestrator directly; the
states of the tracker are the source of truth for the gate. `done` is set by
`ccpr item accept` during `build`, not here.

1. First land the base branch in the sprint branch, while the sprint worktree is clean. The base
   branch is `sprint_base` in this run's entry of `ccpr runs --json`. Run `ccpr runs land`: when
   the base branch changed in code since the sprint branch last had it, it merges the base
   branch into `sprint/<n>` in the sprint worktree (nothing to commit if it did not). On a
   conflict it leaves the merge open there and exits `1`: stop and ask the human; do not
   resolve it alone and do not go on to the next step. The gate's `sprint-branch`
   criterion fails until the sprint branch has what the base branch changed in code, so the
   gate covers `<base>..sprint/<n>`, and `ccpr decide` can then merge the sprint into the base
   without a conflict. What this phase commits on the base branch itself (the sprint
   document, the retro, the holistic report, the agent memory and what `may_change`) does not
   count; a code change on the base branch after this step fails the criterion again, and the way
   out is `ccpr runs land` again and a new holistic review. A sprint without `sprint_worktree` in
   `ccpr status --json` (started before the sprint moved into its own worktree) is no longer finished
   by ccpr: stop, tell the human and end the run with `ccpr runs abandon`.
2. Run `ccpr item list --epic <epic-id> --sprint "<name>"` and compare it
   with `## Implementation` and `## Review`. Show the human three groups:
   the items that are `done`, the items that are parked (`open` with
   questions in the ticket: show each question) and anything else
   (`ready`, `in-progress`, `resolved`: say why it was not finished).
3. The human may reopen a `done` item that is not right:
   `ccpr item set <id> --state open` (it then counts as not done) and say why
   in its ticket. Before you write the reason, replace each secret value and
   each piece of personal data in it by its role (for example 'the API token',
   'the reporter').
4. For every item that is not `done`, check whether its work already landed:
   `git -C <sprint worktree> branch --merged` lists `item/<id>` if it is reachable from the sprint
   branch, but a fresh
   branch with no commits of its own is listed too: it is
   merged only if `git -C <sprint worktree> log --merges --grep "(<id>)" --oneline` finds its merge
   commit. A merged branch on an item that is `open`, `in-progress` or
   `resolved` means a session merged it but died (or was stopped) before
   `ccpr item accept`; a runner's park text says so too ("branch item/<id> is
   merged into ..."). Tell the human; if they decide the work is accepted, run
   `ccpr item set <id> --state resolved` (skip it if the item is already
   `resolved`) and then `ccpr item accept <id>`. Without their word, leave it.
5. Every item that is not `done` leaves the sprint so it goes back into the
   backlog: `ccpr item set <id> --clear-sprint`. Keep its state and its
   questions: the next sprint plan reads them. A parked item's branch
   `item/<id>` and its worktree stay as they are.
6. Before you write the section, replace each secret value and each piece of personal data in it, the human's words and the pasted output included, by its role (for example 'the API token', 'the reporter'); this is the only change to the pasted output.
   Append `## Sprint Decision` to `.ccpr-docs/project/sprint.md`: what was done
   and what returned to the backlog, with the reason for each, the
   human's changes in their words, and the verbatim output of
   `ccpr item list --epic <epic-id> --sprint "<name>"` in a fenced block.
   Returned items no longer carry the sprint, so list them by id. Keep
   `## Open Questions` (add it with "none" if empty).
7. Commit what the agents learned during the sprint (this step stays interactive): `git status` lists changes
   under `.claude/agent-memory/`; commit each by explicit path
   (`git add -- <path>`, then `git commit -m "docs: agent memory" -- <path>`).
8. Do not commit `.ccpr-docs/project/sprint.md`: `ccpr step done close-stories`
   does. The sprint list and the tracker state files of the `files` provider
   are not yours to commit either: the engine commits them itself, at once.
