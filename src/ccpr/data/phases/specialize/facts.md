---
id: facts
agent: system-architekt
outputs:
  - .ccpr-docs/project/stack.md
constraints:
  - "Stable language and standard-library idioms may come from general knowledge. Anything version-dependent or project-specific must be backed by a file you actually read, otherwise mark it `verify`. Never state it as fact."
  - "No invented rules. `nothing stack-specific for this agent` is a valid result for any agent."
  - "Every fact carries the path it comes from. Read only; the only file you write is .ccpr-docs/project/stack.md."
  - "Keep each agent's draft short: at most 30 lines, so the marked block stays within 40 lines with its markers."
  - "Replace each secret value and each piece of personal data in what you add to the document by its role (for example 'the API token', 'the reporter') before you write it; a finding keeps its location and kind."
---
Write the stack fact sheet and, from it, draft role-specific rules for the
agents that need them. The orchestrator writes the memory files, not you.

**Source.** There are three sources. In a run of the `p3-architecture`
phase, the source is `.ccpr-docs/project/architecture.md`: its `## Stack` and its
key decisions (`## Decisions`, `## Test Strategy`, `## Infrastructure`). In
any other run (`project-setup`), the source is the code: dependency
manifests, language-version files, build/CI/linter configuration. Read
them; do not infer from directory names. The third source is the
`## Stated` section of `.ccpr-docs/project/stack.md`, written by
`specialize/ask`: what the human said about the stack. A stated point is a
statement, not a verified fact; "don't know" is not a fact either.

**Contradictions.** If a fact you found contradicts a stated point, write
the fact in `## Facts` as usual and end its bullet with
`contradicts stated: <the stated point>`. Never overwrite or drop the stated
point, and never decide which of the two is right.

**Greenfield.** The line "greenfield -- no existing code" is written only
if there is no code, no architecture document and no `## Stated` content.
A `## Stated` section whose points are all "don't know" counts as no
`## Stated` content: greenfield applies and no rules are drafted; the
"don't know" answers stay in `## Stated`. Then write `.ccpr-docs/project/stack.md`
with the heading `# Stack` and the line "greenfield -- no existing code";
an existing `## Stated` section is kept verbatim next to that line. Write
no `## Facts`, no `## Agent Rules` and no drafts, and stop. In a
`project-setup` run, greenfield also means there is no architecture
document, and an existing `.ccpr-docs/project/stack.md` that already
has `## Facts` (written by an earlier architecture phase) is not replaced
by the stub: say so in your result and stop, leaving the file as it is.

**No code but stated answers.** A project with no code but stated answers
(no code, no architecture document, a `## Stated` section with at least one answer other
than "don't know") has nothing to find: write no `## Facts`, and draft the `## Agent Rules` from what was stated. Every
such rule is tied to the stated point it rests on and ends with
`(planned)`, because nothing in the project backs it yet. This paragraph overrides the `## Facts` section of the list
below: the file then has no `## Facts` section, not even an empty one.

**The file.** `.ccpr-docs/project/stack.md` is not recreated from scratch. An
existing `## Stated` section is kept verbatim, byte for byte; `## Facts` and
`## Agent Rules` are written around it. Otherwise create it with the
heading `# Stack` and the sections:

- `## Facts`: languages with versions, frameworks and libraries, datastore,
  build/test/lint tooling, CI and hosting, project conventions. One bullet
  per fact, each ending with its source path in parentheses. A fact you
  could not verify in a file is marked `verify`, or left out.
- `## Agent Rules`: one `### <agent>` subsection per target agent, in this
  order, each a DRAFT of the rules that agent gets. Each rule is one short
  line, concrete, and either a stable idiom or tied to a fact above, or,
  without code, tied to a stated point:
  Leave out rules on how an agent behaves under ccpr's guards or limits (for
  example 'Bash denied unexpectedly: drop the path word'). They are not
  knowledge about the project's code: they belong in ccpr's shipped agent
  definitions, or they are a ccpr defect. Do not draft such a rule: name it in
  your result, so that the orchestrator files it as a work item for ccpr (you
  write only `.ccpr-docs/project/stack.md`).
  - `senior-developer`: idioms and pitfalls of this stack to write and test code in it.
  - `code-reviewer`: what to check in a diff of this stack.
  - `qa-tester`: test tooling, conventions, how tests are run and named.
  - `debugger`: how to run, inspect and log the project.
  - `devops`: build, CI and deploy facts.
  - `security-master`: stack-specific risks.

  If there is nothing stack-specific for an agent, write `nothing
  stack-specific for this agent` under its heading and no rules.
