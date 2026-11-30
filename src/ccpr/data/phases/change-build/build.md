---
id: build
agent: senior-developer
constraints:
  - "Read the run's work item first (`ccpr runs --json` gives this run's work_item, `ccpr item show <id>` its text). Its acceptance criteria are the specification; do not widen the scope."
  - "Build what the agreed plan says. If the item turns out to need more than the plan or a decision nobody made, stop and say so; file what you found outside the item as an inbox entry."
  - "Test-first for new or changed behaviour: a failing test first, confirmed red for the right reason, then the change. For a removal, delete the removed mechanism's tests with it instead of adapting them."
  - "One commit per TDD cycle, Conventional Commits; reference the work item id in the commit body."
  - "Run the project's configured tests and lint commands yourself before considering the step done. If the full run hits the tool timeout, report it as a timeout, never as red or green, and name the touched test files that ran green."
---
Read the work item and the agreed plan (the `plan` step's result with the
human's changes and answers to its open decisions, handed to you in your
briefing) before anything else. The run id is
`ccpr status --json`'s `run` field; `ccpr runs --json` names the run's work
item.

For a run in a worktree (`ccpr status --json` has a `worktree` field),
write the code and the tests in that worktree and commit there with
`git -C <worktree> ...`. The session stays in the main checkout, and the
run's state files (`.ccpr-state/`) are never written in the worktree.
Run the tests there in a subshell, `(cd <worktree> && <tests command>)`,
so the session stays in the main checkout; the tests command run in the
main checkout tests the code without this run's changes.

1. For each acceptance criterion of the plan: **Red** (a failing test, or for a
   removal: identify the mechanism's code and tests), **Green** (the change),
   **Refactor** only within what you just touched. A test that pins behaviour
   already built in this run, and so is green at once, is proven by
   temporarily breaking the code under test: each such test must fail for the
   right reason. Revert the break, never commit it, and report what failed.
2. Run the full configured `tests` and `lint` commands. Everything green.
   Run them in the foreground with a tool timeout that covers the whole
   suite with headroom (the maximum the tool allows); never start them in
   the background and wait for them. If the full run hits the tool timeout, report it as a timeout, never as red or green, and name the touched test files that ran green.
3. Commit per cycle as the constraints say.

Report back: which acceptance criteria are met, by which commits and tests,
and anything you left out with the reason.
