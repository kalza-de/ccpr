---
id: inbox-sight
title: Inbox sight
tags:
  - inbox
team:
  - project-planner
  - security-master
inputs: []
outputs: []
may_change:
  - .claude/rules/**
steps:
  - ingest
  - sight
  - decide
  - transfer
exit:
  - type: inbox
  - type: manual
    check: "The human confirmed the decision for every entry"
---
# Inbox sight phase

Works off the findings agents filed outside their own assignment (see
the inbox in the README): every entry ends up as a work item, an
instinct, a constitution rule or a rejection, decided by the human. Nothing is fixed here: a
standalone run has no running phase a fix could fit into, so a fix
becomes a bug item that goes through the `bugfix` recipe.

## Targets

- **Work item**: `ccpr item add`. Deferring is a work item with low
  priority; there is no fourth status.
- **Instinct**: written by the mechanism of `retro/reflect`.
- **Constitution rule**: a rule the human confirms, written into
  `.claude/rules/constitution.md` (next free id, own commit). Only the
  human decides it; nothing here proposes it to the file on its own.
- **Rejected**: no action, with a reason.

## Team

The team is consulted, never the decider. `security-master` looks at
entries of kind `security` or severity `high`, `project-planner` cuts
the work items. The steps themselves are the orchestrator's: only it
talks to the human and only it may run `ccpr inbox resolve`.

## Exit

The `inbox` criterion fails while any entry is open or a finding waits
in `incoming/` (a late one, e.g. filed by `security-master` during `sight`),
and lists the open ids and the number waiting. It also fails while an inbox
directory cannot be read (a symlink, a file instead of a directory, no
permission) and then starts with `cannot read <path> -- repair it`.
It also fails while a file in `incoming/` is stuck (a directory, a symlink, a FIFO, no read permission) and then names it.
A file in `entries/` that is not a valid entry fails it too, and the detail then names it:
`` invalid entry <paths> -- see why with `ccpr check .ccpr-state/inbox/entries`, then repair or delete it ``.
The `manual` criterion is the human's confirmation that every
decision is theirs. No report: each decision lives in its entry's
`reference` or `reason`, which `ccpr inbox --all --json` shows until
`ccpr cleanup` removes the closed entry (the text output shows neither).
