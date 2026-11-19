---
id: backlog-review
version: 1
title: Backlog review
summary: Check every open work item against the current code, close the clear ones and go through the rest with the human.
work_item:
  mode: none
requires:
  - inbox-empty
phases:
  - use: backlog-check
  - use: backlog-apply
  - use: retro
---
# Backlog review recipe

Checks every work item that is not `done` or `wont-do` against the current code. Backlogs go stale: items get fixed along the way or are overtaken by later decisions. Three phases: `backlog-check` gives every item a verdict, `backlog-apply` closes the clear items and goes through the rest with the human, and `retro` closes the run out (the shipped library phase, see the manifest of the `retro` phase).

## When to use it

Start it by hand when the backlog may have gone stale: `ccpr runs start backlog-review`. Nothing in another recipe starts it.

## Rules

- **It starts only with an empty inbox.** The recipe declares `requires: [inbox-empty]`. `ccpr runs start` refuses while an inbox entry is open or a finding waits in `incoming/`. The refusal also holds with `--at-phase`. The message names the open and the waiting count and `ccpr runs start inbox-triage` as the way out. Run the inbox triage first, then start this recipe again; the engine does not chain the two. The same start is refused while an inbox directory cannot be read: the message then names the path and says to repair it and start again, not to run inbox triage. The start is also refused while a file in `entries/` is not a valid entry: the message then says it found an invalid entry, names the file, points to `ccpr check .ccpr-state/inbox/entries` for the reason and says to repair or delete the file and start again, and it does not name inbox triage either. When a directory cannot be read as well, the `cannot read` message comes first.
- **Findings filed during the run do not block it.** Only the start checks the inbox.
- **No inbox entry is resolved in this run.** Inbox triage does that.
- **Clear means two checkers agree.** A second, independent `code-reviewer` checks every item proposed for closing. Only on agreement is the item closed without asking.
- **Everything unclear is collected for the end.** The human decides each collected item; the run never decides for them.
- **Partly done and current items get no state or text write.** Their state and text stay unchanged, so it stays clear what is to do. They appear in the report. The one exception is a note: the walk-through offers to append the remaining points of a `PARTLY` item as a note, and a collected item can be left open with a note, each written with `ccpr item note` only on the human's answer.
- **An epic or a milestone is written only on the human's answer.** The step `assign` offers them after the walk-through, a verdict never leads to such a write, and the automatic close writes the state only.
- **No work item for the run itself.** `work_item.mode: none`: the items it closes are its output, not its subject.

## The report

`backlog-apply` writes `.ccpr-docs/reviews/<run>-backlog.md`, named by run id. It has one row per item with the verdict, the evidence, the previous state and the action, so that every automatic close can be read and undone with `ccpr item set --state`. It also has four sections for the epic and milestone cases: `## Without an epic`, `## Under a closed epic`, `## Without a milestone` and `## In a released milestone`. Each has one row per item with its previous value and the action, so that every assignment can be undone with `ccpr item set`. It carries no address, hostname, port, token or login.
