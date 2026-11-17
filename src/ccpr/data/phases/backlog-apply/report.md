---
id: report
agent: orchestrator
outputs:
  - docs/reviews/{run}-backlog.md
constraints:
  - "Name items by id and repository files by repository-relative path."
  - "Before the report is committed, check it for addresses, hostnames, ports, tokens and logins, and remove what you find."
---
Write `docs/reviews/<run>-backlog.md` (the run id is `ccpr status --json`'s `run` field). Performed by the orchestrator directly. Take the verdicts from `verdicts.md` as `close-clear` does; if the file is gone, stop and tell the human as step 1 of `close-clear` says.

1. Write one table row for every checked item: the id, both verdicts, the evidence, the previous state and the action. An item that was not checked a second time has `none` in place of the second verdict. The previous state is the state `close-clear` recorded in `verdicts.md` from its fresh listing. Take the action of each row from `verdicts.md` too, where `close-clear` and `walk-through` recorded it. An item whose final verdict (the second verdict, else the first) is `PARTLY` or `CURRENT` and that has no action recorded in `verdicts.md` gets `no state or text write`; an item collected for differing verdicts keeps the action the walk-through recorded. The action of a close, also of a close from `walk-through`, names the previous state, as in `closed as done, was resolved`. A close of an item whose previous state is `unknown` reads `closed as done, was unknown`. The action is `closed as done`, `closed as wont-do`, `no state or text write` for `PARTLY` and `CURRENT` without a recorded action, `no write, already <state>` for an item a person closed during the run, `left open, note appended` for an item whose note `walk-through` wrote, `no write, state could not be read` for an item whose current state `walk-through` could not read, or what the human decided for a collected item. The action column records only what the verdict led to: a state write, a note or no write; an epic or milestone change of the item stands in its own section below. For `PARTLY`, the evidence names the points that remain. For a verdict recorded as `DECISION` because it got no verdict or no evidence after a re-check, in `check` or in `confirm`, the evidence names that reason.
2. Write the rows so that every automatic close can be read and undone with `ccpr item set --state`. Undo a `left open, note appended` row by editing the item body and removing the appended entry, the last dated line, for example with `ccpr item set <id> --body-file <file>`.
3. After the table, write four sections, always present, in this order, with exactly these headings: `## Without an epic`, `## Under a closed epic`, `## Without a milestone` and `## In a released milestone`. Take the cases and the actions from `verdicts.md`, where `assign` recorded them.
   - Write one row per item: the id, the previous value and the action. The action is `set to <value>, was <previous>`, `left unchanged`, `not offered`, or the failed write.
   - A case without items says `none`. A case whose check did not run says `not checked`.
   - A case that `verdicts.md` records as `switched off: backlog_review.ask_without_milestone is false` has no item rows; its section is one sentence that says the case is switched off by `backlog_review.ask_without_milestone`.
   - Name the undo for `set to` rows only: `ccpr item set <id> --parent <previous>` or `ccpr item set <id> --milestone "<previous>"`, and `ccpr item set <id> --clear-parent` or `ccpr item set <id> --clear-milestone` where the previous value was none.
   - The previous value of a `left unchanged` row is the current value that `assign` recorded with the item.
   - A case that was not offered says why in one sentence, taken from the `not offered: <reason>` that `assign` recorded in `verdicts.md`. It still gets one row per item, with the action `not offered`, next to that sentence. The previous value of a `not offered` row is the current value that `assign` recorded with the item. Use `left unchanged` only for an answer that left the items unchanged.
4. Search the report for addresses, hostnames, ports, tokens and logins. Remove each hit before the report is committed.
