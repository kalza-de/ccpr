---
id: close-clear
agent: orchestrator
constraints:
  - "Close an item only when every condition of 'What is clear' in this phase's manifest holds."
  - "Write nothing for an item with the verdict `PARTLY` or `CURRENT`; a note on a `PARTLY` item is offered only in `walk-through`."
  - "Write the state only; never an epic or a milestone."
  - "Resolve no inbox entry in this run."
---
Close the clear items. Performed by the orchestrator directly.

1. Read `verdicts.md` in `<scratch>/<run>-backlog/` (the directory the `collect` step created). If the file is gone, for example in a new session, stop and tell the human that they can end the run with `ccpr runs abandon <run> --reason <why>` and then start `backlog-review` again with `ccpr runs start backlog-review`, and that the new start needs an empty inbox, so findings filed during this run go through inbox triage first. If that start is refused with `cannot read <path> -- repair it, then start again`, repair that path with the human first, because inbox triage cannot read it either. A start refused with `found an invalid entry <paths> -- see why with ...` needs the same: run the `ccpr check` command it names for the reason, then repair or delete that file with the human first, because inbox triage does not list an invalid file. Do not guess the verdicts and do not check the items again. Closes already made stay closed after `ccpr runs abandon`; tell the human which of them you still know.
2. Run `ccpr item list --json` now, not from the item files of the `collect` step, which may be hours old. This fresh listing is the source of the item text, of the state `resolved` check and of the state each item has before this run closes it.
   - If the fresh listing fails, stop before any write, show the human the message and run step 2 again after the repair.
   - For a message that names an item (`has no ccpr mapping` or `has more than one value in`), the repair is the one in step 1 of `collect`.
   - A repair in `ccpr.config.yml` needs no abandon of the run here, because this phase is not read-only, so unlike in `collect` no new start is needed.
   - Then take each item by the rows of this table that fit. Rows 1 to 3 are about the previous state, rows 4 to 7 about the action, and an item can fit one row of each. Rows 2 and 3 apply to every item the `collect` step kept, whether it is proposed for closing or not. A recorded action is a close, `no write, already <state>`, `no write, state could not be read` or a collected record, not the previous state and not a verdict. The collected record is the record that an item is collected, not the answer the human gave in `walk-through`.

   | Row | What `verdicts.md` already records for the item in this run | What the fresh listing shows | What this step does and records |
   |---|---|---|---|
   | 1 | A previous state | Any | Nothing is overwritten: the previous state stays when step 2 runs again. |
   | 2 | No previous state | The item, with its state | Record that state in `verdicts.md` as its previous state. |
   | 3 | No previous state | A kept item that is missing from the fresh listing and so has no state there | Record its previous state in `verdicts.md` as `unknown`. If the item is proposed for closing, row 5 also applies; if it is not proposed for closing, this step writes and records nothing more for it. |
   | 4 | An action | Any | Nothing is overwritten: the action stays when step 2 runs again, also in a new session that finds `verdicts.md`. |
   | 5 | No action | An item proposed for closing that is missing from the fresh listing | Collect it, recorded as collected in `verdicts.md` with the reason that it is missing from the fresh listing, and do not close it. |
   | 6 | No action | An item proposed for closing that a person closed during the run, so that the fresh listing shows it as `done` or `wont-do` | Write nothing and propose it no longer. Record in `verdicts.md` the action `no write, already <state>` for it. The item is not collected. |
   | 7 | No action | An item not proposed for closing (verdict `PARTLY` or `CURRENT`) that a person closed during the run, so that the fresh listing shows it as `done` or `wont-do` | Write nothing. Record in `verdicts.md` the action `no write, already <state>` for it, as in row 6. |

3. Take the items still proposed for closing. An item that already has an action recorded in `verdicts.md` in this run (row 4 of the table in step 2) is not taken again in steps 3 to 5, so no second collected record is written for it. A close that failed in step 6 is not tried again here; the walk-through takes the item to the human. For each remaining item, check the conditions of 'What is clear' in this phase's manifest: the open decision and the waiting note in the item text (read from the fresh listing of step 2, not from the item files of `collect`), the open runs in `ccpr runs --json`, and the state `resolved` in the fresh listing. An item that fails a condition, or where you are in doubt, is collected; record it as collected in `verdicts.md` right away, with the condition it failed.
4. Of the items still proposed after step 3, close those that are not epics first. Run `ccpr item set <id> --state done` for `DONE` and `ccpr item set <id> --state wont-do` for `SUPERSEDED`. Right after each close, record it in `verdicts.md`: the item and the action `closed as done` or `closed as wont-do`.
5. Then take the epics still proposed, after step 4, and read the children's states of each with `ccpr item list --epic <id> --json`. An epic with at least one child and every child `done` or `wont-do` is closed the same way as in step 4, and the close is recorded in `verdicts.md` as in step 4. An epic with no children is collected, not closed; record it as collected in `verdicts.md` right away, with the reason `no children`. If that listing fails for an epic, the epic is collected, not closed; record it as collected in `verdicts.md` right away, with the reason that its children could not be listed. Any other epic is collected; record it as collected in `verdicts.md` right away, with the condition it failed.
6. A close that fails is reported to the human and the item is collected; record it as collected in `verdicts.md`. Do not retry it.
