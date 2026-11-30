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
   End this part with an **Unmet criteria:** entry, a list of each criterion that
   cannot be met within the item's scope with the reason, or `all met`.
2. **What changes.** The files, behaviours and tests this run changes, and
   how you will build it test-first.
   - When the item removes a leaked value (an address, key or name), the plan
     covers every copy in the project directory (in a worktree run, the main
     checkout), untracked and ignored files included, not only the tracked
     hit. Copies outside git (untracked or ignored files) are listed as an open
     decision for the human and are never removed or edited by the build.
   - When the item removes a mechanism, the plan surveys its leftovers by the
     names of its fields and by the concept in prose (docs, comments, texts),
     not only by symbol names, and says which part of the run removes each.
3. **What stays.** What you deliberately leave as it is, although it lies near
   the change.
4. **Open decisions.** Every decision the item does not make and the build
   needs, each with the options, what each means and your recommendation.
   Write "none" if there is no open decision.

Orchestrator, once the plan comes back:

1. Show the plan to the human. It is not committed and no file is written
   for it.
2. Read the **Unmet criteria:** entry at the end of part 1 of the plan; anything
   but `all met` counts as a criterion that cannot be met. The step always stops for the human,
   whatever the companion level, in two cases: the plan lists an open
   decision, or the plan says an acceptance criterion cannot be met within the
   item's scope. Otherwise stop for the
   human as the project's `companion_level` says (`ccpr.config.yml`). With no
   open decision and companion level `exceptions` the run continues without a
   prompt.
3. An open decision is always put to the human before `build`, whatever the
   companion level. The orchestrator hands the plan, with any change the human
   made to it and the answers to its open decisions, to `build` in its
   briefing.
4. A criterion that cannot be met within the item's scope is shown to the
   human with the criterion and the reason, and the human is asked whether the
   run continues without it. The human's answer goes into the `build`
   briefing like the answers to open decisions.
5. A session in which no human can answer a question, such as a headless
   `claude -p` session, is unattended. In it an open decision is not guessed:
   record each open decision and each criterion that cannot be met as its own
   `ccpr item note <id> "<question>"`, one note per decision, with that
   decision's options and recommendation, each kept short (an item note is
   limited to 2000 characters); do not mark this step done and stop. The run
   stays open at `plan` until a human answers.
6. Mark the step done with `ccpr step done plan`.
