---
id: close-clear
agent: orchestrator
constraints:
  - "Close an item only when every condition of 'What is clear' in this phase's manifest holds."
  - "Write nothing for an item with the verdict `PARTLY` or `CURRENT`."
  - "Resolve no inbox entry in this run."
---
Close the clear items. Performed by the orchestrator directly.

1. Read `verdicts.md` in `<scratch>/<run>-backlog/` (the directory the `collect` step created). If the file is gone, for example in a new session, stop and tell the human that they can end the run with `ccpr runs abandon <run> --reason <why>` and then start `backlog-review` again with `ccpr runs start backlog-review`, and that the new start needs an empty inbox, so findings filed during this run go through inbox triage first. Do not guess the verdicts and do not check the items again. Closes already made stay closed after `ccpr runs abandon`; tell the human which of them you still know.
2. Run `ccpr item list --json` now, not from the item files of the `collect` step, which may be hours old. This fresh listing is the source of the state `resolved` check and of the state each item has before this run closes it. Record each item's state from it in `verdicts.md` as its previous state. An item proposed for closing that is missing from the fresh listing has no state there: record its previous state in `verdicts.md` as `unknown`. It is collected, recorded as collected in `verdicts.md` with the reason that it is missing from the fresh listing, and not closed. An item proposed for closing that a person closed during the run, so that the fresh listing shows it as `done` or `wont-do`, gets no write and is no longer proposed. Record in `verdicts.md` the action `no write, already <state>` for it. The item is not collected.
3. Take the items still proposed for closing. For each, check the conditions of 'What is clear' in this phase's manifest: the open decision and the waiting note in the item text, the open runs in `ccpr runs --json`, and the state `resolved` in the fresh listing. An item that fails a condition, or where you are in doubt, is collected; record it as collected in `verdicts.md` right away, with the condition it failed.
4. Of the items still proposed after step 3, close those that are not epics first. Run `ccpr item set <id> --state done` for `DONE` and `ccpr item set <id> --state wont-do` for `SUPERSEDED`. Right after each close, record it in `verdicts.md`: the item and the action `closed as done` or `closed as wont-do`.
5. Then take the epics still proposed, after step 4, and read the children's states of each with `ccpr item list --epic <id> --json`. An epic with at least one child and every child `done` or `wont-do` is closed the same way as in step 4, and the close is recorded in `verdicts.md` as in step 4. An epic with no children is collected, not closed; record it as collected in `verdicts.md` right away, with the reason `no children`. Any other epic is collected; record it as collected in `verdicts.md` right away, with the condition it failed.
6. A close that fails is reported to the human and the item is collected; record it as collected in `verdicts.md`. Do not retry it.
