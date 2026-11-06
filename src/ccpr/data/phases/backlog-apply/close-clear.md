---
id: close-clear
agent: orchestrator
constraints:
  - "Close an item only when every condition of 'What is clear' in this phase's manifest holds."
  - "Write nothing for an item with the verdict `PARTLY` or `CURRENT`."
  - "Resolve no inbox entry in this run."
---
Close the clear items. Performed by the orchestrator directly.

1. Read `verdicts.md` in `<scratch>/<run>-backlog/` (the directory the `collect` step created). If the file is gone, for example in a new session, stop and tell the human that they can end the run with `ccpr runs abandon <run> --reason <why>` and then start `backlog-review` again with `ccpr runs start backlog-review`, and that the new start needs an empty inbox, so findings filed during this run go through inbox triage first. Do not guess the verdicts and do not check the items again.
2. Take the items proposed for closing. For each, check the conditions of 'What is clear' in this phase's manifest: the open decision and the waiting note in the item text, the open runs in `ccpr runs --json`, the state `resolved`, and for an epic the states of its children with `ccpr item show`. An item that fails a condition, or where you are in doubt, is collected.
3. Close the items that are not epics first. Run `ccpr item set <id> --state done` for `DONE` and `ccpr item set <id> --state wont-do` for `SUPERSEDED`.
4. Then check the epics against the children's states, counting the closes of step 3, and close those that are clear the same way.
5. A close that fails is reported to the human and the item is collected. Do not retry it.
