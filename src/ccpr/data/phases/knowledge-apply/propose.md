---
id: propose
agent: orchestrator
constraints:
  - "The human decides every change; never decide for them."
  - "Show the full text before and after of every change, never a summary of it."
  - "Ask only through the interactive selection, at most 4 questions per call and at most 3 options per question."
---
Show the proposed changes and take the human's decisions. Performed by the orchestrator directly. The directory `<scratch>/<run>-knowledge/` and its `verdicts.md` are the ones the `check` step of `knowledge-check` created. The writes of this step, in order: the text shown to the human (the numbered changes, then the questions), then `decisions.md` in that directory. It writes nothing in the project. Before the first of them, replace each secret value and each piece of personal data in anything you show or write by its role (for example 'the API token', 'the reporter'); a finding keeps its location and kind.

1. Read `verdicts.md`. If it is gone, for example in a new session, stop and tell the human that they can end the run with `ccpr runs abandon <run> --reason <why>` and start again with `ccpr runs start knowledge-review`. Do not guess the verdicts and do not check again.
2. If no human can answer, stop and write nothing: this step never decides.
3. Read `ccpr runs --json`. Tell the human which other open runs have a `worktree`: they do not see the commits of this run until `ccpr runs land` is run in them afterwards.
4. If no unit has a verdict other than `keep`, say so, write `decisions.md` with `none proposed` and stop here.
5. Show the changes file by file, numbered through all files so that a number is unique. For each: the file, the verdict, the full text before, the full text after (a `drop` says `removed`), and the evidence; under a `drop` that rests on `repeated by` an entry of this project, that entry. Keeps are only counted per file. Then, for each agent whose block differs from `stack.md` (a `drift` note) or whose bullets under `### <agent>` are changed by a proposal, one more number: `the block of <agent> is rewritten from stack.md`, with the full block before and after, built from `stack.md` with all proposed changes of that agent, also when `stack.md` itself is right. A proposal on an `## Agent Rules` bullet says that the block of that agent is rewritten with it, and names that number. Every difference between the block and `stack.md` is shown in that number, so that a rewrite brings in nothing the human did not see. A difference may come from a draft the human declined in `specialize/apply` step 2: say so under the number, so that the human can leave it. Show findings about `## Stated` and the constitution as reported only, with no question.
6. Ask one interactive multi-select question per file with changes, at most 4 questions per call and several calls if there are more files. The options are the kinds present in that file, worded as the resulting state: `Corrections (n) are applied`, `Merges (n) are applied`, `Drops (n) are applied`, and for a `MEMORY.md` with a block rewrite `The block is rewritten from stack.md`. Nothing selected means no change in that file. The free-text answer may leave out numbers ("all but 3 and 7") or take single numbers.
7. Write `decisions.md`: for each number, accepted or not, and the file's answer. Show the human the count of accepted changes per file.
