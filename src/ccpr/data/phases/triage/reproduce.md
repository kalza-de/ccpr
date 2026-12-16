---
id: reproduce
agent: debugger
constraints:
  - "Write .ccpr-docs/bugfix/<run>-triage.md yourself (you carry the Write tool) -- this phase's only output. The run id is `ccpr status --json`'s `run` field."
  - "Do not implement a fix here. Triage reproduces, diagnoses and classifies; the `implement` step of the `fix` phase is where the actual change happens, in a later phase, by a different agent."
  - "Do not guess at a root cause you have not verified. If reproduction fails after a genuine attempt, that is the not_reproducible outcome, not a hunch written up as if it were confirmed."
  - "Replace each secret value and each piece of personal data in what you add to the document by its role (for example 'the API token', 'the reporter') before you write it; a finding keeps its location and kind."
---
Reproduce, diagnose the root cause of, and classify the reported bug.

1. **Understand the report.** Read whatever description was given
   (the run's own free-text body, a referenced work item, or what the
   user typed to start this run). Ask if it is unclear what is being
   reported rather than guessing.
2. **Reproduce.** Follow the report's steps yourself. Use `Bash` to
   run the failing path (a script, a test, a manual repro) and observe
   the actual output. Note exactly what you did and what happened.
3. **Diagnose the root cause**, only once reproduction actually
   succeeded: read the relevant code, trace the failure to its actual
   cause (not just its symptom), and confirm your explanation predicts
   the exact behaviour you observed in step 2 -- not just "a" plausible
   explanation.
4. **List the open decisions** the fix needs and nobody made, next to the
   root cause. Each has its options and your recommendation. Write "none"
   if there is no open decision.
5. **Classify** into exactly one of:
   - `bug` -- reproducible, a real defect in existing behaviour.
   - `change_request` -- reproducible, but the code is doing what it
     was built to do; the report actually wants different behaviour.
     Do not fix this here.
   - `not_reproducible` -- step 2 did not reproduce the report after a
     genuine attempt with the given information. Write down exactly
     what you tried and why it didn't reproduce, so whoever looks at
     this later (a human, or a fresh run with better repro steps) does
     not repeat the same dead end.
6. Write `.ccpr-docs/bugfix/<run>-triage.md`:

   ```markdown
   # Triage: <run>

   ## Reproduction
   [Exact steps you followed and what you observed. For `not_reproducible`,
   this is what you tried and what happened instead of reproducing it.]

   ## Root Cause
   [The actual cause, with file/function references. For `change_request`
   or `not_reproducible`, state plainly that no fix-worthy root cause
   applies here and why.]

   ## Open Decisions
   [Each decision the fix needs and nobody made, with its options and your
   recommendation, or `none`.]

   ## Classification
   [`bug` | `change_request` | `not_reproducible`, with a one-sentence
   justification.]
   ```

   The template has no `Human Decisions` section; the orchestrator adds it.

Orchestrator, before this step is marked done: when the note's
Classification is `bug` and its `Open Decisions` section lists at least one decision,
put every listed decision to the human, whatever the project's `companion_level`
(`ccpr.config.yml`). Before you write the answers into the note, replace each secret value and each piece of personal data in the questions and the answers by its role (for example 'the API token', 'the reporter'); a finding keeps its location and kind. Write the answers into the note under a section
`## Human Decisions` after `## Open Decisions`:
per decision the question, the human's answer and the date.
Then mark the step done; `ccpr step done` commits the note with the answers,
so the triage gate's judge and the fix step see them.
With `none` there is nothing to ask and no `Human Decisions` section is written.
If the triage gate fails and the note is rewritten, ask the human again for every decision
whose options or recommendation changed or that is new,
and replace its answer under `Human Decisions`;
an answer to a decision that is unchanged stays.
The answer to a decision the rewritten note no longer lists is removed.

A session in which no human can answer a question, such as a headless `claude -p` session, is unattended.
In it an open decision is not guessed:
if the run has a work item, record each open decision as its own
`ccpr item note <id> "<question>"`, one note per decision,
with that decision's options and recommendation,
each kept short (an item note is limited to 2000 characters);
with or without a work item, do not mark this step done and stop.
The run stays open at `triage` until a human answers.

Orchestrator: once this step is marked done, record the classification
with `ccpr outcome bug|change_request|not_reproducible` (matching what
the note's Classification section says) before evaluating this phase's
gate -- `record_outcome()` requires the step already done, and the gate
itself requires an outcome once the phase declares any.

- **`bug`**: the run continues to `fix` once every open decision the note lists is
  answered in `Human Decisions`.
- **`change_request`**: before ending the run, create a work item
  describing it via `ccpr item add --title "<summary>" --type task
  --priority <priority> [--parent <epic-id>] [--milestone "<name>"]` (run from the main session; no other
  agent writes items or milestones) and tell the user where it landed; a
  task can be built with the `change` recipe.
  Before creating the item the main session proposes an epic and a milestone, or `none` for either,
  from the open epics (`ccpr item list --json`: `fields.type` is `epic`,
  `fields.state` is not `done` or `wont-do`)
  and the unreleased milestones (`ccpr milestone list --json`: `released` is false),
  and asks the user, who may leave either empty.
  With no open epic and no unreleased milestone it proposes `none` for both and asks nothing about them.
  It adds `--parent` and `--milestone` only for a value the user chose.
- **`not_reproducible`**: tell the user what was tried and that the run
  is ending unresolved; a better bug report is what unblocks a retry,
  not another triage attempt on the same information.
