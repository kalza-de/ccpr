---
id: create-items
agent: orchestrator
inputs:
  - .ccpr-docs/project/plan.md
outputs:
  - .ccpr-docs/project/plan.md
---
Turn the proposals into work items with the human. Performed by
the orchestrator directly; subagents cannot talk to the human and must not
create work items or edit `ccpr.config.yml`.

1. Show the human the `## Backlog` and `## Order` proposal. Collect
   corrections (items dropped, merged, re-prioritised, another milestone)
   and confirm. Update `## Backlog` and `## Order` in plan.md so they match
   what the human confirmed, and `## Setup` so its commands match
   `ccpr config show`: the commands were put into the config by the
   `test-env/configure` step before this one. Before you write the
   corrections, replace each secret value and each piece of personal data in
   them by its role (for example 'the API token', 'the reporter').
2. Items, re-entrant: `ccpr runs --json` gives the epic id (the run's
   bound work item). `ccpr item list --json --epic <epic-id>` lists what
   exists; skip every confirmed item whose title already exists there.
   Create the rest with
   `ccpr item add --type story|task --title "<title>" --priority <priority> --parent <epic-id> --milestone "<milestone>" --body-file <file>`, where
   the scratch file holds the item's description and acceptance criteria
   from `## Backlog`.
   Afterwards run `ccpr item list --json --epic <epic-id>` again. Any
   child without a milestone (e.g. an existing item attached in P1) needs
   one: ask the human which, then
   `ccpr item set <id> --milestone "<name>"`.
3. Before you write `## Plan Decision`, replace each secret value and each piece of personal data in it, the human's words and the pasted output included, by its role (for example 'the API token', 'the reporter'); this is the only change to the pasted output.
   Append `## Plan Decision` to `.ccpr-docs/project/plan.md`: what the human
   changed against the proposals (in their words), the verbatim output of
   `ccpr item list --epic <epic-id>` and of `ccpr config show`, each in a
   fenced block, so a reviewer without Bash can check them. Keep
   `## Open Questions` (add it with "none" if empty).
