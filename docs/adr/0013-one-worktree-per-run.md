# 0013 One linked git worktree per run

- Status: Accepted 11.11.2026 by Jonas, after reading it with Olli on
  10.11.2026 (decisions 1 to 10 taken by Olli with Jonas on 10.11.2026;
  decision 8 checked on 11.11.2026; not built)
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
and reaches `main` through a merge commit. `main` stands for the project's
base branch throughout this record. The rest of this section records the
decisions behind that.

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

   > **Note 13.11.2026 (IC-314):** the order when the definition of done
   > passes is the merge of `run/<run-id>` into `main`, then the close commit,
   > then `git worktree remove` without `--force`, then `git branch -d`. A
   > failure after the merge never undoes it. A run in a worktree also needs
   > the criterion `landed`, which fails while `main` has a change outside
   > `.ccpr-state` that the run branch lacks, so a landing that happened before
   > `main` moved again is done again.

   Merging first and testing on `main` was rejected: a red result leaves `main`
   red until the merge is reverted.

6. **A recipe opts in with a field.** A recipe that builds code sets
   `worktree: true` in its frontmatter (an extension by a new name, as
   [ADR 0007](0007-recipe-and-phase-model.md) allows); the engine does not
   derive it from a team. Shipped: `bugfix`. Project-local: this repository's
   `change`. Recipes that only write state or documents (`inbox-triage`,
   `backlog-review`, `release`, `project-setup`, `tutor`) leave the field out
   and work as today.
7. **The sprint moves into a worktree too.** The main checkout is always on
   `main`. The sprint's integration branch `sprint/<name>` lives in the
   sprint run's worktree; the item worktrees of ADR 0012 branch from it and
   are merged into it there. The sprint's run state is committed on `main`
   (decision 1). Every range of the sprint (holistic review, constitution
   check) excludes what `main` reaches, so a base merged in by
   `close-stories` (case 3) no longer reaches it. The sprint lands on `main`
   as in decision 5. The unattended runner (`ccpr sprint run`,
   `src/ccpr/engine/sprintrun.py`) takes the sprint run's worktree as its
   integration checkout: it checks that worktree (clean, on `sprint/<name>`,
   no git operation in progress) instead of the main checkout, starts its
   headless sessions there and merges the items there. This changes [ADR 0012](0012-sprint-item-worktrees.md),
   which gets an addendum when this is built.

   > **Note 13.11.2026 (IC-316):** the runner's headless sessions start in the
   > main checkout (the project root), not in the sprint worktree as this
   > decision says. They reach the sprint branch with `git -C <sprint worktree>`
   > under allow rules that name that exact path. A session whose working
   > directory is a worktree is unchecked (decision 8), and the worktree has no
   > `.claude/settings.local.json`. The runner checks both checkouts, not the
   > sprint worktree instead of the main checkout: the main checkout clean and on
   > `sprint_base`, the sprint worktree clean and on `sprint/<name>`.
8. **The permitted directory was checked first (11.11.2026, Claude Code
   2.1.322).** With `permissions.additionalDirectories` naming the worktree
   directory in `.claude/settings.local.json`, subagents write (Write, Edit)
   and read in the worktree without a prompt in an interactive session in
   accept-edits mode: checked for `senior-developer` (Write, Edit) and
   `code-reviewer` (Read) and, headless, for a general-purpose subagent.
   Without the entry a headless accept-edits session is denied the write, and
   the `code-reviewer` read; in auto mode the writes pass without the entry.
   The headless checks ran before the workspace trust dialog was accepted
   (their controls under the same condition), the interactive ones after.
   Decision 3 stands.
   - An absolute entry works for the main session and the subagents above. A
     relative entry (`../<project>.worktrees`) works headless for the main
     session and a `senior-developer` subagent.
   - The real-path entry does not cover a path through a symlink to the
     worktree directory (headless: denied; interactive: prompted, and the
     answer was No). An extra entry
     naming the symlink path made it work (headless only).
   - `cd <worktree> && git status --short` was blocked by a Claude Code check
     for a `cd` before a version-control command. Measured by the main
     session, headless in accept-edits mode, with no allow rule, with
     `Bash(git status:*)`, with `Bash(cd:*)` and `Bash(git:*)`, and with the
     sprint runner's form (`Bash(cd)`, `Bash(cd *)`, `Bash(git status)`,
     `Bash(git status *)`); interactively in accept-edits mode a
     general-purpose subagent's command prompted, and the answer was No.
     `cd <worktree> && ls` passed headless for a `senior-developer` subagent
     with `Bash(cd *)` and `Bash(ls *)` allowed, and for a general-purpose
     subagent; the main session's `cd <worktree> && ls .` passed with `cd` and
     `ls` allow rules. `git -C <worktree> status --short` (main session,
     headless) passed with `Bash(git status:*)` and `Bash(git -C:*)`. Step texts and
     briefings for worktrees use `git -C <worktree>` where it passes the same
     check; each git subcommand needs its own check and allow rule, and for
     the sprint runner this is IC-312.
   - To repeat it: in a throwaway git repo `<scratch>/proj` with a worktree
     made by `git worktree add -b run/x ../proj.worktrees/run-x`, set
     `{"permissions": {"additionalDirectories": ["<scratch>/proj.worktrees"]}}`
     in `<scratch>/proj/.claude/settings.local.json`. For the
     `senior-developer` and `code-reviewer` checks, copy the project agents
     into `<scratch>/proj/.claude/agents/`. Headless, from `<scratch>/proj`:
     `claude -p "<prompt>" --permission-mode acceptEdits --output-format json
     --allowedTools 'Bash(git status:*)' 'Bash(git -C:*)'`,
     with a prompt that has a subagent Write `<scratch>/proj.worktrees/run-x/<file>`,
     Edit it, and run `git -C <scratch>/proj.worktrees/run-x status --short`
     (it passes only with those two allow rules; without them it is denied;
     `cd <scratch>/proj.worktrees/run-x && git status --short` shows the
     block). Interactively, the same prompt in `claude`
     started in `<scratch>/proj`, in accept-edits mode. Compare with the entry
     removed.
   - Not checked: relative and symlink entries interactively; auto mode
     headless; git subcommands other than `status`; other allow-rule forms and
     other modes for the `cd <worktree> && git ...` block; a session whose
     working directory is the worktree; Bash by a subagent in the worktree
     interactively in accept-edits mode (the one interactive Bash check ran
     `cd ... && git` and prompted); `git -C <worktree>` interactively; a
     `code-reviewer` Read through a relative or symlink entry.
9. **Open runs finish the old way.** The run file records at `runs start`
   whether the run builds in a worktree. A run file without that record is
   run as before, so a run open at the upgrade is not broken; only runs
   started with the new version get a worktree. The record is left out while
   it has its default value, since older ccpr loaders reject unknown fields.

   > **Note 01.12.2026 (IC-320):** the paths kept for runs open at the upgrade
   > are removed. A writing command is refused while the main checkout is on
   > a `sprint/*` branch, also for an open run that recorded a sprint without
   > a worktree, and the criterion `sprint-branch` fails for such a sprint
   > with the way out `ccpr runs abandon`.
10. **The sprint runner picks its run among several open runs.** With a
    worktree per run, several open runs are the normal case, and today
    `ccpr sprint run` without `--run` refuses as soon as more than one run is
    open. Without `--run` it takes the only open run that has a sprint for
    its iteration (`ccpr sprint start` was run). If there are several, it
    refuses and names them; if there is none, it refuses as today. `--run`
    still wins. The runner itself is to be tested again before this is built:
    its last test run by hand did not succeed, and the cause was not recorded.

**The review range** of a run becomes the commits on `run/<run-id>` that
`main` does not reach (`git log main..run/<run-id>`, diff
`git diff main...run/<run-id>`). Case 1 and case 2 above no longer reach it.

## Consequences

- Several runs may be open in one checkout, each with its own worktree,
  including during a sprint. Pausing a run for a quick fix needs no special
  handling.
- Parallel runs wait for each other at landing: only one full suite runs at a
  time (rule in `.claude/rules/test-runs.md`).
- A writing `ccpr` command refuses while the main checkout has a `run/*`,
  `sprint/*` or `item/*` branch checked out; today it refuses for `item/*`
  only.
- Step texts that name `run_base..HEAD` or `iteration_base..HEAD` change to
  the new ranges: the review phase (`manifest.md`, `review.md`), the
  holistic review, `p5-sprint` and every other user found when this is built.
- ADR 0012 describes the sprint branch in the main checkout; that part becomes
  history with decision 7.
