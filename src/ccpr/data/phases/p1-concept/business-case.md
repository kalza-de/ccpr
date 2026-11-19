---
id: business-case
agent: business-analyst
inputs:
  - .ccpr-docs/project/discovery.md
  - .ccpr-docs/project/concept.md
outputs:
  - .ccpr-docs/project/concept.md
constraints:
  - "Add only the `## Business Case` section; leave the other sections untouched, except adding questions to Open Questions."
  - "No invented numbers. Where a figure is unknown, name it as an assumption or an open question."
---
Add a `## Business Case` section to `.ccpr-docs/project/concept.md`. Keep it
short; it replaces a full business model plus financial plan.

- **Value** -- what the project is worth and to whom.
- **Who pays or benefits** -- customers, users, the organisation.
- **Cost drivers** -- the rough main costs (people, infrastructure,
  licences, operation).
- **Success** -- how it will be measured that this worked.

For an internal or non-commercial project write "not applicable" with a
one-line reason instead of forcing a revenue model.
