---
id: confirm
agent: code-reviewer
model: opus
constraints:
  - "You do not write files, by instruction: return the verdicts as your result."
  - "Begin your result with what you read: the files, commits and item files you opened."
  - "Decide every item yourself from the item file and the code; a verdict without evidence for a claim counts as `DECISION`."
---
Orchestrator, before delegating this step:

1. Take every item whose verdict in `verdicts.md` is `DONE` or `SUPERSEDED`. If `verdicts.md` is gone, for example in a new session, stop and tell the human as step 1 of `close-clear` says. No other item is checked a second time.
2. Split these items into batches small enough for one reviewer to read every item and its evidence.
3. Start one fresh `code-reviewer` per batch, all in parallel, none of which took part in the `check` step.
4. Brief each with the project root, the paths of the item files of its batch and the verdict table of this phase's manifest. Do not show any of them the first verdict or the first reviewer's evidence.

Agent, give a verdict for every item of your batch, as in the `check` step: `DONE`, `SUPERSEDED`, `PARTLY`, `CURRENT` or `DECISION`, each with its evidence.

Orchestrator, once the result comes back:

1. Record the second verdict next to the first in `verdicts.md`.
2. Record a second verdict without evidence for a claim as `DECISION`.
3. If both verdicts are the same closing verdict, the item is proposed for closing.
4. If the verdicts differ in any way, the item is collected for the end.
5. File an out-of-scope finding the reviewer reports into `.ccpr-state/inbox/incoming/` yourself. Resolve no inbox entry in this run.
