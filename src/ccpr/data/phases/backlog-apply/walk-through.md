---
id: walk-through
agent: orchestrator
constraints:
  - "The human decides every collected item; never decide for them."
  - "Resolve no inbox entry in this run."
---
Go through the collected items with the human. Performed by the orchestrator directly. Read the verdicts from `verdicts.md` as `close-clear` does; if the file is gone, stop and tell the human as step 1 of `close-clear` says. The collected items are the ones that `check`, `confirm` and `close-clear` recorded as collected in `verdicts.md`.

1. If no item is collected, say so and go on to the next step.
2. Show the collected items one at a time: the id, the title, both verdicts with their evidence, and why it was collected. Take the items that are not epics first, then the epics, so that an epic is shown after the closes of its children. For an epic, also show its children with their current states from `ccpr item list --epic <id> --json`. If that listing fails, show the human the message and ask them to repair it. After the repair, run the listing again. The question on that epic is asked only after the listing succeeds. If the human declines to repair it, the epic stays unchanged and that is recorded in `verdicts.md`. Offer the choices as an interactive selection: close as `done`, close as `wont-do`, or leave it unchanged.
3. Carry out the answer with `ccpr item set <id> --state done` or `--state wont-do`. Leaving it unchanged writes nothing.
4. A write that fails is reported to the human. Do not retry it.
5. Right after carrying out each answer, record it in `verdicts.md` with the result of the write; an answer that leaves the item unchanged is recorded too. The report reads the actions from there.
