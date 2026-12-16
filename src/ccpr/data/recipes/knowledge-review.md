---
id: knowledge-review
version: 1
title: Knowledge review
summary: Check the project's rules, agent memory and stack document against the code, and prune what no longer holds with the human.
work_item:
  mode: none
phases:
  - use: knowledge-check
  - use: knowledge-apply
  - use: retro
---
# Knowledge review recipe

Checks what agents are told: the rules in `.claude/rules/` and its subdirectories, the agents' `MEMORY.md` files in `.claude/agent-memory/` and `.ccpr-docs/project/stack.md`. These files mostly grow, and nothing else checks later whether an entry still holds. Three phases: `knowledge-check` gives every entry a verdict with evidence, `knowledge-apply` goes through the changes with the human and commits them, and `retro` closes the run out (the shipped library phase).

## When to use it

Start it by hand: `ccpr runs start knowledge-review`. Nothing in another recipe starts it. Good occasions are after a ccpr upgrade, when a retro reports that a `MEMORY.md` is over its limit, before a release, and when rule files keep growing.

## Rules

- **Nothing changes without the human.** The check phase is read-only. The apply phase writes only the changes the human accepted, and its gate waits for the human's confirmation.
- **A project without some of these files is a valid project.** A missing `stack.md`, agent memory, rules or constitution is recorded as not present, and the run goes on with what exists.
- **The constitution is never changed.** The apply gate fails if `.claude/rules/constitution.md` changes. A stale constitution rule is only reported.
- **`## Stated` in `stack.md` is never changed.** A contradiction with the code is only reported.
- **No work item and no worktree.** `work_item.mode: none`; the changes land on the current branch, one commit per file.
- **It does not need an empty inbox.**

## The report

`knowledge-apply` writes `.ccpr-docs/reviews/<run>-knowledge.md`, named by run id, with the sections `## Summary`, `## Changes`, `## Kept`, `## Not checked`, `## Constitution` and `## Reported for later`. It carries no address, hostname, port, token or login.
