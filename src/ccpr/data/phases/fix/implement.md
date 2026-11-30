---
id: implement
agent: senior-developer
constraints:
  - "Red first: write a regression test that reproduces the bug and run it to confirm it fails -- and fails for the reason the triage note names, not an unrelated setup problem."
  - "Minimal fix only: address exactly the root cause .ccpr-docs/bugfix/<run>-triage.md names. A broader refactoring becomes its own, separate work item -- do not fold it in here, even if you notice something else worth cleaning up along the way."
  - "One commit per TDD cycle (Conventional Commits: fix: <description>). If this run has a work item (check `ccpr runs --json`'s work_item field for this run id), reference it in the commit body."
  - "Do not settle an open decision alone: build what the `Human Decisions` section of .ccpr-docs/bugfix/<run>-triage.md answers; if a decision listed under `Open Decisions` has no answer there, or the fix needs a decision the note does not list, stop and say so."
  - "Run this project's configured tests command yourself before considering the step done. The phase's exit[0] re-runs it, but handing back a red suite wastes that gate attempt. If the full run hits the tool timeout, report it as a timeout, never as red or green, and name the touched test files that ran green."
---
Read `.ccpr-docs/bugfix/<run>-triage.md` (the run id is `ccpr status --json`'s
`run` field) for the root cause and reproduction steps triage already
established, and for its `Open Decisions` and `Human Decisions` sections. Do not re-diagnose from scratch -- build on it; if you
find it's actually wrong once you dig in, say so explicitly rather than
silently fixing something else.

Build what the human's answers in `Human Decisions` say.
Do not settle a listed open decision alone:
if a decision listed under `Open Decisions` has no answer in `Human Decisions`,
or the fix needs a decision the note does not list, stop and say so.

The `test-env/ensure` step before this one has checked that the tests can
run; its record is `.ccpr-docs/test-env/<run>-test-env.md`. Do not set up a test
runner here. When the record's `## Status` is `present, red before the fix`,
the failures it lists were there before your change: the regression test
fails for the reason triage names, and the suite is green at step 4.
When the `## Status` is `present, timed out`, no baseline is known and no
test counts as red before the fix. The regression test still must fail alone
for the reason triage names. Whether the whole suite is green is decided by
the `exit[0]` of the fix gate, which ccpr runs outside the tool's time limit.
If that gate's suite fails on tests the fix does not touch, run them on the
unfixed tree: the main checkout, or for a run without a worktree the run's
base commit. If they fail there too, they were red before the fix, and the
stop-and-file path below applies to them. If they pass there, the fix caused
them, and you fix them within the root cause.
The stop-and-file path below applies to the failures the record lists under
`present, red before the fix` and to such tests.
A failure the record lists that your bug did not cause is not fixed in this run.
Do not skip, delete, mark xfail or loosen such a test.
Stop instead, and say which tests fail and why they are unrelated to the bug.
The orchestrator files them as their own work item in the main session with
`ccpr item add --type bug --title "<summary>" --priority <priority> --body-file <file>`,
naming the failing tests in the body, and tells the human where it landed.
The run does not go on: the `fix` gate needs the suite green,
so the human decides whether that item is built first or the run ends with `ccpr runs abandon`.

For a run in a worktree (`ccpr status --json` has a `worktree` field),
write the code and the tests in that worktree and commit there with
`git -C <worktree> ...`. The session stays in the main checkout, and the
run's state files (`.ccpr-state/`) are never written in the worktree.
Run the tests there in a subshell, `(cd <worktree> && <tests command>)`,
so the session stays in the main checkout; the tests command run in the
main checkout tests the code without this run's changes.

1. **Red**: write a test that reproduces the bug as triage described
   it. Run it and confirm it fails, for the right reason.
2. **Green**: implement the minimal fix for the root cause triage
   named. Run the test again and confirm it now passes.
3. **Refactor**, only within the change you just made -- a misleading
   name the fix itself touches, not an unrelated cleanup elsewhere in
   the file.
4. Run the project's full configured `tests` command. Everything green,
   including the new regression test. If the full run hits the tool timeout,
   report it as a timeout, never as red or green, and name the touched test
   files that ran green.
5. Commit (one commit per TDD cycle you actually needed, not
   necessarily exactly three -- see the constraints above for message
   form).

If mid-fix you conclude the real fix needs to be broader than the
triage note's root cause, stop and say so instead of quietly widening
the change -- that broader work is a new work item, not part of this
run.
