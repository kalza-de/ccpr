# Recipe: bugfix

Fixes one known bug, test-first, outside a project's planning flow. A
`debugger` reproduces and classifies it, a `senior-developer` writes a failing
regression test and the smallest fix, a `code-reviewer` reviews the result,
and a short retro closes the run. You hand over the bug and decide what to do
when a gate keeps failing.

Related pages: [commands](../commands.md) (syntax, who may run what),
[ending a run](../ending-a-run.md) (abort, abandon, item reset),
[storage](../storage.md) (what lives where).

## The phases at a glance

| Phase | Who works | Gate judge | Result |
| --- | --- | --- | --- |
| `triage` | `debugger` | `senior-developer` | `docs/bugfix/<run>-triage.md`, an outcome: `bug`, `change_request` or `not_reproducible` |
| `fix` | `senior-developer` | `debugger` | a regression test and the minimal fix, committed |
| `review` | `code-reviewer`, then `senior-developer` | a fresh `code-reviewer` (twice) | `docs/reviews/<run>-review.md`, fix commits for the findings |
| `retro` | the orchestrator | none (the report is checked by the engine) | `docs/retros/<run>-retro-0.md`, 0 to 3 instincts |

After `retro`, the definition of done is checked once (see
[How it ends](#how-it-ends)). The orchestrator (your main Claude Code
session) talks to you. It runs every command that moves the run (`step done`,
`outcome`, `gate`) and records judgements; subagents may only read run state
(`ccpr status`) and report back. The team guard starts only the phase team,
the phase's judges and the core pack; in `retro` that is the core pack alone,
and once the definition of done is due, also its judge `code-reviewer`.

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
| Item state | Set to `in-progress` and assigned to you. An item that is taken makes the start exit `4`; repeat with `--take-over` once a human agreed. | no item |
| Commits | The `senior-developer` is told to reference the item id in the commit body. | no reference |
| Flow | identical | identical |

Details on exit `4` and `--take-over`: [commands](../commands.md#ccpr-runs-start).

Before you start, set `commands.tests` in `ccpr.config.yml` (via the `commands`
key of the answers file, see [commands](../commands.md#ccpr-config-write)).
The `fix` gate and the definition of done both run it. It runs without a shell
(one command, no pipes or `&&`) with a time limit of 30 minutes. A missing
entry is an error; once the judgements are recorded in that call it counts
as a failed gate attempt.

The run works on the branch that is checked out. There is no branch, worktree
or merge step. Make sure you are on the branch you want the fix on. Every
writing ccpr command is refused while an `item/*` branch is checked out
([commands](../commands.md#writes-commits-and-the-git-guard)).

## Triage

`debugger` reads the report, reproduces it, finds the root cause and classifies
it. It writes `docs/bugfix/<run>-triage.md` with the sections `Reproduction`,
`Root Cause` and `Classification`. It does not fix anything and does not
guess: a root cause is only written down once reproduction worked.

The orchestrator records the classification with `ccpr outcome`. The outcome
is the only branch in the recipe:

| Outcome | Meaning | What happens |
| --- | --- | --- |
| `bug` | Reproducible, a real defect | the run continues with `fix` |
| `change_request` | Reproducible, but the code does what it was built to do | the orchestrator creates a work item for it (`ccpr item add`, type `task`) and tells you where it landed; the run ends with the result `change-request` |
| `not_reproducible` | Not reproduced after a genuine attempt | the note records what was tried; the orchestrator tells you that the run ends unresolved; the result is `rejected` |

The gate checks that the note has its three sections and that a
`senior-developer` finds the root cause plausible, the steps concrete and the
recorded outcome in line with the note. The run ends when the gate passes, not
when you record the outcome; a note that fails the gate cannot end it. There is
no way back to triage later in the run. For a `not_reproducible` bug, start a
new run with a better report.

## Fix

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

The gate runs `commands.tests` and asks the `debugger` to judge two things
that a green test run cannot show: the regression test would fail without the
fix, and the fix is minimal and scoped to the named root cause.

## Review

Two steps, then the gate.

1. **Review.** The orchestrator hands `code-reviewer` the diff from the commit
   at the start of the run to the current `HEAD`, plus the commit messages. The
   reviewer checks, among other things, that the test really reproduces the
   bug and that nothing rides along that the fix did not need. The orchestrator
   writes the report to `docs/reviews/<run>-review.md` (sections `Critical`,
   `Important`, `Notes`, `Verdict`, with the start commit and the verdict in the
   frontmatter) and files any out-of-scope findings to the inbox.
2. **Address findings.** The `senior-developer` fixes every Critical and
   Important finding, test-first, one commit per finding. If both sections say
   "No findings", the step does nothing. Notes are optional.

The step order does not depend on the verdict; the gate decides.

The gate checks three things:

- the report has its four sections (checked by the engine);
- a fresh `code-reviewer` (a new session that did not write the report)
  confirms the report's `base_commit` is the run's start commit and that,
  re-reviewing from there to the current `HEAD`, no Critical finding is
  unresolved;
- a fresh `code-reviewer` confirms no **Must** rule of
  `.claude/rules/constitution.md` is broken by the diff or by a commit message
  (without a constitution file it has nothing to check).

If findings remain, the orchestrator has the `senior-developer` fix them,
test-first, outside any step; the report is not rewritten. Then run
`ccpr gate` again. Every failed attempt counts toward the three that open a
decision.

## Retro

The orchestrator reflects on the run and on the conversation, above all on
what you had to correct. It writes 0 to 3 instincts, each in exactly one
place: an agent's `.claude/agent-memory/<agent>/MEMORY.md` or an orchestrator
rule `.claude/rules/<topic>.md`, one commit each with an `Instinct:` trailer.
A change to a recipe or to the constitution is only proposed in the report, for
you to decide. "Nothing learned" is a valid result.

The report is `docs/retros/<run>-retro-0.md` with the sections `What happened`,
`Went well`, `Went wrong`, `Instincts` and `Proposals`. Nothing waits for your
answer; you get a short list at the end and can revert any instinct commit.

## How it ends

After the last gate, the definition of done is checked:

| Check | Judged by |
| --- | --- |
| A regression test exists, was added before the fix and failed without it | no named judge; the orchestrator records the judgement |
| `commands.tests` passes | the engine runs it |
| No unresolved Critical finding in this run's review reports | a `code-reviewer` |

Both pending checks are judged in one `ccpr gate --judge` call.

When all pass, the run closes with the result `done` and the work item (if
any) is set to `done`. The recipe has no deploy phase. Deploying, merging and
pushing stay with you; ccpr never pushes.

Other ways it ends:

| Way | Result | Work item |
| --- | --- | --- |
| Triage outcome `change_request` or `not_reproducible` | `change-request` or `rejected` | back to `open` |
| Three failed gate attempts in a row, then `abort` | `aborted` | back to `open` |
| `ccpr runs abandon <run-id> --reason <text>` | `abandoned` | back to `open` |

Which item states reset, and how to start again on the same item:
[ending a run](../ending-a-run.md#34-ccpr-runs-abandon-and-the-item-reset).
The decision that opens after three failed gate attempts:
[commands](../commands.md#ccpr-decide).

## What it leaves

| What | Where |
| --- | --- |
| Triage note | `docs/bugfix/<run>-triage.md` |
| Regression test and fix | the fix commits on the current branch |
| Review report | `docs/reviews/<run>-review.md` |
| Retro report and instincts | `docs/retros/<run>-retro-0.md`; instinct commits on agent memory or `.claude/rules/` |
| Run state | `.ccpr-state/runs/bugfix-<4 hex>.md` with `status: closed`, plus the `chore(ccpr)` commits |
| Work item | `in-progress` during the run, then `done` or `open` as above |

## Pitfalls

- **No test first, no pass.** The `debugger` is asked at the `fix` gate whether
  the test would fail without the fix. At the end the orchestrator records its
  own judgement of the same point; no agent or human reviews it.
- **The review covers everything since the start.** It reviews every commit
  between the start of the run and `HEAD`, also ones you or someone else made
  in the meantime. Keep unrelated commits off the branch during the run.
- **Missing `commands.tests`.** The `fix` gate and the definition of done fail
  with an error until it is configured.
- **Wrong classification.** `change_request` and `not_reproducible` end the
  run for good. The triage gate has a judge for this reason: read the note
  before the outcome is recorded. Until the triage gate runs you can record
  another outcome.
