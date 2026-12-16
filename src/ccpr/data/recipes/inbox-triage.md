---
id: inbox-triage
version: 1
title: Inbox triage
summary: Work off the open inbox entries; each becomes a work item, an instinct, a constitution rule or a rejection.
work_item:
  mode: none
phases:
  - use: inbox-sight
  - use: retro
dod:
  - type: inbox
---
# Inbox triage recipe

Started by hand when findings have piled up in the inbox. One phase,
`inbox-sight`, ingests, groups and proposes; the human decides per
entry; the orchestrator carries it out. Then `retro` closes the run
(see the manifest of the `retro` phase).

## Rules

- **The human decides.** The team and the orchestrator propose.
- **Four targets only: work item, instinct, constitution rule, rejected.**
  A constitution rule is written by the orchestrator into
  `.claude/rules/constitution.md` once the human confirmed it, in its own
  commit; the entry is resolved with that commit. No immediate
  fix: a fix becomes a bug item that goes through `bugfix`. Deferring is
  a work item with low priority.
- **No report.** Each decision is recorded in its entry (`reference` or
  `reason`, read back with `ccpr inbox --all --json` until `ccpr cleanup`
  removes the closed entry; the text output shows neither).
- **No work item for the run itself** (`work_item.mode: none`); the items
  it creates are its output, not its subject.

The definition of done is the same check as the phase's exit: no entry is
open.
