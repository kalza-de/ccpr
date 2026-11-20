---
id: specialize
title: Specialize
tags:
  - specialize
team:
  - system-architekt
inputs: []
outputs:
  - .ccpr-docs/project/stack.md
steps:
  - ask
  - facts
  - apply
exit: []
---
# Specialize phase

Reusable steps, referenced from the phases that know the project's stack
(`setup` from the code, `p3-architecture` from the architecture document)
as `specialize/ask`, `specialize/facts` and `specialize/apply`. Once the
stack is known, the agents that need it get short, role-specific stack rules in their own
Claude Code project memory. Agent definition files are never copied or
edited.

## Where the rules go, and why there

Each rule block goes into `.claude/agent-memory/<agent>/MEMORY.md`. An
agent with `memory: project` (every shipped agent has it) gets the first
200 lines / 25 KB of that file loaded into its context when it starts.
Other files in the directory are not loaded, and whether a subagent reads
`.claude/rules/` or CLAUDE.md is not documented, so neither is used here.
The directory is tracked project content, committed with the project.

## Who does what

- `ask` (orchestrator) asks the human seven fixed questions about the stack
  in one round, prefilled from what is already known, and writes the answers
  as the `## Stated` section of `.ccpr-docs/project/stack.md`. Headless it asks
  and writes nothing.
- `facts` (`system-architekt`) writes the fact sheet `.ccpr-docs/project/stack.md`
  around the `## Stated` section, which it keeps, and, per target agent, a draft block of rules in the same document. It
  writes no memory file.
- `apply` (orchestrator) shows the drafts, gets the human's confirmation,
  writes each confirmed block into the agent's `MEMORY.md` between
  markers and, in the architecture phase of `software-project`, commits
  those memory files; in a `project-setup` run the `commit` step of the
  `setup` phase commits them (`ccpr step done facts` commits
  `.ccpr-docs/project/stack.md`).

Targets: `senior-developer`, `code-reviewer`, `qa-tester`, `debugger`,
`devops`, `security-master`. Concept and planning agents get nothing.

## Exit criteria live in the referencing phase

`exit: []` is deliberate: the phase is only ever entered through its steps
from another phase, so the checks live where the steps are used (the
`p3-architecture` exit criteria, the `project-setup` definition of done).
