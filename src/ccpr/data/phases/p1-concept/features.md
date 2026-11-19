---
id: features
agent: konzeptor
inputs:
  - .ccpr-docs/project/discovery.md
outputs:
  - .ccpr-docs/project/concept.md
constraints:
  - "Never invent an answer. Whatever the discovery does not establish goes under Open Questions, phrased as a question."
  - "Derive features from the problem and goals in the discovery; do not add features nobody asked for."
---
Create `.ccpr-docs/project/concept.md` with the heading `# Concept` and these
sections:

- `## Features` -- a list; each feature has a name, a priority (`MVP` or
  `later`) and a short description precise enough that someone could write
  a test for it.
- `## User Journeys` -- a few short journeys (who wants what, in which
  steps, what is the result) that together cover every MVP feature.
- `## Out of Scope` -- what this project explicitly does not do, so nobody
  assumes it.
- `## Open Questions` -- everything still unknown that affects the scope.
  Write "none" only if that is really true.

Later steps add the `## Business Case` and `## Scope Decision` sections;
leave them out here.
