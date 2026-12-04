# 0012 Sprint build: one linked git worktree per item

- Status: Accepted, implemented
- Date: 14.10.2026
- Related: [ADR 0001](0001-write-protection-layers.md) (its worktree rule is
  history, see below), [ADR 0009](0009-installation-as-a-python-package.md)
  (project root), [ADR 0010](0010-wall-check-request.md) (protection model)

*04.12.2026 (IC-441): worktrees moved from the sibling directory into `.ccpr-worktrees/` inside the project.*

## Context

The `build` step of the `p5-sprint` phase
(`src/ccpr/data/phases/p5-sprint/build.md`) builds the items of a sprint one
after the other, each by `senior-developer` under the orchestrator. Two facts
shape where the code of an item can be built:

- The engine commits its own state (the run file, the item files of the
  `files` provider) on whatever branch is checked out in the main checkout.
- Items depend on each other: a dependent item must see the code of its
  predecessors.

[ADR 0001](0001-write-protection-layers.md) mentions the item worktrees only
as a zone of its path guard (its lines on "the same zones inside a linked git
worktree"). That guard is gone ([ADR 0010](0010-wall-check-request.md)), and
no ADR recorded the worktree design itself; it lived only in the step file.
On 14.10.2026 it was decided that the worktrees stay.

## Decision

**Worktrees stay.** The design the step file describes is the decision:

- **The main checkout stays on its integration branch** and every `ccpr`
  command runs there, by the orchestrator. During a sprint the integration
  branch is the sprint branch `sprint/<name>`; the base branch (`sprint_base`)
  receives the whole sprint only when `ccpr decide` merges it.
- **Code is built in a linked worktree on its own branch** `item/<id>`,
  created with `git worktree add -b item/<id> <worktree> <integration branch>`
  at `.ccpr-worktrees/<id>` inside the project. `ccpr init` lists that
  directory in the managed block of `.gitignore`, and no `additionalDirectories`
  entry or `--add-dir` is needed.
- **An item reaches the integration branch only through a merge commit** after
  review, acceptance and a protected-path check: the branch diff may list
  nothing under `.ccpr-state/`, `.claude/` (apart from
  `.claude/agent-memory/`) or `.ccpr-local/`, and not `ccpr.config.yml`. After
  a merge the orchestrator removes the worktree and deletes the branch.
- **A parked item keeps its branch and worktree** for the next sprint; the
  next build rebases the branch on the integration branch, or asks when the
  worktree is dirty, inconsistent or the rebase conflicts.
- **The worktree holds a stale copy of `.ccpr-state/`.** Nobody uses or
  commits it. A bare `ccpr` typed inside a worktree acts on the main checkout,
  because the project root is the parent of the git common directory
  ([ADR 0009](0009-installation-as-a-python-package.md), Addendum 14.10.2026);
  so does `--project <worktree>`. A writing command refuses while the main
  checkout itself has an `item/*` branch checked out.
- **Subagents never run `ccpr`.** They report results and questions to the
  orchestrator, which runs every `ccpr` command.

## Consequences

- Engine state commits never land on an item branch, and the state of a
  half-built item never reaches the sprint branch except through the merge.
- A dependent item starts from the sprint branch and so sees the merged code
  of its predecessors.
- The protection of the state files inside a worktree is a request (the step
  file) plus a check (the protected-path diff before the merge) in the sense
  of [ADR 0010](0010-wall-check-request.md), not a wall. The worktree rule of
  ADR 0001 describes a guard that no longer exists.
- Git keeps the worktree metadata under `<git common dir>/worktrees/`. The
  worktrees themselves lie inside the project, in `.ccpr-worktrees/`, so ccpr
  creates nothing outside the project and its git directory, apart from the
  credentials file.

## Addendum 11.11.2026: the environment of a worktree

- `git worktree add` does not copy ignored paths such as `.venv`, so a new
  worktree has no project environment and the tests command cannot run there.
- A project names how a new worktree gets its environment in `commands.setup`
  of `ccpr.config.yml`: optional, next to `tests` and `lint`; without it
  nothing runs; changed only through `ccpr config write`. The engine runs it:
  `ccpr sprint worktree <id>` creates the worktree and runs `commands.setup`
  in it, without a shell like the gate's commands, and the build step calls
  only that command. The run worktrees of ADR 0013 will use the same function.
- The setup runs with the same trust as the `tests` command: project-configured,
  read from the main checkout's `ccpr.config.yml`, with the item worktree as
  its working directory, so it runs item-branch code.
- The main checkout's `.venv` cannot be reused: with an editable install it
  imports the main checkout's `src/`, so reusing, copying or linking it tests
  the wrong code. Measured: a fresh `uv venv` plus
  `uv pip install -e . pytest pytest-xdist ruff` in a clone took 0.75 s with a
  warm uv cache (30 MB) and imports the clone's code.
- Rejected: a fixed command per project type; the session running the setup
  through Bash.

## Addendum 13.11.2026: the sprint branch lives in the sprint's own worktree

[ADR 0013](0013-one-worktree-per-run.md) decision 7 moved the sprint into a worktree; this addendum records
what changed here. The decisions of this record about items stand.

- `ccpr sprint start` creates `.ccpr-worktrees/<run id>` on a new branch `sprint/<name>` from the branch
  checked out in the main checkout, runs `commands.setup` there and records `sprint_worktree` in the run file
  (left out while false). The main checkout stays on its base branch (`sprint_base`) and the engine's state, the
  sprint document and every document a step commits stay on it.
- The "integration branch" of this record is `sprint/<name>` in the sprint worktree: `ccpr sprint worktree
  <id>` takes `--run`, branches the item from the sprint branch of that run and rebases it onto it, and the build
  merges an accepted item there with `git -C <sprint worktree> merge`.
- The sprint's range is `main..sprint/<name>` (diff `main...sprint/<name>`), so a base that `close-stories` merged
  in is not in it. `close-stories` lands the base branch with `ccpr runs land`; the `sprint-branch` criterion asks
  for the landed sprint worktree and leaves out what the phase commits on the base itself.
- `ccpr decide` merges the sprint branch into the base branch with `--no-ff` from the main checkout, records the
  decision, removes the worktree without `--force` and deletes the branch; `discard-sprint`, an abort and `runs
  abandon` remove the worktree and keep the branch.
- A writing command refuses while the main checkout has a `sprint/*` branch checked out, except for an open run
  that started its sprint there before this change, which finishes the old way (ADR 0013 decision 9). The sprint
  branch checked out in the main checkout, described above, is history for every other run.
- The unattended runner checks both the main checkout and the sprint worktree, and its sessions start in the main
  checkout and reach the sprint worktree with `git -C`: the note on decision 7 of ADR 0013 has the reasons.
