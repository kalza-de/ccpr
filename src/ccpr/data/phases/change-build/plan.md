---
id: plan
agent: senior-developer
constraints:
  - "Read the run's work item first (`ccpr runs --json` gives this run's work_item, `ccpr item show <id>` its text). Its acceptance criteria are the specification; do not widen the scope."
  - "You write no file and make no commit, by instruction: return the plan as your result."
  - "Do not decide what the item leaves open: every decision nobody made is listed as an open decision with your recommendation, and you build nothing on a guess."
---
Read the work item before anything else. The run id is `ccpr status --json`'s
`run` field; `ccpr runs --json` names the run's work item. Read the code the
item touches, so the plan rests on what is there.

Return a plan with these parts:

1. **Acceptance criteria.** The criteria you will meet in this run. If one
   cannot be met within the item's scope, say so now rather than at the end.
2. **What changes.** The files, behaviours and tests this run changes, and
   how you will build it test-first.
3. **What stays.** What you deliberately leave as it is, although it lies near
   the change.
4. **Open decisions.** Every decision the item does not make and the build
   needs, each with the options, what each means and your recommendation.
   Write "none" if there is no open decision.

Orchestrator, once the plan comes back:

1. Show the plan to the human. It is not committed and no file is written
   for it.
2. Stop for the human as the project's `companion_level` says
   (`ccpr.config.yml`); this step has no stop rule of its own. With no open
   decision and companion level `exceptions` the run continues without a
   prompt.
3. An open decision is always put to the human before `build`, whatever the
   companion level. The orchestrator hands the plan, with any change the human
   made to it and the answers to its open decisions, to `build` in its
   briefing.
4. In a session without a human (unattended), an open decision is not
   guessed: record the question and its recommendation on the item with
   `ccpr item note <id> "<question>"`, do not mark this step done and stop. The
   run stays open at `plan` until a human answers.
5. Mark the step done with `ccpr step done plan`.
