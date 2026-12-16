---
id: close-fixes
agent: orchestrator
inputs:
  - .ccpr-docs/project/qa.md
outputs:
  - .ccpr-docs/project/qa.md
---
Close the fixed bugs with the human. Performed by the orchestrator
directly; the states of the tracker are the source of truth for the gate.

1. Run `ccpr item list --epic <epic-id>` and compare it with `## Fixes`
   and `## QA Decision`. For every fixed bug, and every other item of the
   epic that is finished, ask the human to confirm, then
   `ccpr item set <id> --state done`. An item that is not finished stays
   open: tell the human it blocks `epic-done` until it is done or the
   human moves it out of the epic (`--clear-parent`, see `triage`).
2. Append to `## Fixes` of `.ccpr-docs/project/qa.md` the heading line
   "Final item list (state after fixing)" and the verbatim output of
   `ccpr item list --epic <epic-id>` in a fenced block, except that each secret value and each piece of personal data is replaced by its role first (a finding keeps its location and kind). The listing in
   `## QA Decision` is the state before fixing; leave it as it is. Moved
   items no longer carry the epic, so list them by id.
3. Do not commit `.ccpr-docs/project/qa.md`: `ccpr step done close-fixes` does.
