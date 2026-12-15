# Recipe: change

Implements one already planned work item, a story or a task, test-first, outside
the `software-project` flow. A `senior-developer` plans the change, you agree
the plan, the same agent builds it, a `code-reviewer` reviews the result, a
short retro follows, and a landing step brings the integration branch into the
run's branch before the run closes. The work item is the specification; its
acceptance criteria are what the run is judged against.

Related pages: [commands](../commands.md) (syntax, who may run what),
[ending a run](../ending-a-run.md) (abort, abandon, item reset),
[storage](../storage.md) (what lives where).

## The phases at a glance

| Phase | Who works | Gate judge | Result |
| --- | --- | --- | --- |
| `change-build` | `senior-developer`: step `plan`, then step `build` | `qa-tester` | the plan shown to you, then the tested change, committed |
| `review` | `code-reviewer`, then `senior-developer` | a fresh `code-reviewer` (twice) | `.ccpr-docs/reviews/<run>-review.md`, fix commits for the findings |
| `retro` | the orchestrator | none (the report is checked by the engine) | `.ccpr-docs/retros/<run>-retro-0.md`, 0 to 3 instincts |
| `landing` | `senior-developer` | a fresh `code-reviewer` | the integration branch merged into the run's branch, in the worktree |

After `landing`, the definition of done is checked once (see
[How it ends](#how-it-ends)). The orchestrator (your main Claude Code session)
talks to you and runs every command that moves the run; subagents only read run
state and report back.

## When to use it

| Use `change` when | Use something else when |
| --- | --- |
| A story or task is already in the tracker and ready | A bug: [bugfix](bugfix.md) |
| You want a plan you agree before code exists, and a review afterwards | The item needs design decisions nobody has made: clarify it in the tracker first, or use [software-project](software-project.md) |
| | An epic: pick its items one by one |

## Starting the run

```
ccpr runs start change --work-item <id>
```

The work item is required and must be a story or a task. The run builds in its
own git worktree, `.ccpr-worktrees/<run id>` inside the project, on the branch `run/<run id>`;
your session stays in the main checkout. Set `commands.tests` and
`commands.lint` in `ccpr.config.yml` first: the `change-build` gate and the
definition of done run both.

## The plan

The first step of `change-build` is `plan`. The `senior-developer` reads the
work item and the code it touches and returns a plan. It writes no file and
makes no commit. The plan says which acceptance criteria the run meets, what
changes, what deliberately stays as it is, and every open decision, each with
your options and a recommendation. Part 1 of the plan, the
acceptance criteria, ends with an `Unmet criteria` entry, a list of each
criterion that cannot be met, or `all met`; parts 2 to 4 follow it.

The orchestrator shows you the plan. Nothing is committed for it. It always
stops for you, whatever the companion level, on an open decision or on an
acceptance criterion that cannot be met within the item's scope. Otherwise the
project's `companion_level` decides whether it stops. With no open decision and
the level `exceptions`, the run continues without a prompt.

An open decision is always put to you before `build` starts. For a criterion
that cannot be met, the orchestrator shows you which one and why and asks
whether the run continues without it. Your answer goes into the `build`
briefing like your answers to open decisions. The orchestrator hands the plan,
with any change you made to it and your answers to its open decisions, to
`build` in its briefing.

A session in which no human can answer a question, such as a headless
`claude -p` session, counts as unattended. In an unattended session an open
decision is not guessed: the orchestrator records each such decision and each
criterion that cannot be met as its own note on the item with `ccpr item note`
and stops. Each note is kept short, since an item note is limited to 2000
characters. The run waits at
`plan`.

## The build

The `senior-developer` builds what the agreed plan says, test-first: a failing
test, then the change, then a refactoring inside what was just touched, one
commit per cycle with the item id in the body. If the item turns out to need
more than the plan or a decision nobody made, it stops and says so.

The gate re-runs `commands.tests` and `commands.lint`. A `qa-tester` judges the
diff against the work item: every acceptance criterion the run took on is met,
new or changed behaviour has a test that fails without the change, and nothing
outside the item's scope rides along.

With a regulatory pack named under `regulatory:` in `ccpr.config.yml`, the
pack's criteria tagged `implementation` also apply to the `change-build` gate,
as in the sprint. Their judges (`security-master`, `ux-designer`) may start
while the phase runs although they are not on its team; if `ccpr.config.yml` or
a named pack is invalid, the team guard blocks every subagent of the run until it is repaired.

## Review, retro, landing

These phases are shared with [bugfix](bugfix.md#review); read there how the
review report, the gate and the overruling of a Critical finding work. The
reviewer also checks, in `change` as in `bugfix`, whether the texts that
describe the changed behaviour (orchestrator brief, handbook, step texts) were
updated in the run; a text left describing the old behaviour is a finding.

## How it ends

After the last gate, the definition of done is checked: `commands.tests` and
`commands.lint` pass, no unresolved Critical finding remains in the review
report, and a `qa-tester` confirms that every acceptance criterion the run took
on is met, or that the review report or a follow-up work item names the reason
for each one left out.

**Skipping the second suite (opt-in).** With `skip_unchanged_commands: [tests]` in `ccpr.config.yml`, the
definition of done does not run `commands.tests` again when the tree is the one it passed on at a phase gate of this
run, apart from the files the engine and other runs write themselves (review reports, retros, `.ccpr-state/`,
agent memory); one changed source file makes it run. Untracked files that `.gitignore` matches are not compared
(tracked files always count), and the tree is the run's worktree. The environment is not compared, so another
interpreter or a tool updated outside the lock file is not seen a second time. A failed run of the command drops
the record, so the next gate runs it. `ccpr gate --full` runs it anyway. Details: [`ccpr gate`](../commands.md#ccpr-gate). A
ccpr older than the release that added the key refuses a config that sets it; pin the version first.

When all pass, the run merges `run/<run id>` into the integration branch with
`git merge --no-ff`, removes the worktree, deletes the branch and sets the work
item to `done`. Pushing stays with you. The ways a run ends without that, and
the item reset, are the same as for `bugfix`:
[ending a run](../ending-a-run.md#34-ccpr-runs-abandon-and-the-item-reset).

## Upgrading from a project-local copy

Before ccpr shipped `change`, a project could carry its own recipe `change` and
phase `change-build` in `.ccpr-custom/`. After the upgrade such a project has
every id twice, and `ccpr check` reports `duplicate recipe id 'change', also
defined at` the shipped path. The resolver keeps the first definition it loads,
and the shipped data is loaded before `.ccpr-custom/` (`resolve()` and `_dedupe()`
in `src/ccpr/resolver.py`), so a run uses the shipped copy and the local one is
ignored. Remove the local `change` recipe and `change-build` phase after
upgrading.

Finish or abandon an open `change` run that is still in `change-build` before
you upgrade: the engine takes the steps of a phase from the installed recipe, so
such a run is asked for `plan` again even when its `build` is done. A run that
has already passed `change-build` is not affected.

## What it leaves

| What | Where |
| --- | --- |
| The change and its tests | the merge commit of `run/<run id>` on the integration branch |
| Review report | `.ccpr-docs/reviews/<run>-review.md` |
| Retro report and instincts | `.ccpr-docs/retros/<run>-retro-0.md`; instinct commits on agent memory or `.claude/rules/` |
| Run state | `.ccpr-state/runs/change-<4 hex>.md` with `status: closed`, plus the `chore(ccpr)` commits |
| Work item | `in-progress` during the run, then `done` |
