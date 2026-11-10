# 0013 One linked git worktree per run

- Status: Proposed (draft of 10.11.2026; decisions 1 to 5 taken by Olli on
  10.11.2026, open points below still need a decision)
- Date: 10.11.2026
- Related: IC-204, [ADR 0012](0012-sprint-item-worktrees.md) (item worktrees,
  the model this record extends), [ADR 0010](0010-wall-check-request.md)
  (protection model), [ADR 0004](0004-run-state-flow-and-gate-engine.md)
  (run state and gate engine)

## Context

The review of a run reads `run_base..HEAD`
(`src/ccpr/data/phases/review/manifest.md`, `review.md`). `run_base` is the
project's `HEAD` when the run started. Every commit made on the checked-out
branch after that point counts as the run's own, which is wrong in three
cases:

1. **A paused run.** Run A is paused, run B is started, built and closed. B's
   commits are in A's `run_base..HEAD`, so A's review judges B's code against
   A's acceptance criteria and may ask A's developer to change it.
2. **A pull during a run.** Two people build ccpr in parallel, each in their
   own clone. A fast-forward pull of `origin/main` during a run puts the other
   person's runs into the range.
3. **A sprint whose base moved.** `close-stories`
   (`src/ccpr/data/phases/p5-sprint/close-stories.md`) merges the base branch
   into the sprint branch, so the base's commits land in `iteration_base..HEAD`
   of the holistic review and the constitution check.

The engine cannot tell from a range on one branch which commit belongs to
which run. Git can, if every run has its own branch.

## Decision

Every run that builds code builds it in a linked worktree on its own branch
and reaches `main` through a merge commit. The rest of this section records
the five decisions behind that.

1. **Run state stays on `main`.** The run file, the inbox and every document
   the engine commits at `ccpr step done` (review reports, retro outputs) are
   committed in the main checkout on `main`, as today and as for sprint items
   in ADR 0012. Only code built by the developer lives on the run branch.
   `ccpr status` on `main` therefore sees every open run. The price: `main`
   carries state commits of runs whose code has not landed yet, and the merge
   of the run branch has to come before `close`.
2. **A run lands through a merge commit** (`git merge --no-ff`), never by
   rebase. The commits that review and gate judged land with the same hashes,
   `git log --first-parent main` shows a run as one unit, and
   `git revert -m 1 <merge>` takes a whole run back. This replaces the
   convention of 23.10.2026 (linear fast-forward, no branch per item) for
   runs; its reason, a branch checked out in the main checkout, does not apply
   to a worktree.
3. **Agents write in the worktree; the session stays in the main checkout.**
   The worktree is `../<project>.worktrees/<run-id>` on branch `run/<run-id>`
   (the sibling directory C3 already allows). `ccpr init` makes the worktree
   directory a permitted directory in the user-local
   `.claude/settings.local.json`, never in a committed file (C1, C2, IC-231).
   The hooks already resolve a worktree to the main checkout
   (`src/ccpr/hooks/payload.py`, `src/ccpr/hooks/team.py`). Protected paths are
   checked as in ADR 0012: before the merge the branch diff may list nothing
   under `.ccpr-state/`, `.claude/` (apart from `.claude/agent-memory/`) or
   `.ccpr-local/`, and not `ccpr.config.yml`.
4. **Gate criteria look at the tree their subject lives in.**

   | Criterion | Checks |
   |---|---|
   | `read-only` | both the main checkout and the run's worktree; neither may change |
   | `unchanged` | both trees; an agent may also write into the main checkout by mistake |
   | `command` (tests, lint) | the run's worktree |
   | `artifact` | the main checkout, where `ccpr step done` commits step outputs |

   Checking the worktree alone would hide a write into the main checkout, the
   case C6 calls invisible in git.
5. **Landing pulls `main` in first.** A landing step before the DoD gate:
   - If `main` moved in code since the branch started
     (`git diff --quiet <branch base> main -- . ':!.ccpr-state'` fails), merge
     `main` into the run branch inside the worktree. Otherwise skip this.
   - A conflict is resolved by `senior-developer` in the worktree, and a
     `code-reviewer` reviews only the resolution.
   - The DoD gate then tests the combined result.
   - `git merge --no-ff run/<run-id>` into `main` is then free of conflicts.
     The worktree is removed and the branch deleted, then the run closes.

   Merging first and testing on `main` was rejected: a red result leaves `main`
   red until the merge is reverted.

**The review range** of a run becomes the commits on `run/<run-id>` that
`main` does not reach (`git log main..run/<run-id>`, diff
`git diff main...run/<run-id>`). Case 1 and case 2 above no longer reach it.

## Consequences

- Several runs may be open in one checkout, each with its own worktree.
  Pausing a run for a quick fix needs no special handling.
- Parallel runs wait for each other at landing: only one full suite runs at a
  time (rule in `.claude/rules/test-runs.md`).
- A writing `ccpr` command refuses while the main checkout has a `run/*`
  branch checked out, as it does for `item/*` today.
- Step texts that name `run_base..HEAD` change to the new range: the review
  phase (`manifest.md`, `review.md`) and every other user found when this is
  built.

## Open points

These were not decided on 10.11.2026 and need a decision before the build:

1. **Which recipes get a worktree.** Proposal: the code-building recipes
   (`change`, `bugfix`). Recipes that only write state or documents
   (`inbox-triage`, `backlog-review`, `release`, `tutor`) stay as today.
2. **The sprint.** `software-project` already builds items in worktrees
   (ADR 0012), with the sprint branch checked out in the main checkout. Either
   it keeps that model and case 3 is fixed on its own (proposal: the ranges
   exclude what `sprint_base` reaches, e.g.
   `git log <iteration_base>..HEAD --not <sprint_base>`), or the sprint branch
   moves into a run worktree too.
3. **`additionalDirectories`.** Not yet tested: whether a directory entry in
   `.claude/settings.local.json` lets subagents of an interactive session
   write in the worktree without a prompt. This is the first thing to check
   when building; if it does not hold, decision 3 has to be revisited.
4. **Migration.** What happens to a run that is open when the new version is
   installed (finish it the old way, or refuse until it is closed).
