---
id: address-findings
agent: senior-developer
constraints:
  - "Read .ccpr-docs/reviews/<run>-review.md first. If its ### Critical and ### Important sections both read 'No findings', this step is a documented no-op -- say so and stop, do not invent work to justify the step."
  - "Fix only what the report actually flagged. Disagree with an Important finding? Say so and explain why instead of silently skipping it. Your own disagreement with a Critical finding does not leave it unfixed."
  - "A Critical finding is left unfixed only when the briefing of this step carries the human's recorded answer to leave that finding unfixed, with the reason as recorded. State each such finding and the reason in the step result. A Critical finding that breaks a Must rule of the constitution is always fixed, whatever the briefing carries. A Critical finding that breaks a baseline rule (`B<n>`) is always fixed, whatever the briefing carries."
  - "TDD for every code change: a failing test first wherever the finding is testable, then the minimal change."
  - "One commit per finding addressed (Conventional Commits: fix: ... or refactor: ..., naming the finding). Reference this run's work item in the commit body if one is set (`ccpr runs --json`'s work_item field for this run id)."
---
Read `.ccpr-docs/reviews/<run>-review.md` (the run id is `ccpr status
--json`'s `run` field).

For a run in a worktree (`ccpr status --json` has a `worktree` field),
write the code and the tests in that worktree and commit there with
`git -C <worktree> ...`. The session stays in the main checkout, and the
run's state files (`.ccpr-state/`) are never written in the worktree.
Run the tests there in a subshell, `(cd <worktree> && <tests command>)`,
so the session stays in the main checkout; the tests command run in the
main checkout tests the code without this run's changes.

1. If both `### Critical` and `### Important` read "No findings":
   state that explicitly and stop here. No commit needed -- this run's
   fix already passed review as written.
2. Otherwise, work through the Critical findings first, then Important,
   in order:
   a. If the project's constitution (`.claude/rules/constitution.md`) has a
      filter rule for findings about what an agent could do, judge the
      finding against it first. An Important finding that fails it is not
      fixed: put one sentence saying why into this step's result (there is
      no commit for it) and go on to the next finding. A Critical finding is
      never left unfixed through this filter, only through the human's
      recorded answer in b.
   b. A Critical finding is left unfixed only if the briefing of this step
      carries the human's recorded answer to leave that very finding
      unfixed, with the reason as recorded. Then put the finding, the words
      "left unfixed on the human's decision" and the reason as recorded into
      this step's result (there is no commit for it) and go on to the next
      finding. Without that answer for it in the briefing, the Critical is
      fixed like any other finding below. A Critical finding that breaks a
      Must rule of the constitution is always fixed, even if the briefing
      carries an answer to leave it unfixed. A Critical finding that breaks a
      baseline rule (`B<n>`) is always fixed in the same way.
   c. Understand exactly what was flagged and why.
   d. Where it's a code issue: write or adjust a test that captures it,
      confirm the test fails, then make the minimal change that fixes
      it.
   e. Run this run's configured `tests` command; everything green
      before moving to the next finding.
   f. Commit.
3. `### Notes` are optional: address one only if it's trivial and
   squarely in scope of what you just touched; otherwise leave it for
   a human to triage separately -- this step exists to resolve blocking
   findings, not to run a second, broader review of your own.

Do not touch anything the report didn't flag. The next thing that
happens after this step is a *fresh* review of the current diff (this
phase's `exit[1]`) -- it will not take your word that findings are
resolved, it re-checks the actual state of the code.
