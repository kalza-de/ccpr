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
2. Run `ccpr item list --json` now, not from the item files of the `collect` step, which may be hours old. This fresh listing is the source of the state `resolved` check and of the state each item has before this run closes it. Record each item's state from it in `verdicts.md` as its previous state.
3. Take the items proposed for closing. For each, check the conditions of 'What is clear' in this phase's manifest: the open decision and the waiting note in the item text, the open runs in `ccpr runs --json`, the state `resolved` in the fresh listing, and for an epic the states of its children with `ccpr item list --epic <id> --json`. An item that fails a condition, or where you are in doubt, is collected; record it as collected in `verdicts.md` right away, with the condition it failed.
4. Close the items that are not epics first. Run `ccpr item set <id> --state done` for `DONE` and `ccpr item set <id> --state wont-do` for `SUPERSEDED`. Right after each close, record it in `verdicts.md`: the item and the action `closed as done` or `closed as wont-do`.
5. Then check the epics against the children's states from `ccpr item list --epic <id> --json`, counting the closes of step 4, and close those that are clear the same way.
6. A close that fails is reported to the human and the item is collected; record it as collected in `verdicts.md`. Do not retry it.
