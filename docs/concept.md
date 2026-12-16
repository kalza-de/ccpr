# ccpr concept

Why ccpr exists, what it stands for and where it stops. This page owns the
vision, the principles, the terms, the operating model and the scope. It does
not repeat how things work in detail: for that see the
[README](../README.md), the [handbook](handbook/README.md) and the
[design decisions](adr/README.md).

> **Partly target state.** The protection model (ADR 0010), the installation
> as a package (ADR 0009) and the engine simplifications of ADR 0011 are
> implemented. Only the provider interface (ADR 0011) is still target state.
> Where this page differs from the code today, the
> [handbook](handbook/README.md) describes current behaviour.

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

## Goals

1. **Modular.** A recipe puts phases and agents together; a few engine
   commands instead of one command per phase; one gate with the phase's
   criteria instead of a gate per phase. Reached.
2. **Project knowledge in the project.** Reached; the move to an installed
   package ([ADR 0009](adr/0009-installation-as-a-python-package.md)) makes
   the split between framework and project knowledge cleaner.
3. **Less complex.** Not reached yet. Two causes:
   - the rule "a prompt is a request, a hook is a wall", which turned every
     concern into a wall that then needed protecting
     ([ADR 0010](adr/0010-wall-check-request.md));
   - the unstated rule "nothing may happen halfway", which built every
     capability out for every conceivable interruption, above all between git
     and the tracker ([ADR 0011](adr/0011-less-engine-machinery.md)).

## Principles

Each principle comes with the reason for it.

- **The recipe is the process.** A recipe fixes phases, steps, teams, checks
  and repetitions, so the process is data that can be validated, not habit.
- **The orchestrator leads, the human decides.** You talk in natural
  language. Human-only actions (`ccpr decide`, `ccpr runs abandon`,
  judging a `manual` criterion with `ccpr gate-manual`,
  `ccpr config pin-version` and `ccpr config permission-mode`) raise a permission
  prompt, so an agent cannot decide for you
  ([ADR 0010](adr/0010-wall-check-request.md)).
- **Fixed order, no deviations.** Someone who needs another process uses or
  writes another recipe. The few sanctioned ways out of the order are listed
  in [ADR 0007](adr/0007-recipe-and-phase-model.md).
- **Wall, check, request.** Trust the agents, but check before a mistake gets
  expensive. A wall (hook or permission rule) only where a mistake is
  expensive, irreversible or invisible; a check at the gate where it is
  visible and repairable; a request in the prompt where it is cheap. A wall
  must be cheap: if it needs another wall to hold, it is a check
  ([ADR 0010](adr/0010-wall-check-request.md)).
- **A capability stays only if someone uses it today.** What is meant for
  later users is built when they exist
  ([ADR 0011](adr/0011-less-engine-machinery.md)).
- **The tracker is informed, not kept in sync.** The engine writes its own
  state locally and atomically. A failed tracker write is a warning with the
  command that repairs it, not a guarantee across both systems
  ([ADR 0011](adr/0011-less-engine-machinery.md)).
- **One source of truth.** Every fact lives in one place. Run state is the
  run file's frontmatter and its commit history, committed with the project;
  work-item facts live with the work items. Derived values are computed, not
  stored ([ADR 0002](adr/0002-work-items-and-conditional-gate-passes.md),
  [ADR 0004](adr/0004-run-state-flow-and-gate-engine.md)).
- **Deterministic core.** The engine computes the next step and the open
  criteria from the recipe and the run file. The orchestrator only translates
  between language and state, so a misreading cannot move a run
  ([ADR 0004](adr/0004-run-state-flow-and-gate-engine.md)).
- **Headless-capable and machine-readable.** Commands that report state can
  print JSON. This is not universal: not every command has `--json`, and a
  human judgement needs an interactive prompt.
- **Framework global, knowledge in the project.** ccpr is a Python package
  installed once per machine. Everything specific to a project is versioned
  in the project. ccpr writes nothing to `~/.claude`; the one deliberate file
  outside the project is the credentials file, so a token never lands in git
  ([ADR 0009](adr/0009-installation-as-a-python-package.md),
  [ADR 0003](adr/0003-credentials-outside-the-repository.md)).
- **Claude Code built-ins first.** Agent memory, rules, hooks and permission
  rules (`deny`, `ask`, allow) are used instead of rebuilt, so ccpr has less
  code and what it learns sits where Claude Code is documented to read it.
  Critical assumptions are verified live
  ([ADR 0008](adr/0008-project-knowledge-and-instincts.md)).
- **No language setting.** ccpr has no language field; the shipped recipes,
  phases and agents are written in English and the agents communicate in
  English (`agents/*.md`). The language of the conversation is the user's.
- **Platforms:** Linux and macOS. No Windows.

## Two axes

| Axis | Question | Lives in |
| --- | --- | --- |
| Project configuration | Where and with what do we work? | `ccpr.config.yml`: `work_items` provider, `companion_level`, `regulatory`, `commands`, `recipe_sources`, `project`, the expected `ccpr_version` |
| Recipe run | What are we doing, with whom, and when are we done? | The run file in `.ccpr-state/runs/` |

The configuration is stable and project-wide. A run is one pass through one
recipe. There is no default recipe and no stack field: which recipe fits is
decided per job, and the stack is recorded by `project-setup` as project
knowledge, not as configuration.

## Protection model

Summary of [ADR 0010](adr/0010-wall-check-request.md). The threat model is an
over-eager agent, not an attacker; what an agent changes in the project lands
in git, where it is visible and repairable. Walls remain where roles are
concerned (who works, who decides), not to protect files.

| Level | Mechanisms |
| --- | --- |
| Wall (hook) | Team guard, the only hook that blocks; it fails closed on any error, including a missing `ccpr` executable |
| Wall (Claude Code built-ins) | `SendMessage` deny; `ask` rules for the human decisions (`decide`, `runs abandon`, `gate-manual`, `config pin-version`, `config permission-mode`); deny rules for writes to run files, `.claude/settings*.json` and `ccpr.config.yml`; in the autopilot the allow-list of the headless sessions |
| Check | Gate criterion `unchanged`; read-only phases leave the working tree unchanged; schema check of all frontmatter; run file valid (a difference from `HEAD` only warns); inbox validation on ingest; protected paths before each runner merge; version mismatch |
| Request | Everything else: engine transitions only by the orchestrator, no subagent sets items to `done`, agent definitions are not adapted |

**`unchanged`**: "these paths are unchanged since the phase started", based
on a content tree of the working tree that the run file records when the
phase starts (for the DoD, when the run starts), so an edit already present
then does not count; it covers the diff and new untracked files. Default paths for phases with subagents: `.ccpr-custom/`,
`ccpr.config.yml`, `.claude/rules/constitution.md`. A phase that has to change one of them
(`project-setup`, `retro`) declares it in its manifest (`may_change`).

**Engine commits.** Every engine command commits its state at once; the run
file is never dirty between two commands. A run file that differs from `HEAD`
is a warning only, with no gate check and no stop of every command
([ADR 0011](adr/0011-less-engine-machinery.md)).

## Installation and layout

Summary of [ADR 0009](adr/0009-installation-as-a-python-package.md).

- One install per machine (`uv tool install`, from the `stable` branch of
  the public repository, or from a concrete git tag). Both work-item providers ship in the package.
- `ccpr init` per project and clone: technical, no questions, idempotent.
  It creates the directories, copies the agents (gitignored, always
  overwritten), merges hook registrations and permission rules into
  `.claude/settings.json` and runs a self-test. A Claude Code plugin is not
  used: it could not set the permission rules, so `init` would stay anyway.
- The `project-setup` recipe does the configuration: provider, gate
  commands, constitution, and on request the permission mode for this
  person and project (`.claude/settings.local.json`, never global, never
  committed). ccpr never changes the mode on its own: the human-only command
  `ccpr config permission-mode` writes it, on request.
- Project knowledge: `specialize` first asks the human a fixed list
  (languages and versions, frameworks, data storage, test/lint/format tools,
  build/CI/hosting, conventions and no-gos, legacy versus target), shows what
  `ccpr config detect` found as defaults, records the answers as "stated by
  the human", then reads the code and marks contradictions. A project without
  code gets rules from what was stated, marked as planned.
- The config records the expected ccpr version, a run file the version it
  started with. A newer installed version warns; an older one is refused.

```text
<project>/
  ccpr.config.yml        # incl. ccpr_version
  .ccpr-custom/  .ccpr-state/
  .claude/
    agents/              # copied by `ccpr init`, gitignored
    agent-memory/  rules/
    settings.json        # hooks and permission rules
```

## Terms

| Term | Meaning |
| --- | --- |
| Recipe | The process for one kind of job: ordered phases, a team per phase, a definition of done. |
| Phase | A reusable block of a recipe with its own team, steps, expected documents and exit gate. It can repeat, for example once per sprint. |
| Step | One task inside a phase, described in its own file. |
| Team | The agents allowed to work in a phase. |
| Exit criterion | A typed check at the end of a phase: a file, a command, a review, a human confirmation, a work-item state, an empty inbox, the sprint branch landed in its worktree, or unchanged paths. |
| Definition of done | The criteria at recipe level, checked when the last phase is through. |
| Gate | The check that evaluates exit criteria and the definition of done. |
| Run | One concrete pass through a recipe; it can last months. Its state is the run file's frontmatter, its commit history and the work items. |
| Engine | The deterministic core: reads recipes and run files, computes the next step, checks gates, writes state. |
| Orchestrator | The main Claude Code session. It drives the engine and delegates steps to the team. |
| Project knowledge | What a project learned beyond ccpr: rules and agent memory in Claude Code's own locations, plus its own recipes. |
| Work item, epic, milestone, sprint | A work item is a tracked unit of work (epic, story, bug, task). An epic groups items and, for a run that has one, is the run's work item; a milestone is a project-wide version; a sprint is a project-wide named batch ([ADR 0002](adr/0002-work-items-and-conditional-gate-passes.md)). |
| Provider | The module that connects a work-item tracker (`files`, `youtrack`), behind an interface in the core ([ADR 0011](adr/0011-less-engine-machinery.md)). |
| Inbox | Where agents file findings outside their own step ([ADR 0004](adr/0004-run-state-flow-and-gate-engine.md)). |
| Guard | A hook that enforces a wall. One remains: the team guard ([ADR 0010](adr/0010-wall-check-request.md)). |
| Check | A deterministic check at the gate that makes a deviation visible instead of forbidding it beforehand ([ADR 0010](adr/0010-wall-check-request.md)). |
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
- **No claiming.** A run start sets its item to `in-progress` and assigns it
  to the person acting; that visibility is all. A run that ends without a
  result puts its item back to `open`
  ([ADR 0011](adr/0011-less-engine-machinery.md)).

## Autopilot: `ccpr sprint run`

In the sprint phase of `software-project`, planning and closing are
interactive. In between, `ccpr sprint run`, started by the human in a
terminal, builds every `ready` item in its own fresh headless session and
worktree, with review, acceptance by the QA agent and a merge. Questions go
to the ticket; the item goes back to `open` and waits for the sprint's end.
It works with both providers.

**Quarantine through a sprint branch.** `ccpr sprint start` creates `sprint/<n>` in a worktree of its own,
`.ccpr-worktrees/<run id>` inside the project, from the branch that is checked out (recorded as the run's `sprint_base`); the
main checkout stays on that base branch, where the engine commits its state. Items merge into the sprint branch in
that worktree after their own checks; dependent items start from there and see their predecessors' code. Only the
whole sprint goes to the base branch, at the sprint's end: `close-stories` first runs `ccpr runs land`, which
merges the base branch into the sprint branch, an engine-checked criterion of the sprint gate (`sprint-branch`)
fails until the sprint branch has what the base changed in code (what the phase itself commits on the base does
not count), so the gate covers the sprint's review range `<base>..sprint/<n>` (protected paths, tests,
holistic review), which a base merged in does not reach, and the human's `ccpr decide` is the approval: it merges
the sprint branch into the base with `--no-ff` from the main checkout, then removes the sprint worktree and
deletes the branch. For a sprint in its worktree the runner checks the main checkout (clean, on the base branch) and the sprint
worktree (clean, on `sprint/<n>`), looks for the merge of a finished item in the sprint worktree, and starts its
sessions in the main checkout, where they reach the sprint worktree with `git -C`. It records the branch it
started on as `start_branch` in its session marker, so a restart notices a session that switched branches.

**Discarding a sprint.** The three outcomes of a sprint are merge, fix on the
sprint branch and run the gate again, or discard. `ccpr decide <id>
discard-sprint` records the decision on the base branch, starts the iteration again, removes the sprint worktree
and keeps `sprint/<n>`; deleting the sprint branch is the human's step. The tracker is not quarantined: the engine
lists the items already `done` there. With the `youtrack` provider they stay
`done` and the human cleans up; with the `files` provider they are committed on the base branch and keep their
state. `abort` of a three-failure decision and `ccpr runs abandon` close the run on the base branch and remove the
sprint worktree; the sprint branch is kept.

Protection in the autopilot: the headless sessions' allow-list contains no
`git push` and only the commands of the build step; `acceptEdits`
limits writes to the project, which contains its worktrees; after each
session the runner checks the checkout and the protected paths.

## Scope

**Shipped**

- Nine recipes (`tutor`, `bugfix`, `change`, `inbox-triage`, `backlog-review`, `knowledge-review`,
  `project-setup`, `release`, `software-project` including the autopilot) plus shared phases such as
  `holistic-review` and `retro`; see the
  [recipe guides](handbook/README.md#recipe-guides).
- `software-project` runs from discovery through QA. It has no release or
  operations phases. The `release` recipe ships one milestone (prepare,
  deploy, mark it released); operations after the release are not built.
- The regulatory-pack mechanism is built (`regulatory:` in the config); the
  package ships the packs `gdpr` and `accessibility`.
- Work-item providers `files` and `youtrack`, both in the package.

**Open outside the rebuild:** more shipped regulatory packs, more recipes. A project can ship its own regulatory packs in `.ccpr-custom/regulatory/` (IC-436) and its own agents in `.ccpr-custom/agents/` (IC-437).

**Non-goal.** ccpr has no server, no database and no user management; state
is files in the project's git repository and, for work items, the tracker.

## Known limits

- **Guard rails, not a sandbox.** The remaining walls stop an over-eager
  agent, not a deliberate one. File protection is a check, not a ban: an
  agent learns at the gate, not at the attempt, that it touched something
  protected ([ADR 0010](adr/0010-wall-check-request.md)).
- **Native Claude Code behaviour.** ccpr relies on features that change:
  hook payloads, permission rules in subagents and headless sessions, the
  hook-timeout behaviour. Critical assumptions are verified live with the
  Claude Code version recorded; open ones are marked "not verified live"
  ([ADR 0005](adr/0005-team-mcp-guards-and-context-hooks.md),
  [ADR 0008](adr/0008-project-knowledge-and-instincts.md)).
- **The bugfix check is guidance.** The warning that a reported bug is
  already part of an open sprint is advice to the orchestrator in the
  `bugfix` recipe. The engine does not enforce it.
- **Start-up context is not measured.** SessionStart lists are capped, but
  nothing measures the total context loaded at the start of a session.
- **Cost is measured after the fact, from local transcripts.** `ccpr runs measure` reports tokens, tool calls
  and time of a closed run from the Claude Code transcripts on one machine; what it leaves out is listed in its
  output and in the [handbook](handbook/commands.md#ccpr-runs-measure).
- **Instinct trailers and squash merges.** No CI check verifies that
  `Instinct:` trailers survive a squash merge
  ([ADR 0008](adr/0008-project-knowledge-and-instincts.md)).

## Risks of the rebuild

- **Second-system effect.** A rebuild invites doing "everything right this
  time". Counter: first only remove, then package mechanically without new
  design; measure before and after (lines of code, tests, suite run time).
  The deliberately new features (`unchanged`, the permission-mode question,
  the `specialize` questions) are reported separately in that measurement.
- **Too much trust.** An agent changes something protected and it shows only
  at the gate. Counter: `unchanged` as a default criterion, deny rules for
  what git cannot see.
- **Tests grow back.** A session repairs red tests of a removed mechanism
  instead of deleting them. Counter: every removed mechanism names the tests
  that go with it.

## Where to read more

- [README](../README.md): pitch, how it works, recipes, getting started, install.
- [Handbook](handbook/README.md): storage, commands, ending a run, one guide
  per recipe.
- [ADR index](adr/README.md): why each part is built the way it is.
