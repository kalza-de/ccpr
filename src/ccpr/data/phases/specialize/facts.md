---
id: facts
agent: system-architekt
outputs:
  - docs/project/stack.md
constraints:
  - "Stable language and standard-library idioms may come from general knowledge. Anything version-dependent or project-specific must be backed by a file you actually read, otherwise mark it `verify`. Never state it as fact."
  - "No invented rules. `nothing stack-specific for this agent` is a valid result for any agent."
  - "Every fact carries the path it comes from. Read only; the only file you write is docs/project/stack.md."
  - "Keep each agent's draft short: at most 30 lines, so the marked block stays within 40 lines with its markers."
---
Write the stack fact sheet and, from it, draft role-specific rules for the
agents that need them. The orchestrator writes the memory files, not you.

**Source.** In a run of the `p3-architecture` phase, the source is
`docs/project/architecture.md`: its `## Stack` and its key decisions
(`## Decisions`, `## Test Strategy`, `## Infrastructure`). In any other
run (`project-setup`), the source is the code: dependency manifests,
language-version files, build/CI/linter configuration. Read them; do not
infer from directory names.

**Greenfield.** If there is no code and no architecture document to
read, write `docs/project/stack.md` with the heading `# Stack` and exactly
one line, "greenfield -- no existing code", and stop. There are no sections
and no drafts. In a `project-setup` run, greenfield also means there is no
architecture document, and an existing `docs/project/stack.md` that already
has `## Facts` (written by an earlier architecture phase) is not replaced
by the stub: say so in your result and stop, leaving the file as it is.

Otherwise create `docs/project/stack.md` with the heading `# Stack` and two
sections:

- `## Facts`: languages with versions, frameworks and libraries, datastore,
  build/test/lint tooling, CI and hosting, project conventions. One bullet
  per fact, each ending with its source path in parentheses. A fact you
  could not verify in a file is marked `verify`, or left out.
- `## Agent Rules`: one `### <agent>` subsection per target agent, in this
  order, each a DRAFT of the rules that agent gets. Each rule is one short
  line, concrete, and either a stable idiom or tied to a fact above:
  - `senior-developer`: idioms and pitfalls of this stack to write and test code in it.
  - `code-reviewer`: what to check in a diff of this stack.
  - `qa-tester`: test tooling, conventions, how tests are run and named.
  - `debugger`: how to run, inspect and log the project.
  - `devops`: build, CI and deploy facts.
  - `security-master`: stack-specific risks.

  If there is nothing stack-specific for an agent, write `nothing
  stack-specific for this agent` under its heading and no rules.
