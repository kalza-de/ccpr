---
id: interview
agent: orchestrator
inputs:
  - .ccpr-docs/project/discovery.md
outputs:
  - .ccpr-docs/project/discovery.md
---
Interview the human. Performed by the orchestrator directly; subagents
cannot talk to the human.

Ask in one focused round, not one message per question:

1. **Problem** -- what is wrong today, for whom, with what consequence?
2. **Who has it** -- the people or roles affected, and who explicitly is
   not meant.
3. **Goal** -- what should be true afterwards; measurable where possible.
4. **Constraints** -- time, budget, technology, people, anything fixed.
5. **Known alternatives** -- what is used today, existing products, doing
   nothing.

For existing code, work items or documents, first show what `inventory`
and `analyse-code` found and let the human confirm or correct it; the
corrected version is what goes into the document. The documents
`inventory` found are the source for the five questions above: read them,
put what they already say to the human to confirm, and ask only for what
they leave open instead of collecting everything again.

Record the answers in `.ccpr-docs/project/discovery.md` as plain notes (the
human's words, not yet structured) under a `## Interview` heading.
Do not fill gaps with guesses: an unanswered question is written down as
unanswered. Before you write the notes under `## Interview`, replace each secret value and each piece of personal data in the human's answers and corrections by its role (for example 'the API token', 'the reporter'); a finding keeps its location and kind.
