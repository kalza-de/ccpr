---
id: propose
agent: orchestrator
constraints:
  - "The human decides every change; never decide for them. No answer, or nothing selected, means no change; silence is never acceptance."
  - "Every change reaches the human in full: all of them in the changes file, and in the conversation each change that needs thought, each block shown again and every change of a go-through file by file; never a summary of one."
  - "Ask only through the interactive selection, at most 4 questions per call and at most 4 options per question."
---
Show the proposed changes and take the human's decisions. Performed by the orchestrator directly. The directory `<scratch>/<run>-knowledge/` and its `verdicts.md` are the ones the `check` step of `knowledge-check` created. The writes of this step, in order: `changes.md` in that directory, the text shown to the human, then `decisions.md` in that directory. It writes nothing in the project. Before the first of them, replace each secret value and each piece of personal data in anything you show or write by its role (for example 'the API token', 'the reporter'); a finding keeps its location and kind.

1. Read `verdicts.md`. If it is gone, for example in a new session, stop and tell the human that they can end the run with `ccpr runs abandon <run> --reason <why>` and start again with `ccpr runs start knowledge-review`. Do not guess the verdicts and do not check again.
2. If no human can answer, stop and write nothing: this step never decides.
3. Read `ccpr runs --json`. Tell the human which other open runs have a `worktree`: they do not see the commits of this run until `ccpr runs land` is run in them afterwards.
4. If no unit has a verdict other than `keep` and none has a `drift`, say so, write `decisions.md` with `none proposed` and stop here.
5. Number the changes through all files, file by file, so that a number is unique; keeps are only counted per file. For each agent whose block differs from `stack.md` (a `drift` note) or whose bullets under `### <agent>` are changed by a proposal, add one number: `the block of <agent> is rewritten from stack.md`. A proposal on an `## Agent Rules` bullet names the number of its block. Every difference between the block and `stack.md` belongs to that number; it may come from a draft the human declined in `specialize/apply` step 2, and the number says so. Findings about `## Stated` and the constitution are reported only, with no question.
6. Write `changes.md`. Per number: the file, the verdict, the full text before and after (a `drop` says `removed`; a block shows the whole block), the evidence, the `repeated by` entry of a `drop`, and a note where the shown text had something replaced (`replaced` in `verdicts.md`). If the file is gone while `verdicts.md` is there, write it again. Tell the human its absolute path before the first question.
7. A change needs thought when it is:
   - (a) a `drop` of an entry of a rule file or a `MEMORY.md`;
   - (b) a `correct` or `merge` whose proposed text demands less than the entry or entries did, because an obligation, prohibition or condition is missing from it. A changed value, name or pointer is not that. A merge that loses nothing is routine. When you cannot tell, it needs thought;
   - (c) a block that adds or removes a bullet no proposal explains (a `drift` bullet on one side only), is over 40 lines, or has no bullet left.

   Every other change is routine.
8. Lead with the number of changes and files, the path of `changes.md`, and that the human can ask at any time to go through all changes file by file. Then each change that needs thought: number, file, verdict, full text before and after, evidence, and the condition it meets in plain words. Then two packages, `Routine changes (n)` and `Stack blocks (m)`: the counts per file and kind, one line per number (number, file, verdict, first words of the proposed text), and the recommendation to apply it, because `check` verified the evidence of each. Changes that need thought never go into a package; if more than 8 need thought, show and ask 8 at a time, grouped by condition.
9. Ask the changes that need thought, other than blocks: one multi-select question per condition, at most 4 changes each, options worded as the resulting state (`Number 12 is applied`).
10. Ask the routine changes other than blocks as one question: `All routine changes (n) are applied` (recommended), `No routine change is applied`, `I go through the routine changes file by file`.
    - Free text counts only as `all but` or `only` followed by numbers (`3, 7-9`), all in this package. Anything else is asked again with the same options, never interpreted.
    - File by file: show the full text per file, then one multi-select question per file whose options are the kinds present (`Corrections (n) are applied`, `Merges (n) are applied`, `Drops (n) are applied`); a file with one kind also gets `Nothing changes in this file`, and that option together with another is asked again.
    - If the human asks for file by file at any point, it applies to every number not yet decided, those that need thought included. Numbers already answered keep their answer.
11. Decide the blocks last, after every other answer. The final text of a block is its bullets in `stack.md` with the accepted changes of that agent, minus the bullets the human leaves out. A block of the final text that was shown, has a bullet, has at most 40 lines and does not need thought goes into one package question like step 10 (`All blocks are rewritten as shown (m)`, `No block is rewritten`; no file by file). Any other block is asked alone: show its final text in full, say which numbers were declined, and offer `The block is rewritten as shown` (only with a bullet and at most 40 lines), `The block stays as it is`, `The block is removed with its markers`. Free text `leave out <first words of bullets>` shortens the block: show the new text and ask again. The loop ends with the human's choice on the text shown last.
12. Before writing `decisions.md`, check that every number has exactly one line; a number without an answer is `not accepted`. Write `decisions.md`:
    - a line per question with the answer given (the human's own words for free text; `no answer` if none);
    - `## Numbers`: under `### <file>` per file (a block under the `MEMORY.md` of its agent), one line `- <n>: accepted` or `- <n>: not accepted` per number;
    - `## Block texts`: for each accepted block `### <n>`, then `removed`, or its agreed text in a fenced block followed by one line `left out: <first words>` per bullet left out.

    Show the human the count of accepted changes per file, and each block that was declined while bullet changes of its agent were accepted: it keeps its old text and `stack.md` is ahead of it.
