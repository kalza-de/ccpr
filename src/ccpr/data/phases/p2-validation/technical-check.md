---
id: technical-check
agent: senior-developer
inputs:
  - .ccpr-docs/project/validation.md
outputs:
  - .ccpr-docs/project/validation.md
constraints:
  - "Work only in a fresh directory outside the repo (e.g. `mktemp -d`); copy code there if needed. Before finishing, confirm `git status` shows no changes from you. Only findings go into the document."
  - "If a check cannot be run (no network, missing tool, no permission), write `not tested: <why>`. Never report it as confirmed."
  - "Touch only the `## Technical Checks` section of the document."
  - "Replace each secret value and each piece of personal data in what you add to the document by its role (for example 'the API token', 'the reporter') before you write it; a finding keeps its location and kind."
---
Add a `## Technical Checks` section to `.ccpr-docs/project/validation.md`.

For each high-risk technical assumption, run a throwaway spike or a
focused analysis. Per assumption write: what was tried, the result, and the
evidence (command output, numbers). A failed spike is a result too; report
it as it is. The spike directory is deleted afterwards, so the evidence must
stand on its own in the document: never point to the spike directory or a
scratchpad path.

If there is no high-risk technical assumption, write one line saying so.
