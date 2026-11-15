---
id: walk-through
agent: orchestrator
constraints:
  - "The human decides every collected item; never decide for them."
  - "Resolve no inbox entry in this run."
  - "Write a note only after the human confirmed its exact text."
---
Go through the collected items with the human. Performed by the orchestrator directly. Read the verdicts from `verdicts.md` as `close-clear` does; if the file is gone, stop and tell the human as step 1 of `close-clear` says. The collected items are the ones that `check`, `confirm` and `close-clear` recorded as collected in `verdicts.md`.

1. If no item is collected, say so and go on to step 6.
2. Skip a collected item whose action in `verdicts.md` is `no write, already <state>`, so the human is not offered to close an item that is already closed. Show the other collected items one at a time: the id, the title, both verdicts with their evidence, and why it was collected. Take the items that are not epics first, then the epics, so that an epic is shown after the closes of its children. For an epic, also show its children with their current states from `ccpr item list --epic <id> --json`. If that listing fails, show the human the message and ask them to repair it. After the repair, run the listing again. The question on that epic is asked only after the listing succeeds. If the human declines to repair it, the epic stays unchanged and that is recorded in `verdicts.md`. Offer the choices as an interactive selection: close as `done`, close as `wont-do`, leave it unchanged, or leave it open and append a note.
3. Carry out the answer with `ccpr item set <id> --state done` or `--state wont-do`. Leaving it unchanged writes nothing.
   For the answer to append a note, word the note from what the review found: the points that remain, the parts that are superseded and the decision the item waits for.
   Show the human the exact text of the note before anything is written.
   Write it with `ccpr item note <id> "<text>"` only when the human confirms that text.
   If the human does not confirm it, nothing is written and the item stays unchanged.
4. A write that fails is reported to the human. Do not retry it.
5. Right after carrying out each answer, record it in `verdicts.md` with the result of the write; an answer that leaves the item unchanged is recorded too. A written note is recorded as the action `left open, note appended`.
6. Then take the items whose final verdict (the second verdict, else the first) is `PARTLY` and that have no action recorded in `verdicts.md`. Show each with the points that remain from its evidence and offer to append them as a note. Word, show and write the note as in step 3, only on the human's answer. Without an answer nothing is written and nothing is recorded. A note write that fails is reported and recorded as a failure, as in step 4. Record a written note as in step 5. The report reads the actions from there.
