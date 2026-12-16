---
id: fix
agent: senior-developer
inputs:
  - .ccpr-docs/project/qa.md
  - .ccpr-docs/project/architecture.md
outputs:
  - .ccpr-docs/project/qa.md
constraints:
  - "Test-driven, one commit per TDD cycle (Conventional Commits). Stage only the files you created or changed, by explicit path (`git add <paths>`, never `git add -A` or `git add .`), check `git status` before committing, and never include `.ccpr-state/`."
  - "Fix only the bugs `## QA Decision` marks as release-blocking, and any other item the human asked to finish there. Do not add scope; a new need becomes a line in `## Open Questions`."
  - "You cannot change work items (`ccpr item set` is not for your role): do not try. Record each bug's status in `## Fixes`; the orchestrator sets the states."
  - "Do not commit `.ccpr-docs/project/qa.md` and do not set item states: `ccpr step done` commits the document, the orchestrator sets the states in `close-fixes`, after you."
  - "Add only your section; keep the others untouched."
  - "Replace each secret value and each piece of personal data in what you add to the document by its role (for example 'the API token', 'the reporter') before you write it; a finding keeps its location and kind."
---
Fix the release-blocking bugs, one after the other. For each, write a test
that reproduces the bug first and watch it fail, make it pass, then clean
up. Run the project's test command before every commit and once at the
end.

Then add `## Fixes` to `.ccpr-docs/project/qa.md`: one entry per bug with its
id, whether it is fixed (or what is missing), the commits (hash and
subject), the test that reproduces it, and the result of the last full
test run. Write `none` if no bug was blocking.

For each fixed case also update its row in `## Results`: the name of the
test that now runs it (the re-run test) and its result, pass. Leave the
rows of cases you did not fix as they are.
