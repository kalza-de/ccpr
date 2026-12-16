---
id: verdict
agent: orchestrator
inputs:
  - .ccpr-docs/project/validation.md
outputs:
  - .ccpr-docs/project/validation.md
---
Add only the `## Verdict` and `## Decision` sections; keep the others
untouched. Rule on the assumptions and get the proceed / stop decision
from the human. Performed by the orchestrator directly; never decide it
yourself.

1. For every assumption, propose a verdict from the technical checks and
   the evidence: `confirmed`, `refuted` or `accepted risk`. For an accepted
   risk, ask the human for the reason.
2. Add a `## Verdict` section: one line per assumption with the verdict and
   the pointer to the evidence or the human's reason.
3. Show the human the finished document and ask: proceed or stop, and why.
   A refuted core assumption (see `assumptions`) means stop. Going back to P1 is not possible
   inside this run; the concept is changed in a new run later. Say so.
4. Append a `## Decision` section: `proceed` or `stop`, plus the human's
   reason in their own words. Before you write the `## Verdict` and `## Decision` sections, replace each secret value and each piece of personal data in either section by its role (for example 'the API token', 'the reporter'); a finding keeps its location and kind.
5. Mark this step done with `ccpr step done verdict`.
6. Once this step is marked done, record the decision with
   `ccpr outcome proceed` or `ccpr outcome stop`. The engine refuses an
   outcome while steps are open; the outcome can be changed until the gate
   passes.

A `stop` document must still be complete -- the gate runs before the run
ends as rejected.
