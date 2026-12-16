---
id: ask
agent: orchestrator
---
Ask the human about the project's stack before `specialize/facts` reads the code or the architecture
document, so that `specialize/facts` has a third source and can
mark where it contradicts the human. Performed by the orchestrator directly.

**Headless.** If there is no human to ask (a run driven by a job or a
service, without a session), nothing is asked and nothing is written; the
step is done as it is. This step declares no `outputs`, so finishing it
without a file is valid.

**The points.** A fixed list of exactly seven points, no more and no fewer:

1. languages and versions
2. frameworks and defining libraries
3. data storage
4. test, lint and format tools
5. build, CI and hosting
6. conventions and no-gos
7. what is legacy and what is target

**One round.** One round: all seven points are shown at once, each
prefilled, and the human answers once.

- In `project-setup`, the prefill is what `ccpr config detect` found (the
  output of the setup phase's `detect` step). A point detection knows
  nothing about is shown as empty.
- In `p3-architecture`, the prefill is what `.ccpr-docs/project/architecture.md`
  states (its `## Stack`, `## Decisions`, `## Test Strategy` and
  `## Infrastructure`). A point it does not state is shown as empty.

The human confirms everything with one answer or corrects single points. A
point may also be answered with "don't know": "don't know" is a valid
answer and is recorded as "don't know", never filled in from a guess. Do not
ask follow-up questions; the round is over after the answer.

**Writing.** Before you write the answers, replace each secret value and each piece of personal data in them by its role (for example 'the API token', 'the reporter'); a finding keeps its location and kind. Write the answers as a `## Stated` section of
`.ccpr-docs/project/stack.md`, with the heading `# Stack` if the file does not
exist yet. One bullet per point, in the order above, each bullet ends with
`(stated by the human)`. Example:

```
- Languages and versions: Python 3.12 (stated by the human)
- Data storage: don't know (stated by the human)
```

If the file already has a `## Stated` section (a re-run), replace only that
section with the new answers and leave every other section as it is.
If the file exists without a `## Stated` section, insert it directly after the
`# Stack` heading. Write no other file. `specialize/facts` commits
`.ccpr-docs/project/stack.md`; this step commits nothing.
