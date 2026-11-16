---
id: confirm
agent: code-reviewer
model: opus
constraints:
  - "You do not write files, by instruction: return the verdicts as your result."
  - "Begin your result with what you read: the files, commits and item files you opened."
  - "Decide every item yourself from the item file and the code; give evidence for every claim, and where you have none, say so in the verdict instead of turning the claim into `DECISION`."
---
Orchestrator, before delegating this step:

1. Take every item whose verdict in `verdicts.md` is `DONE` or `SUPERSEDED`. If `verdicts.md` or `all-items.md` is gone, for example in a new session, stop and tell the human as step 1 of `close-clear` says. No other item is checked a second time.
2. Split these items into batches of at most 10 items each.
3. Start one fresh `code-reviewer` per batch, all in parallel, none of which took part in the `check` step.
4. Brief each with the project root, the paths of the item files of its batch and the verdict table of this phase's manifest. Also give each the path of `all-items.md`. Do not show any of them the first verdict or the evidence of the first reviewers.

Agent, give a verdict for every item of your batch, as in the `check` step: `DONE`, `SUPERSEDED`, `PARTLY`, `CURRENT` or `DECISION`, each with its evidence.

Also report an open decision or a note in the item text that it waits for a person, whatever the verdict, as step 7 of the agent part of `check` says.

Orchestrator, once the results come back:

1. Record each second verdict next to the first in `verdicts.md`. Record the reviewer's report of an open decision or of a note on a waiting person next to the second verdict.
2. Compare the recorded second verdicts with the items sent to confirm. An item with no second verdict, or whose reviewer says it did not read it, gets one re-check by a new `code-reviewer` that took part in neither `check` nor the first `confirm` round and is not shown the first verdict or the evidence. If that gives no verdict either, record the second verdict as `DECISION` with the reason `no verdict after a re-check`.
3. A second verdict without evidence for a claim gets one re-check by a new `code-reviewer` that took part in neither `check` nor the first `confirm` round and is not shown the first verdict or the evidence. If that again gives a verdict without evidence, record the second verdict as `DECISION` with the reason `no evidence after a re-check`. An item gets at most one re-check, whatever its cause, a missing second verdict or a second verdict without evidence. A re-check that again returns no verdict or no evidence makes the second verdict `DECISION`, and there is never a second re-check.
   The reason of that `DECISION` names the outcome of the re-check, whatever the cause of the re-check: `no verdict after a re-check` when the re-check gave no verdict, `no evidence after a re-check` when it gave a verdict without evidence. The re-check reviewer is a new `code-reviewer` with the same briefing and constraints as the first `confirm` round, for that item only, and is not shown the first verdict, so that its answer is independent.
4. If both verdicts are the same closing verdict, the item is proposed for closing.
5. If the verdicts differ in any way, the item is collected for the end. Record it as collected in `verdicts.md` right away, with the reason that the verdicts differ.
6. File an out-of-scope finding a reviewer reports into `.ccpr-state/inbox/incoming/` yourself. Resolve no inbox entry in this run.
