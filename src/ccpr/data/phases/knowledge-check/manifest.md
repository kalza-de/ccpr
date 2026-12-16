---
id: knowledge-check
title: Knowledge check
tags:
  - knowledge
team:
  - code-reviewer
inputs: []
outputs: []
steps:
  - check
exit: []
read_only: true
---
# Knowledge check phase

Gives every entry of the project's rules, agent memory and `stack.md` a verdict against the current code. The phase changes nothing in the project. `read_only: true` adds the engine's `read-only` exit criterion, which fails the gate if the working tree changes during the phase. There are no further exit criteria.

## Who does what

`code-reviewer` has no shell and writes no file, by instruction. The orchestrator therefore writes the entries and the evidence to files outside the project, and records the returned verdicts there. `code-reviewer` runs one batch per agent, in parallel. The orchestrator then verifies what came back; the human decides later.

## The unit

| What | Unit |
|---|---|
| Rule file (also in a subdirectory of `.claude/rules/`), `MEMORY.md`, `stack.md` | a top-level `- ` bullet with its continuation lines, up to the next bullet of the same level, blank line or heading; a nested bullet belongs to its top-level bullet. YAML frontmatter of a rule file is no unit and is never changed |
| Prose that is not a list | one unit per paragraph; verdict `keep` or `correct` only |
| A bullet of a managed stack block and its twin under `## Agent Rules` in `stack.md` | one unit, checked as a pair; a difference between the two, or a bullet without a twin, is recorded on the unit as `drift` with both texts. It is no verdict and leaves the unit's own verdict as it is |
| `## Stated` in `stack.md`, `.claude/rules/constitution.md` | checked, never changed; only a contradiction is reported |

## Verdicts

| Verdict | Needs | Result |
|---|---|---|
| `keep` | a `path:line` that shows the entry holds | stays |
| `keep`, no evidence either way | what was searched; also for an entry that records a decision or a wish, marked `human-judged` | stays |
| `correct` | the current value with its source `path:line`, and the proposed text | replaces the entry; a value that another file owns (a version, a command, a count) becomes a pointer to that file, not a new copy |
| `merge` | the entries (of one file), the merged text, and which condition of each is kept | replaces the entries |
| `drop` | evidence of one of the three kinds below, covering every condition of the entry | removed |

Evidence a `drop` may use: **repeated by** (the quote and `path:line` of a text that reaches the same reader, see below), **fixed since** (the item id or commit, and the code line that proves it), **premise gone** (the file, field or command no longer exists, with the search shown).

A text counts as `repeated by` only if it reaches the same reader as the entry without being looked up. Who loads what: a rule file, every session and subagent; a `MEMORY.md`, its own agent; the baseline rules and the constitution, every subagent; a step document, the agent of that step during the step; the package's orchestrator brief, the orchestrator only. The handbook, an ADR, `stack.md` and any other document are loaded by nobody. So the orchestrator brief does not replace an entry in a subagent's `MEMORY.md`, and a document does not replace a rule: that entry stays, or `correct` shortens it to a pointer to the text if the human accepts it.

Age and an old incident are never evidence. An entry that is only partly covered is a `correct` that shortens it, not a `drop`. Where there is no evidence either way, the entry stays.
