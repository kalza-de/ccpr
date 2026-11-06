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

1. Take every item whose verdict in `verdicts.md` is `DONE` or `SUPERSEDED`. No other item is checked a second time.
2. Start a fresh `code-reviewer` for them, one that took no part in the `check` step.
3. Brief it with the project root, the paths of the item files and the verdict table of this phase's manifest. Do not show it the first verdict or the first reviewer's evidence.

Agent, give a verdict for every item, as in the `check` step: `DONE`, `SUPERSEDED`, `PARTLY`, `CURRENT` or `DECISION`, each with its evidence.

Orchestrator, once the result comes back:

1. Record the second verdict next to the first in `verdicts.md`.
2. If both verdicts are the same closing verdict, the item is proposed for closing.
3. If the verdicts differ in any way, the item is collected for the end.
4. File an out-of-scope finding the reviewer reports into `.ccpr-state/inbox/incoming/` yourself. Resolve no inbox entry in this run.
