---
id: test
agent: senior-developer
inputs:
  - .ccpr-docs/project/qa.md
  - .ccpr-docs/project/architecture.md
outputs:
  - .ccpr-docs/project/qa.md
constraints:
  - "Automate every case of `## Test Plan` as a test of the project's own test setup and run it. Do not change production code in this step: a failing case is a finding, not something to fix here."
  - "Stage only the files you created or changed, by explicit path (`git add <paths>`, never `git add -A` or `git add .`), check `git status` before committing, and never include `.ccpr-state/`."
  - "You cannot change work items (`ccpr item set` is not for your role): do not try. Findings go into the document; the orchestrator creates the items in `triage`."
  - "Do not commit `.ccpr-docs/project/qa.md` and do not set item states: `ccpr step done` commits the document, the orchestrator sets the states in `triage` and `close-fixes`."
  - "Add only your sections; keep the others untouched. Unknowns become `## Open Questions` entries, never invented."
  - "Replace each secret value and each piece of personal data in what you add to the document by its role (for example 'the API token', 'the reporter') before you write it; a finding keeps its location and kind."
---
Automate the cases of `## Test Plan` and run them, one commit per group of
related cases (Conventional Commits). Run the project's test command
before every commit and once at the end.

Then add to `.ccpr-docs/project/qa.md`:

- `## Results`: one row per case: case id, the name of the test that runs
  it, and its result (pass or fail). A case that could not be automated is
  listed as such with the reason, not as a pass.
- `## Findings`: one entry per failure: a finding id, the case id, what was
  expected, what happened, and how to reproduce it. Write `none` if
  nothing failed.
