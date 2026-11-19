---
id: assumptions
agent: business-analyst
inputs:
  - .ccpr-docs/project/discovery.md
  - .ccpr-docs/project/concept.md
outputs:
  - .ccpr-docs/project/validation.md
constraints:
  - "Only the risky assumptions. Say which ones you left out as low-risk, in one line."
  - "Do not invent evidence or verdicts; this step only lists and plans the tests."
---
Create `.ccpr-docs/project/validation.md` with the heading `# Validation` and a
`## Assumptions` section. List the critical assumptions the concept rests
on, grouped as user/market, technical and business. For each one:

- the assumption, in one sentence;
- impact if it is wrong (high / medium / low);
- uncertainty today (high / medium / low);
- a concrete way to test it (who to ask, what to measure, what to build).

An assumption is high-risk when impact and uncertainty are both high. Mark
each high-risk assumption `core` or not: core means "if it is wrong, the
concept's MVP does not work". End
the section with one line naming the assumptions left out as low-risk.

Later steps add `## Technical Checks`, `## Evidence`, `## Verdict` and
`## Decision`; leave them out here.
