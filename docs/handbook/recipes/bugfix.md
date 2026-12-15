# Recipe: bugfix

Fixes one known bug, test-first, outside a project's planning flow. A
`debugger` reproduces and classifies it, a `senior-developer` writes a failing
regression test and the smallest fix, a `code-reviewer` reviews the result,
a short retro follows, and a landing step brings the integration branch into
the run's branch before the run closes. You hand over the bug and decide what
to do when a gate keeps failing.

Related pages: [commands](../commands.md) (syntax, who may run what),
[ending a run](../ending-a-run.md) (abort, abandon, item reset),
[storage](../storage.md) (what lives where).

## The phases at a glance

| Phase | Who works | Gate judge | Result |
| --- | --- | --- | --- |
| `triage` | `debugger` | `senior-developer` | `.ccpr-docs/bugfix/<run>-triage.md`, an outcome: `bug`, `change_request` or `not_reproducible` |
| `fix` | `devops`, then `senior-developer` | `debugger` | the test environment, a regression test and the minimal fix, committed |
| `review` | `code-reviewer`, then `senior-developer` | a fresh `code-reviewer` (twice) | `.ccpr-docs/reviews/<run>-review.md`, fix commits for the findings |
| `retro` | the orchestrator | none (the report is checked by the engine) | `.ccpr-docs/retros/<run>-retro-0.md`, 0 to 3 instincts |
| `landing` | `senior-developer` | a fresh `code-reviewer` | the integration branch merged into the run's branch, in the worktree |

After `landing`, the definition of done is checked once (see
[How it ends](#how-it-ends)). The orchestrator (your main Claude Code
session) talks to you. It runs every command that moves the run (`step done`,
`outcome`, `gate`) and records judgements; subagents may only read run state
(`ccpr status`) and report back. The team guard starts only the phase team,
the phase's judges (a configured regulatory pack's included) and the core pack; in `retro` that is the core pack alone,
and once the definition of done is due, also its judges `debugger` and
`code-reviewer`.

## When to use it

| Use `bugfix` when | Use something else when |
| --- | --- |
| One bug is known and was found ad hoc | The bug is already a story or item in an open sprint of a project run: fix it there |
| You want a regression test and a review for it | You only want to understand the code: [tutor](tutor.md) |
| | The report is really a wish for new behaviour: triage ends the run for that case (see below) |

Several bugs or a refactoring do not belong into one run. Anything broader
than the root cause that triage names becomes its own work item.

## Starting the run

```
ccpr runs start bugfix [--work-item <id>]
```

Run it in a terminal, or ask the orchestrator to run it in your session. Then
describe the bug in the conversation: the steps, what you expected and what
happens. The run has no field for the description, the orchestrator and the
`debugger` work from what you tell them (and from the work item, if given).
There is no `--milestone`; it is refused.

The work item is optional:

| | With `--work-item <id>` | Without |
| --- | --- | --- |
| Checks at start | The item must exist, have type `bug` and not be `done` or `wont-do`. A work-item provider must be configured in `ccpr.config.yml`. | none |
| Item state | Set to `in-progress` and assigned to you. | no item |
| Commits | The `senior-developer` is told to reference the item id in the commit body. | no reference |
| Flow | identical | identical |

You do not have to set `commands.tests` in `ccpr.config.yml` before you start:
the `fix` phase checks it and sets it up when it is missing (see
[Fix](#fix)). The `fix` gate and the definition of done both run it. It runs without a shell
(one command, no pipes or `&&`) with a time limit of 30 minutes. A missing
entry is an error; once the judgements are recorded in that call it counts
as a failed gate attempt.

The run builds in its own git worktree, `.ccpr-worktrees/<run id>` inside the project, on a
new branch `run/<run id>` that starts from the branch checked out in the main
checkout, the integration branch. Your session stays in the main checkout; the
agents write, commit and test the fix in the worktree. Every writing ccpr
command is refused while an `item/*` or `run/*` branch is checked out in the
main checkout ([commands](../commands.md#writes-commits-and-the-git-guard)).

If `ccpr.config.yml` sets `commands.setup`, `ccpr runs start` runs it in the new
worktree. Without it the run starts all the same and warns that the worktree has
no environment of its own, on stderr; with `--json` the warning is in the field
`warning` instead, where the orchestrator must read it. `commands.tests`,
`commands.lint` and `commands.setup` must leave only git-ignored output in the
worktree: any other new file makes the definition of done fail at its `landed`
check, which is checked before the suite and again after it.

After upgrading ccpr, run `ccpr init` once in an existing project: it lists the
worktrees directory in the managed block of `.gitignore` (commit it; see
[where worktrees live](../storage.md#where-worktrees-live)). A run started before the
upgrade has no worktree, runs on as before and passes `landing` with nothing to
land.

## Triage

`debugger` reads the report, reproduces it, finds the root cause and classifies
it. It writes `.ccpr-docs/bugfix/<run>-triage.md` with the sections `Reproduction`,
`Root Cause` and `Classification`. It does not fix anything and does not
guess: a root cause is only written down once reproduction worked.
Next to the root cause it reports the open decisions the fix needs, each with a
recommendation, in a section `Open Decisions` (the gate does not check that
section); `bugfix` has no plan step.
The orchestrator always puts these open decisions to you before `fix`, whatever the companion level.
It writes your answers into the note under `Human Decisions`.
If the triage gate fails and the note is rewritten, the orchestrator asks you again
for every decision whose options or recommendation changed and for every new one,
and replaces your answer under `Human Decisions`. Your answer to a decision that is
unchanged stays, and the answer to a decision the rewritten note no longer lists is removed.
In a session without a human the run waits at `triage`, and the orchestrator notes each open decision on the work item, if there is one, one note per decision.

The orchestrator records the classification with `ccpr outcome`. The outcome
is the only branch in the recipe:

| Outcome | Meaning | What happens |
| --- | --- | --- |
| `bug` | Reproducible, a real defect | the run continues with `fix` once every open decision the note lists is answered |
| `change_request` | Reproducible, but the code does what it was built to do | the orchestrator first proposes an epic and a milestone and asks you, and you may leave either empty; then creates a work item for it (`ccpr item add`, type `task`, with the epic and milestone you chose) and tells you where it landed, a task you can build with [change](change.md); the run ends with the result `change-request` |
| `not_reproducible` | Not reproduced after a genuine attempt | the note records what was tried; the orchestrator tells you that the run ends unresolved; the result is `rejected` |

The gate checks that the note has its three sections and that a
`senior-developer` finds the root cause plausible, the steps concrete and the
recorded outcome in line with the note. The run ends when the gate passes, not
when you record the outcome; a note that fails the gate cannot end it. There is
no way back to triage later in the run. For a `not_reproducible` bug, start a
new run with a better report.

## Fix

The phase opens with two shared steps, `test-env/ensure` and
`test-env/configure`. `devops` runs `commands.tests` in the worktree. When it
passes, the test environment is present and nothing is set up. When there is
no `commands.tests`, the command is not found or no test is collected,
`devops` sets up a test runner and a smoke test and proposes the commands;
the orchestrator shows them to you and, after your yes, writes them into
`ccpr.config.yml` (a dry run first, whose diff changes `commands` only). When
the tests run and some fail, the step records "present, red before the fix"
with the failing summary and the phase goes on, because the bug is the reason
for the run; the `fix` gate still needs the suite green. When the suite hits
the tool timeout, the step records "present, timed out" with no baseline and
the phase goes on; the full suite of the `fix` gate then decides green, and a failure that was
already red on the unfixed tree is filed, not fixed. When there is
nothing to change, you are asked nothing. The record is
`.ccpr-docs/test-env/<run>-test-env.md`. A run started before the upgrade is offered
`test-env/ensure` and, after it, `test-env/configure` as its remaining steps,
also when `implement` is done.

`senior-developer` reads the triage note and works test-first:

1. **Red.** Write a test that reproduces the bug and run it. It must fail for
   the reason the note names.
2. **Green.** Make the smallest change for that root cause. The test passes.
3. **Refactor** only inside the change just made.
4. Run the full `commands.tests`; everything green.
5. Commit, one commit per TDD cycle (`fix: <description>`), with the item id
   in the body when the run has one.

If the developer finds that the fix must be broader than the note says, it
stops and says so. That broader work is a new item, not part of the run.

The fix builds on your answers in `Human Decisions`.
The developer does not decide a listed open decision alone:
it stops and says so when a listed decision has no answer or the fix needs a decision the note does not list.

The gate runs `commands.tests` and asks the `debugger` to judge two things
that a green test run cannot show: the regression test would fail without the
fix, and the fix is minimal and scoped to the named root cause.

## Review

Two steps, then the gate.

1. **Review.** The orchestrator hands `code-reviewer` the diff of the run's
   review range, plus the commit messages. The range is the commits on
   `run/<run id>` that the integration branch does not reach; `ccpr status`
   prints it as `review range: <base>..<head>`. The
   reviewer checks, among other things, that the test really reproduces the
   bug, that nothing rides along that the fix did not need, and whether the
   texts that describe the changed behaviour (orchestrator brief, handbook,
   step texts) were updated in the run; a text left describing the old
   behaviour is a finding. The orchestrator
   writes the report to `.ccpr-docs/reviews/<run>-review.md` (sections `Critical`,
   `Important`, `Notes`, `Verdict`, with the start commit and the verdict in the
   frontmatter) and files any out-of-scope findings to the inbox.
2. **Address findings.** The `senior-developer` fixes every Critical and
   Important finding, test-first, one commit per finding. If both sections say
   "No findings", the step does nothing. Notes are optional.

The step order does not depend on the verdict; the gate decides.

A human may overrule a Critical finding. The orchestrator asks, naming the
finding by its location and summary, whether it is left unfixed. Only the
human's explicit answer to leave it unfixed skips it; the reason is recorded
verbatim in the briefing of the `senior-developer` and in the report under
`### Human decisions`, and the `senior-developer` states it in the step
result. Without that answer the Critical finding is fixed as before, and a
Critical finding recorded as overruled counts as resolved for the gate's
check. A Critical finding that breaks a Must rule of the constitution is not
offered for overruling and is always fixed. This also applies to a Critical
finding that only the review gate's fresh judge finds. A Critical finding that
breaks a baseline rule is not offered for overruling either and is always fixed.

The gate checks three things:

- the report has its four sections (checked by the engine);
- a fresh `code-reviewer` (a new session that did not write the report)
  confirms the report's `base_commit` is the base of the review range and that,
  re-reviewing that range up to its current head, no Critical finding is
  unresolved;
- a fresh `code-reviewer` confirms no baseline rule and no **Must** rule of
  `.claude/rules/constitution.md` is broken by the diff or by a commit message
  (without a constitution file it checks the baseline rules only).

If findings remain, the orchestrator has the `senior-developer` fix them,
test-first, outside any step; the report is not rewritten, except that an
overrule is appended under `### Human decisions`. A Critical finding that does
not break a baseline rule or a Must rule may be offered to the human for overruling instead. Then
run `ccpr gate` again. The third failed attempt in a row opens a decision.

## Retro

The orchestrator reflects on the run and on the conversation, above all on
what you had to correct. It writes 0 to 3 instincts, each in exactly one
place: an agent's `.claude/agent-memory/<agent>/MEMORY.md` or an orchestrator
rule `.claude/rules/<topic>.md`, one commit each with an `Instinct:` trailer.
A change to a recipe or to the constitution, and a lesson that needs a check or
a wall instead of prose, is only proposed in the report, for you to decide.
"Nothing learned" is a valid result.

The report is `.ccpr-docs/retros/<run>-retro-0.md` with the sections `What happened`,
`Went well`, `Went wrong`, `Instincts` and `Proposals`. Nothing waits for your
answer; you get a short list at the end and can revert any instinct commit.

## Landing

The `landing` phase merges the integration branch into `run/<run id>` inside the
worktree (`ccpr runs land`), so the definition of done tests the combined result
and the later merge of the run branch has no conflict. A fresh `code-reviewer`
checks the merge commits. The phase passes when the worktree has `run/<run id>`
checked out and no uncommitted changes, the integration branch has no change
outside `.ccpr-state/` that the run branch lacks, and the branch diff holds no
protected path. A run without a worktree passes with nothing to land.

## How it ends

After the last gate, the definition of done is checked:

| Check | Judged by |
| --- | --- |
| A regression test exists, was added before the fix and failed without it | a `debugger` |
| `commands.tests` passes | the engine runs it |
| No unresolved Critical finding in this run's review reports; one recorded under `### Human decisions` as left unfixed on the human's explicit answer counts as resolved, unless it breaks a baseline rule or a Must rule | a `code-reviewer` |
| The run is landed (implicit, for a run in a worktree) | the engine checks it |

Both pending checks are judged in one `ccpr gate --judge` call.

**Skipping the second suite (opt-in).** With `skip_unchanged_commands: [tests]` in `ccpr.config.yml`, the
definition of done does not run `commands.tests` again when the tree is the one it passed on at a phase gate of this
run, apart from the files the engine and other runs write themselves (review reports, retros, `.ccpr-state/`,
agent memory); one changed source file makes it run. Untracked files that `.gitignore` matches are not compared
(tracked files always count), and the tree is the run's worktree. The environment is not compared, so another
interpreter or a tool updated outside the lock file is not seen a second time. A failed run of the command drops
the record, so the next gate runs it. `ccpr gate --full` runs it anyway. Details: [`ccpr gate`](../commands.md#ccpr-gate). A
ccpr older than the release that added the key refuses a config that sets it; pin the version first.

When all pass, the run merges `run/<run id>` into the integration branch with
`git merge --no-ff` in the main checkout, closes with the result `done`,
removes the worktree and deletes the branch. The work item (if any) is set to
`done`. The recipe has no deploy phase. Deploying and pushing stay with you; ccpr never
pushes.

Other ways it ends:

| Way | Result | Work item |
| --- | --- | --- |
| Triage outcome `change_request` or `not_reproducible` | `change-request` or `rejected` | back to `open` |
| Three failed gate attempts in a row, then `abort` | `aborted` | back to `open` |
| `ccpr runs abandon <run-id> --reason <text>` | `abandoned` | back to `open` |

Abort, the endings `end:` and `handoff:` (the triage endings among them) and
`ccpr runs abandon` merge nothing: they remove the worktree unless it holds
uncommitted work, which then stays and is named in the output, and they keep the
branch `run/<run id>`; the output names the command that deletes it,
`git branch -D run/<run id>`. If the tracker update fails after such a close,
the worktree is cleaned up all the same and the error says what was done to it
and the branch.

Which item states reset, and how to start again on the same item:
[ending a run](../ending-a-run.md#34-ccpr-runs-abandon-and-the-item-reset).
The decision that opens after three failed gate attempts:
[commands](../commands.md#ccpr-decide).

## What it leaves

| What | Where |
| --- | --- |
| Triage note | `.ccpr-docs/bugfix/<run>-triage.md` |
| Regression test and fix | the merge commit of `run/<run id>` on the integration branch; after abort, abandon or a triage ending the kept branch `run/<run id>` |
| Review report | `.ccpr-docs/reviews/<run>-review.md` |
| Retro report and instincts | `.ccpr-docs/retros/<run>-retro-0.md`; instinct commits on agent memory or `.claude/rules/` |
| Run state | `.ccpr-state/runs/bugfix-<4 hex>.md` with `status: closed`, plus the `chore(ccpr)` commits |
| Work item | `in-progress` during the run, then `done` or `open` as above |

## Pitfalls

- **No test first, no pass.** The `debugger` is asked at the `fix` gate whether
  the test would fail without the fix. At the definition of done a
  `debugger` confirms the same point again, independently of the gate.
- **The review covers the run branch.** It reviews every commit on
  `run/<run id>`, also ones someone else made in the worktree. Commits that
  land on the integration branch in the meantime are not in it.
- **No runnable tests.** The `fix` phase does not go on without a runnable test
  suite: `devops` sets a test environment up before `implement` and does not ask
  you to skip it. A red suite alone does not stop the phase, but the `fix` gate and
  the definition of done fail until it is green.
- **Wrong classification.** `change_request` and `not_reproducible` end the
  run for good. The triage gate has a judge for this reason: read the note
  before the outcome is recorded. Until the triage gate runs you can record
  another outcome.
