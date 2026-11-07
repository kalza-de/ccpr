# Recipe: backlog-review

Checks every work item that is not `done` or `wont-do` against the current code. It closes the items that are clear and goes through the rest with you at the end.

Related pages: [commands](../commands.md#ccpr-runs-start) (the start refusal), [inbox-triage](inbox-triage.md) (the way out of that refusal), [project-setup](project-setup.md) (the work-item provider), [ending a run](../ending-a-run.md) (abandon, abort).

## When to use it

- The backlog has gone stale: items were fixed along the way or overtaken by later decisions, and nobody can tell without reading each one against the code.

Run it by hand. Nothing starts it for you. It needs a configured work-item provider, so run [project-setup](project-setup.md) first.

## Starting the run

```
ccpr runs start backlog-review
```

The recipe has no work item of its own (`work_item.mode: none`). The items it closes are its output, not its subject.

### The inbox must be empty

The recipe declares `requires: [inbox-empty]`. `ccpr runs start` refuses while an inbox entry is open or a finding waits in `incoming/`. The refusal exits with `1`, writes no run file and makes no commit. It also holds with `--at-phase`, and there is no flag to override it. The message names the open count, the waiting count and the way out:

```
ccpr runs: error: recipe 'backlog-review' starts only with an empty inbox, but 1 open and 0 waiting in incoming/ -- work them off first with `ccpr runs start inbox-triage`
```

Run [inbox-triage](inbox-triage.md), then start `backlog-review` again. The engine does not chain the two. Only the start checks the inbox: findings filed during the run do not block it. A recipe without `requires` starts as before.

The refusal also holds while an inbox directory cannot be read (a symlink, a file instead of a directory, no permission). The message then ends `but cannot read <paths> -- repair it, then start again` and does not send you to inbox triage, because that run could not read the inbox either. Repair the path, then start `backlog-review` again.

The refusal holds as well while a file in `inbox/entries/` is not a valid entry. The message then reads `` but found an invalid entry <paths> -- see why with `ccpr check .ccpr-state/inbox/entries`, repair or delete it, then start again `` and does not send you to inbox triage, because triage does not list an invalid file. When a directory cannot be read as well, the `cannot read` message comes first. Run the `ccpr check` command for the reason, repair or delete the file, then start `backlog-review` again.

## What happens

The recipe has three phases: `backlog-check`, `backlog-apply` and `retro`.

| Step | What happens | You |
| --- | --- | --- |
| `collect` | The orchestrator lists the items with `ccpr item list --json` and keeps every item that is not `done` or `wont-do`. It writes their bodies and the git evidence per item to files outside the project and splits them into batches by topic. Without a usable work-item provider it stops and names `project-setup`. | Nothing |
| `check` | One `code-reviewer` per batch, in parallel, gives each item a verdict with evidence and states what it read. | Nothing |
| `confirm` | The items proposed for closing are split into batches, and one fresh `code-reviewer` per batch, in parallel, checks them a second time, without seeing the first verdict. None of them took part in `check`. A second verdict without evidence for a claim counts as `DECISION`. A differing verdict means the item is collected. | Nothing |
| `close-clear` | Closes the clear items: those that are not epics first, then the epics. | Nothing |
| `walk-through` | Goes through the collected items with you, one at a time, the items that are not epics first, then the epics, and carries out your answer. | Decide each item |
| `report` | Writes `docs/reviews/<run>-backlog.md` and checks it for addresses, hostnames, ports, tokens and logins. | Read it |
| `retro` (own phase) | Reflects on the run and applies 0-3 instincts without asking you. | Read the list at the end |

In the walk-through, an epic is shown with the current states of its children.

An item that got no verdict, or whose reviewer says it did not read it, is checked once more by a new `code-reviewer`. If it still gets no verdict, it is recorded as `DECISION` and the report names that reason.

The `code-reviewer` has no shell and writes no file, by instruction. The orchestrator therefore writes the item bodies and the git evidence and records the returned verdicts, all in a directory outside the project.

### The verdicts

| Verdict | Meaning | Action |
|---|---|---|
| `DONE` | Fully implemented; every acceptance criterion has evidence | Close as `done` if clear |
| `SUPERSEDED` | Premise gone or decision overtaken; the replacing item, ADR or commit is named | Close as `wont-do` if clear |
| `PARTLY` | Part is done; names which points remain | No write, report only |
| `CURRENT` | Still fully valid | No write, report only |
| `DECISION` | Code cannot settle it; names the decision a human must take | Collected for the end |

A verdict without evidence for a claim counts as `DECISION`.

### What is clear

An item is closed without asking only when all of these hold:

- both checkers gave the same closing verdict, `DONE` or `SUPERSEDED`;
- the item has no open human decision and no note that it waits for a person;
- no open run is bound to the item, and its state is not `resolved`, which waits for your acceptance;
- for an epic, it has at least one child and every child is `done` or `wont-do`, counting the closes of this run.

Which items count as waiting for a person is judged from the item text. A doubtful case is collected, not closed.

An item proposed for closing that a person closed during the run, so that the fresh listing shows it as `done` or `wont-do`, gets no write and is not collected, and its action is `no write, already <state>`.

An item proposed for closing that is missing from the fresh listing is collected, and its previous state is `unknown`.

Every other item with a closing or a `DECISION` verdict is collected and you decide it. An item with the verdict `PARTLY` or `CURRENT` gets no write: its state and text stay unchanged, and it appears in the report only.

## How it ends

1. The `backlog-check` gate has only the `read-only` check: it fails if the working tree changed during the phase.
2. The `backlog-apply` gate has two criteria: the report `docs/reviews/<run>-backlog.md` must exist, and a manual one, your confirmation that you decided every collected item, or that none was collected. The orchestrator asks you; see [`ccpr gate`](../commands.md#ccpr-gate).
3. `retro` writes `docs/retros/<run>-retro-0.md`.

## What it leaves behind

- The closed items, each in its new state.
- The report `docs/reviews/<run>-backlog.md`: one row per item with the verdict, the evidence, the previous state and the action. Read it to see every automatic close and the state the item had before it, as in `closed as done, was resolved`, and undo one with `ccpr item set <id> --state <old state>`. An item that was not checked a second time has `none` in place of the second verdict.
- The retro report under `docs/retros/`.

## Pitfalls

- **No inbox entry is resolved in this run.** Findings the reviewers report are filed as usual; inbox triage decides them later.
- **A close that fails is reported, not retried.** The item is collected for the end.
- **The verdicts live outside the project.** If they are gone, for example in a new session, `close-clear` stops and tells you. `walk-through` and `report` stop the same way. `check` stops the same way when the item files are gone, and `confirm` when `verdicts.md` is gone. It does not guess the verdicts and does not check the items again. Closes already made stay closed after the abandon, and the orchestrator names the ones it still knows. You can end the run with `ccpr runs abandon <run> --reason <why>` and start `backlog-review` again. The new start needs an empty inbox, so findings filed during the first run go through [inbox-triage](inbox-triage.md) first.
- **The actions are recorded with the verdicts.** `close-clear` and `walk-through` record each close, each newly collected item and each answer in `verdicts.md` right after the write, and `report` reads the actions from it.
