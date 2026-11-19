---
id: backlog
agent: project-planner
inputs:
  - .ccpr-docs/project/concept.md
  - .ccpr-docs/project/architecture.md
  - .ccpr-docs/project/ux.md
  - .ccpr-docs/project/security.md
  - .ccpr-docs/project/validation.md
outputs:
  - .ccpr-docs/project/plan.md
constraints:
  - "Cover every MVP feature and every UX flow. Security controls that need implementation must not fall through: each becomes a story or an acceptance criterion of one -- say which."
  - "Do not create work items; you only propose. Do not invent scope beyond concept.md."
  - "Never invent answers. Unknowns become lines starting `Open question:`."
  - "Add only your sections; keep the others untouched."
---
Create `.ccpr-docs/project/plan.md` with the heading `# Plan` and:

- `## Backlog`: a proposal, one entry per story (and task where it fits)
  derived from the MVP features, the UX flows and the security controls.
  Each entry has: title, type (story or task), priority, milestone (a name
  from the Scope Decision of concept.md), a short description, and
  testable acceptance criteria. Size each item to fit one sprint; split
  larger ones. For every security control that needs implementation, name
  its threat id and the item (or acceptance criterion) that covers it.
- `## Order`: a short rationale: dependencies, what comes first and why.

The `setup` and `create-items` steps add `## Setup`, `## Plan Decision`
and `## Open Questions`; leave them out here.
