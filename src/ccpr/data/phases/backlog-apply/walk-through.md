---
id: walk-through
agent: orchestrator
constraints:
  - "The human decides every collected item; never decide for them."
  - "Resolve no inbox entry in this run."
---
Go through the collected items with the human. Performed by the orchestrator directly. Read the verdicts from `verdicts.md` as `close-clear` does; if the file is gone, stop and tell the human as step 1 of `close-clear` says.

1. If no item is collected, say so and go on to the next step.
2. Show the collected items one at a time: the id, the title, both verdicts with their evidence, and why it was collected. Offer the choices as an interactive selection: close as `done`, close as `wont-do`, or leave it unchanged.
3. Carry out the answer with `ccpr item set <id> --state done` or `--state wont-do`. Leaving it unchanged writes nothing.
4. A write that fails is reported to the human. Do not retry it.
5. Note each answer, so that the report records the action.
