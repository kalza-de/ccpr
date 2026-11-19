---
id: threats
agent: security-master
inputs:
  - .ccpr-docs/project/discovery.md
  - .ccpr-docs/project/concept.md
  - .ccpr-docs/project/architecture.md
  - .ccpr-docs/project/ux.md
outputs:
  - .ccpr-docs/project/security.md
constraints:
  - "Threats come from the actual components and interfaces in architecture.md and the flows in ux.md, not from a generic list. Cover existing code described in the architecture."
  - "Never invent answers. Unknowns become lines starting `Open question:`."
  - "Do not write regulatory (GDPR etc.) content; project-level regulatory packs cover it."
  - "Add only your sections; the control sections belong to the next step."
---
Create `.ccpr-docs/project/security.md` with the heading `# Security` and:

- `## Assets`: what is worth protecting (data, credentials, availability,
  reputation), where it lives, and the trust boundaries around it.
- `## Threat Model`: threats per component and interface (STRIDE is a good
  checklist), plus the UI flows if `ux.md` has any. Give each threat an id,
  a short description and a severity (low / medium / high / critical).

Later steps add the control sections and `## Accepted Risks`; leave them
out here.
