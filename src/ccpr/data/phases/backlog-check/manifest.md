---
id: backlog-check
title: Backlog check
tags:
  - backlog
team:
  - code-reviewer
inputs: []
outputs: []
steps:
  - collect
  - check
  - confirm
exit: []
read_only: true
---
# Backlog check phase

Gives every work item that is not `done` or `wont-do` a verdict against the current code. The phase changes nothing in the project. `read_only: true` adds the engine's `read-only` exit criterion, which fails the gate if the working tree changes during the phase. There are no further exit criteria.

## Who does what

- `collect` (the orchestrator) lists the items, writes their bodies and the git evidence per item to files outside the project, and splits them into batches by topic.
- `check` (`code-reviewer`) returns one verdict with evidence per item. One reviewer takes one batch, and the reviewers run in parallel. The orchestrator compares the verdicts with the kept items: an item without a verdict, or with a verdict without evidence for a claim, gets one re-check, and if that again gives no verdict or no evidence it is recorded as `DECISION`.
- `confirm` (`code-reviewer`) checks every item proposed for closing a second time, without seeing the first verdict. The items are split into batches, and one fresh reviewer per batch runs in parallel, none of which took part in `check`. The orchestrator compares the second verdicts with the items sent to confirm: an item without a second verdict, or with a second verdict without evidence for a claim, gets one re-check by a new reviewer that took part in neither `check` nor the first `confirm` round, and if that again gives no verdict or no evidence the second verdict is recorded as `DECISION`.

`code-reviewer` has no shell and writes no file, by instruction. The orchestrator therefore writes the item bodies and the git evidence, and records the returned verdicts in a file outside the project.

## Verdicts

| Verdict | Meaning | Action |
|---|---|---|
| `DONE` | Fully implemented; every acceptance criterion has evidence | Close as `done` if clear |
| `SUPERSEDED` | Premise gone or decision overtaken; the replacing item, ADR or commit is named | Close as `wont-do` if clear |
| `PARTLY` | Part is done; names which points remain | No state or text write, in the report; a note on the human's answer |
| `CURRENT` | Still fully valid | No state or text write, in the report |
| `DECISION` | Code cannot settle it; names the decision a human must take | Collected for the end |

A verdict without evidence for a claim gets one re-check by a new `code-reviewer` that took no part in that item before. Only if the re-check again gives a verdict without evidence is it recorded as `DECISION`, with the reason `no evidence after a re-check`. An item gets at most one re-check, whatever its cause. The re-check reviewer gets the same briefing and constraints as the first round, for that item only, and is not shown the first verdict.
