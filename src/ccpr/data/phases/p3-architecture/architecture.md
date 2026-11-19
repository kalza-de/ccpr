---
id: architecture
agent: system-architekt
inputs:
  - .ccpr-docs/project/discovery.md
  - .ccpr-docs/project/concept.md
  - .ccpr-docs/project/validation.md
outputs:
  - .ccpr-docs/project/architecture.md
constraints:
  - "Read the Starting Point in discovery.md first. If code exists, describe it and extend it; do not redesign from scratch."
  - "Do not invent requirements or numbers. Anything unknown goes into Open Questions."
  - "Add only your sections; the `## Infrastructure` section belongs to the next step."
---
Create `.ccpr-docs/project/architecture.md` with the heading `# Architecture`
and these sections:

- `## Stack`: languages, frameworks, storage; a reason for each choice.
- `## Components`: each component and its responsibility.
- `## Data Model`: entities, relations, what is persisted where.
- `## Interfaces`: how the components talk to each other and to the
  outside (protocol, direction, main data exchanged).
- `## Non-Functional Requirements`: measurable ones (numbers, limits), each
  tied to a feature or journey of the concept.
- `## Decisions`: the key decisions as short entries with context,
  decision and consequence.
- `## Test Strategy`: test levels, what is tested at which level, what
  runs in CI.
- `## Open Questions`: everything you could not answer without guessing.

Later steps add `## Infrastructure`; leave it out here.
