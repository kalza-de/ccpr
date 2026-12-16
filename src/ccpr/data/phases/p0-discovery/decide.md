---
id: decide
agent: orchestrator
inputs:
  - .ccpr-docs/project/discovery.md
outputs:
  - .ccpr-docs/project/discovery.md
---
Get the go / no-go decision from the human. Performed by the
orchestrator directly; never decide it yourself.

1. Show the human the finished `.ccpr-docs/project/discovery.md`, including the
   Open Questions.
2. Ask: go or no_go, and why.
3. Append a `## Decision` section to the document: `go` or `no_go`, plus
   the human's reason in their own words. Before you write the section, replace each secret value and each piece of personal data in the reason by its role (for example 'the API token', 'the reporter'); a finding keeps its location and kind.
4. Mark this step done with `ccpr step done decide`.
5. Once this step is marked done, record the decision with
   `ccpr outcome go` or `ccpr outcome no_go`. The engine refuses an outcome
   while steps are open; the outcome can be changed until the gate passes.

An old verdict (go, no-go, "approved") found in a document from
`inventory` is history, not the outcome: show it to the human next to
the question, but never adopt it as the decision or record it with
`ccpr outcome`. Only what the human answers in step 2 counts.

A `no_go` document must still be complete -- the gate runs before the run
ends as rejected. The human is asked for the decision first; confirming
the document (the manual exit criterion) comes at the gate right after.
