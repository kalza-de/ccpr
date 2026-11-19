---
id: analyse-code
agent: system-architekt
inputs:
  - .ccpr-docs/project/discovery.md
outputs:
  - .ccpr-docs/project/discovery.md
constraints:
  - "Read-only analysis: use Read, Glob and Grep on the code; change nothing except your own addition to .ccpr-docs/project/discovery.md."
  - "Describe only what you actually saw in the code. Where purpose or state is not visible, say so instead of guessing."
---
Describe what already exists in the repository, under the
`## Starting Point` section of `.ccpr-docs/project/discovery.md` (created by
`inventory`).

- **Greenfield** (no code): write exactly one line,
  "greenfield -- no existing code", and stop.
- **Existing code**: keep it short. Purpose as far as visible, stack
  (languages, frameworks, key dependencies), structure (main
  directories/modules), state (does it look maintained, tested, complete)
  and obvious gaps or debt. Reference concrete paths.

Add to the section; do not rewrite the ticket summary `inventory` wrote.
