---
id: plan
agent: qa-tester
inputs:
  - .ccpr-docs/project/concept.md
  - .ccpr-docs/project/architecture.md
  - .ccpr-docs/project/security.md
  - .ccpr-docs/project/plan.md
outputs:
  - .ccpr-docs/project/qa.md
constraints:
  - "Derive cases only from the four input documents. Do not invent features, controls or requirements; unknowns become lines starting `Open question:`."
  - "Every control named in security.md gets at least one case that names it. A control that cannot be tested is listed with the reason, not skipped."
  - "You have no shell: plan the cases, do not run them."
  - "Add only your section; keep the others untouched."
---
Agent: create `.ccpr-docs/project/qa.md` with the heading `# QA` (overwrite the
file of an earlier run) and `## Test Plan`: a table with one row per case:
case id | what it checks | source (a must-have feature or acceptance
criterion of concept.md, the test strategy of architecture.md, or a
control of security.md) | how it is run.

Cover every must-have feature, the levels and risks of the test strategy,
and every control of security.md, each with at least one case that names
the control. Add both a passing path and a failing or hostile input where
the control or feature calls for one.

The `test`, `triage` and `fix` steps add `## Results`, `## Findings`,
`## Fixes`, `## QA Decision` and `## Open Questions`; leave them out here.
