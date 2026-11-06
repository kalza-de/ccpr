---
id: backlog-apply
title: Backlog apply
tags:
  - backlog
team: []
inputs: []
outputs:
  - docs/reviews/{run}-backlog.md
steps:
  - close-clear
  - walk-through
  - report
exit:
  - type: artifact
    path: docs/reviews/{run}-backlog.md
  - type: manual
    check: "The human confirmed that every collected item was decided by them, or that none was collected"
---
# Backlog apply phase

Carries out the clear closes, goes through the collected items with the human, carries out their answers and writes the report. The orchestrator does all of it directly; the phase has no team.

## What is clear

An item is closed without asking only when all of these hold:

- both checkers gave the same closing verdict, `DONE` or `SUPERSEDED`;
- the item has no open human decision and no note that it waits for a person;
- no open run is bound to the item, and its state is not `resolved`, which waits for the human's acceptance;
- for an epic, it has at least one child and every child is `done` or `wont-do`, counting the closes of this run.

Which items count as waiting for a person is judged from the item text. A doubtful case is collected, not closed.

## What is collected

Every other item with a closing or a `DECISION` verdict is collected for the end and decided by the human. An item with the verdict `PARTLY` or `CURRENT` gets no write: its state and text stay unchanged, and it appears in the report only.

## Order

Items that are not epics are closed first, then the epics, so that an epic sees the closes of its children. The walk-through takes the collected items in the same order.
