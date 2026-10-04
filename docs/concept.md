# ccpr concept

Why ccpr exists, what it stands for and where it stops. This page owns the
vision, the principles, the terms, the operating model and the scope. It does
not repeat how things work in detail: for that see the
[README](../README.md), the [handbook](handbook/README.md) and the
[design decisions](adr/README.md).

## Vision and problem

One heavy, fixed pipeline fits no small job. A bugfix or a tutoring session
does not need a long phase list, a large team and a release-grade process.
Run through the big process anyway and the rules are wrong, the team is too
large and there is no matching definition of done. Ask people to remember the
commands, phases and steps of such a pipeline and they stop using it.

ccpr turns this around. You name the job ("let's do a bugfix"). That settles
which process applies, who is on the team and when the job is done. The
orchestrator, the main Claude Code session, leads you through it. Nobody has
to know a command.

## Principles

Each principle comes with the reason for it.

- **The recipe is the process.** A recipe fixes phases, steps, teams, checks
  and repetitions, so the process is data that can be validated, not habit.
- **The orchestrator leads, the human decides.** You talk in natural
  language. Human-only actions (`ccpr decide`, `ccpr runs abandon`,
  `ccpr runs upgrade` and judging a `manual` criterion with
  `ccpr gate --judge`) raise a permission prompt, so an agent cannot decide
  for you ([ADR 0001](adr/0001-write-protection-layers.md)).
- **Fixed order, no deviations.** Someone who needs another process uses or
  writes another recipe. The few sanctioned ways out of the order are listed
  in [ADR 0007](adr/0007-recipe-and-phase-model.md).
- **Enforced by hooks, not requested in prompts.** A prompt is a request; a
  hook is a wall. What must hold is checked by hooks and the engine
  ([ADR 0001](adr/0001-write-protection-layers.md),
  [ADR 0005](adr/0005-team-mcp-guards-and-context-hooks.md)).
- **One source of truth.** Every fact lives in one place. Run state is the
  run file's frontmatter and its commit history, committed with the project;
  work-item facts live with the work items. Derived values are computed, not stored
  ([ADR 0002](adr/0002-work-items-and-conditional-gate-passes.md),
  [ADR 0004](adr/0004-run-state-flow-and-gate-engine.md)).
- **Deterministic core.** The engine computes the next step and the open
  criteria from the recipe and the run file. The orchestrator only translates
  between language and state, so a misreading cannot move a run
  ([ADR 0004](adr/0004-run-state-flow-and-gate-engine.md)).
- **Headless-capable and machine-readable.** Commands that report state can
  print JSON. This is not universal: not every command has `--json`, and a
  human judgement needs an interactive prompt.
- **ccpr lives in the project.** It is installed as a submodule and writes
  nothing to `~/.claude`. The one deliberate file outside the project is the
  credentials file, so a token never lands in git
  ([ADR 0006](adr/0006-installation-model.md),
  [ADR 0003](adr/0003-credentials-outside-the-repository.md)).
- **Claude Code built-ins first.** Agent memory, rules and hooks are used
  instead of rebuilt, so ccpr has less code and what it learns sits where
  Claude Code is documented to read it (not verified live,
  [ADR 0008](adr/0008-project-knowledge-and-instincts.md)).
- **No language setting.** ccpr has no language field; the shipped recipes,
  phases and agents are written in English and the agents communicate in
  English (`agents/*.md`). The language of the conversation is the user's.

## Two axes

| Axis | Question | Lives in |
| --- | --- | --- |
| Project configuration | Where and with what do we work? | `ccpr.config.yml`: `work_items` provider, `companion_level`, `regulatory`, `commands`, `recipe_sources`, `project` |
| Recipe run | What are we doing, with whom, and when are we done? | The run file in `.ccpr-state/runs/` |

The configuration is stable and project-wide. A run is one pass through one
recipe. There is no default recipe and no stack field: which recipe fits is
decided per job, and the stack is recorded by `project-setup` as project
knowledge, not as configuration.

## Terms

| Term | Meaning |
| --- | --- |
| Recipe | The process for one kind of job: ordered phases, a team per phase, a definition of done. |
| Phase | A reusable block of a recipe with its own team, steps, expected documents and exit gate. It can repeat, for example once per sprint. |
| Step | One task inside a phase, described in its own file. |
| Team | The agents allowed to work in a phase. |
| Exit criterion | A typed check at the end of a phase: a file, a command, a review, a human confirmation, a work-item state or an empty inbox. |
| Definition of done | The criteria at recipe level, checked when the last phase is through. |
| Gate | The check that evaluates exit criteria and the definition of done. |
| Run | One concrete pass through a recipe; it can last months. Its state is the run file's frontmatter, its commit history and the work items. |
| Engine | The deterministic core: reads recipes and run files, computes the next step, checks gates, writes state. |
| Orchestrator | The main Claude Code session. It drives the engine and delegates steps to the team. |
| Project knowledge | What a project learned beyond ccpr: rules and agent memory in Claude Code's own locations, plus its own recipes. |
| Work item, epic, milestone, sprint | A work item is a tracked unit of work (epic, story, bug, task). An epic groups items and, for a run that has one, is the run's work item; a milestone is a project-wide version; a sprint is a project-wide named batch. Providers: `files` or `youtrack` ([ADR 0002](adr/0002-work-items-and-conditional-gate-passes.md)). |
| Inbox | Where agents file findings outside their own step ([ADR 0004](adr/0004-run-state-flow-and-gate-engine.md)). |
| Guard | A hook that blocks what the recipe does not allow ([ADR 0001](adr/0001-write-protection-layers.md)). |
| Retro | The shared phase in which the orchestrator reflects on the run and records instincts. |
| Instinct | A lesson from a run, recorded as a reviewed commit with an `Instinct:` trailer ([ADR 0008](adr/0008-project-knowledge-and-instincts.md)). |

## Operating model

- **Natural language.** You start Claude in the project. If no
  `ccpr.config.yml` exists, the orchestrator offers `project-setup`. If a run
  is open it reports its state; with several open runs it asks which to
  resume. The greeting also shows the inbox count when entries are open.
- **Companion level.** `companion_level` (`step`, `phase`, `exceptions`) says
  how often the orchestrator checks in. Only the orchestrator brief reads it:
  it is prompt-level, with no engine or hook enforcement.
- **It always stops** at a manual criterion, a decision, the third failed
  attempt at a gate and a run handoff, whatever the level.
- **Status line.** A hook adds one line with the bound run's computed state
  to each prompt (a hint when runs are open but none is bound). It is
  recomputed every time, so a phase change or `/compact` shows up at once
  ([ADR 0005](adr/0005-team-mcp-guards-and-context-hooks.md)).
- **Session and run.** Which run a session belongs to is recorded locally per
  session, not in the repository, so two terminals can work on two runs.
- **Emergency exit.** The engine commands are available to you directly, for
  a stuck run, for debugging and for headless use
  ([commands](handbook/commands.md)). They can do only what the engine allows
  itself: no skipping, no jumping back, no writing the run file by hand
  ([ADR 0004](adr/0004-run-state-flow-and-gate-engine.md)). The command set
  does not grow with recipes: there are no commands per phase or per recipe.
- **No ticket-type mapping.** Nothing maps a ticket type to a recipe. The
  orchestrator proposes one from the request, and you decide. A recipe may
  limit which item type it accepts (`work_item.types`).
- **Claiming.** Work is claimed by visibility and a warning, not by a lock
  ([ADR 0002](adr/0002-work-items-and-conditional-gate-passes.md)).

## Scope

**Shipped**

- Five recipes (`tutor`, `bugfix`, `inbox-triage`, `project-setup`,
  `software-project`) plus shared phases such as `holistic-review` and
  `retro`; see the [recipe guides](handbook/README.md#recipe-guides).
- `software-project` runs from discovery through QA. It has no release or
  operations phases. A `release` recipe is planned, not built.
- The regulatory-pack mechanism is built (`regulatory:` in the config); no
  pack ships.

**Non-goal.** ccpr has no server, no database and no user management; state
is files in the project's git repository and, for work items, the tracker.

## Known limits

- **Guards are guard rails, not a sandbox.** They stop an over-eager agent
  from straying. They do not stop an adversarial session
  ([ADR 0001](adr/0001-write-protection-layers.md)).
- **Native Claude Code behaviour.** ccpr relies on features that change.
  Some assumptions are marked "not verified live"
  ([ADR 0008](adr/0008-project-knowledge-and-instincts.md), the
  [commands](handbook/commands.md) and [ending a run](handbook/ending-a-run.md)
  handbook pages); [ADR 0005](adr/0005-team-mcp-guards-and-context-hooks.md)
  lists hook behaviours that still need a manual check in a real Claude Code
  session.
- **The bugfix check is guidance.** The warning that a reported bug is
  already part of an open sprint is advice to the orchestrator in the
  `bugfix` recipe. The engine does not enforce it.
- **Start-up context is not measured.** SessionStart lists are capped, but
  nothing measures the total context loaded at the start of a session.
- **Instinct trailers and squash merges.** No CI check verifies that
  `Instinct:` trailers survive a squash merge
  ([ADR 0008](adr/0008-project-knowledge-and-instincts.md)).

## Where to read more

- [README](../README.md): pitch, install, session start, shipped recipes.
- [Handbook](handbook/README.md): storage, commands, ending a run, one guide
  per recipe.
- [ADR index](adr/README.md): why each part is built the way it is.
