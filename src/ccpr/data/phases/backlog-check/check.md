---
id: check
agent: code-reviewer
model: opus
constraints:
  - "You do not write files, by instruction: return the verdicts as your result."
  - "Begin your result with what you read: the files, commits and item files you opened."
  - "A verdict is one of `DONE`, `SUPERSEDED`, `PARTLY`, `CURRENT` or `DECISION`, and every claim in it names its evidence; where you have none, say so in the verdict instead of turning the claim into `DECISION`."
---
Orchestrator, before delegating this step:

1. Start one `code-reviewer` per batch, all in parallel. If the item files of the `collect` step or `all-items.md` are gone, for example in a new session, stop and tell the human as step 1 of `close-clear` says.
2. Brief each with the project root, the paths of the item files of its batch, the verdict table of this phase's manifest and the wording of the constraints above. Also give each the path of `all-items.md`.

Agent, check every item of your batch against the current code:

1. Read the item file, then the code, tests and documents it names, and decide each acceptance criterion from what is there.
2. For `DONE`, give evidence for every acceptance criterion.
3. For `SUPERSEDED`, name the replacing item, ADR or commit.
4. For `PARTLY`, name the points that remain.
5. For `DECISION`, name the decision a human must take.
6. If the code cannot settle a claim, the verdict is `DECISION`. The code cannot settle a claim when its answer lies outside the repository, such as a choice only a person can make; a claim the code could answer but for which you found nothing is a claim without evidence, not `DECISION`. `DECISION` means a human must decide; a verdict without evidence is not `DECISION` by itself, it gets the re-check of the orchestrator.
   Where you have no evidence for a claim, say so in the verdict instead of turning the claim into `DECISION`.
7. Report an open decision or a note in the item text that it waits for a person, whatever the verdict.
8. For the state of an item that the item file names in `depends_on` or in its text, read `all-items.md`, which lists all items; the item files hold the kept items only.

Orchestrator, once the results come back:

1. Record each verdict in `<scratch>/<run>-backlog/verdicts.md` (the directory the `collect` step created), one row per item with the verdict, the evidence and the reviewer's note on a waiting person.
2. Compare the recorded verdicts with the item list that `collect` kept. An item with no verdict, or whose reviewer says it did not read it, gets one re-check by a new `code-reviewer`. If that gives no verdict either, record the item as `DECISION` with the reason `no verdict after a re-check`.
3. A verdict without evidence for a claim gets one re-check by a new `code-reviewer` that took no part in that item before. If that again gives a verdict without evidence, record the item as `DECISION` with the reason `no evidence after a re-check`. An item gets at most one re-check, whatever its cause, a missing verdict or a verdict without evidence. A re-check that again returns no verdict or no evidence makes the item `DECISION`, and there is never a second re-check.
   The reason of that `DECISION` names the outcome of the re-check, whatever the cause of the re-check: `no verdict after a re-check` when the re-check gave no verdict, `no evidence after a re-check` when it gave a verdict without evidence. The re-check reviewer is a new `code-reviewer` with the same briefing and constraints as the first round, for that item only, and is not shown the first verdict, so that its answer is independent.
4. File an out-of-scope finding a reviewer reports into `.ccpr-state/inbox/incoming/` yourself. Resolve no inbox entry in this run.
5. An item recorded as `DECISION` is collected for the end; record it as collected in `verdicts.md` right away, with the reason that its verdict is `DECISION`.
