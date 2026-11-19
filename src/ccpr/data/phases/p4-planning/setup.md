---
id: setup
agent: devops
inputs:
  - .ccpr-docs/project/architecture.md
  - .ccpr-docs/project/plan.md
outputs:
  - .ccpr-docs/project/plan.md
constraints:
  - "Use the stack, test strategy and CI described in architecture.md; do not change the design."
  - "Do not edit ccpr.config.yml: propose the commands in `## Setup`, the orchestrator applies them with the human."
  - "Each proposed command runs without a shell: a single program with arguments, from the repository root. No `&&`, `;`, pipes, redirects, `cd` or `VAR=value` prefixes; if more is needed, wrap it in a Makefile target or a script (`make test`, `./scripts/test.sh`)."
  - "Commit your setup work (Conventional Commits): stage only the files you created or changed, by explicit path (`git add <paths>`, never `git add -A` or `git add .`), check `git status` before committing, and never include `.ccpr-state/` or `.ccpr-docs/project/plan.md` (`ccpr step done` commits the plan)."
  - "Add only your sections; keep the others untouched. Unknowns become `## Open Questions` entries, never invented."
---
Make the project buildable and testable:

- repository layout for the chosen stack;
- a CI pipeline as described in the architecture;
- linter wired;
- local development setup, documented briefly (a README section is fine).

The test runner and the smoke test are set up by the `test-env/ensure` step
that follows this one; propose the `tests` command anyway.

Run each proposed command except `tests` exactly as you will propose it,
from the repository root, and record its exit code. Every command you ran
must exit 0; the `test-env/ensure` step runs `tests`.

Then add to `.ccpr-docs/project/plan.md`:

- `## Setup`: what you set up and where, and the PROPOSED `commands` for
  `ccpr.config.yml` as a name -> command list. `tests` is always in the
  map; add `lint` etc. where they exist. Give the exit code each returned
  when you ran it (none for `tests`).
- `## Open Questions`: anything unresolved, or "none".
