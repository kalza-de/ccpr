---
id: retro
title: Retro
tags:
  - retro
team: []
inputs: []
outputs:
  - .ccpr-docs/retros/{run}-{phase}-{iteration}.md
may_change:
  - .claude/rules/**
steps:
  - reflect
exit:
  - type: artifact
    path: .ccpr-docs/retros/{run}-{phase}-{iteration}.md
    sections:
      - What happened
      - Went well
      - Went wrong
      - Instincts
      - Proposals
---
# Retro phase

Reusable end-of-run reflection, and the place where a run's instincts reach
the agents and the orchestrator. Automatic: no confirmation per instinct.
"Nothing learned" is a valid, complete result -- this phase never
manufactures an instinct to fill a quota.

## Who does it, and why the orchestrator

The one step, `reflect`, is the orchestrator's. Only the orchestrator sees
the whole session: the corrections and instructions the human gave in the
conversation, and the things an agent got wrong repeatedly. A subagent
sees only what it is handed, cannot talk to the human, and a subagent
writes only its own `.claude/agent-memory/<name>/`, so it could not put an
instinct anywhere but its own memory. The team is therefore
empty.

## Why `may_change` is declared on an empty team

The team is empty, so a standalone `retro` phase has no default `unchanged`
check, and the `may_change` above has nothing to except there. It takes effect
through the phases that reference the step as `retro/reflect` and have a team
of their own: the exception belongs to what the step does, and those phases
inherit it only because they declare the same `may_change`.

## What it reads and what it writes

It reads the run's record (its gate verdicts, decisions, review
reports) and this session. It writes 0-3 instincts, each to exactly
one target:

- knowledge one specific agent needs goes into that agent's
  `.claude/agent-memory/<agent>/MEMORY.md`, under `## Instincts`, below the
  managed stack block of the `specialize` phase. `MEMORY.md` is the one
  file of that directory Claude Code loads for a subagent (its first 200
  lines / 25 KB);
- knowledge for the orchestrator itself goes into
  `.claude/rules/<topic>.md`;
- a change to the process (a local recipe or phase under `.ccpr-custom/`)
  is **not applied**: it changes what the engine enforces, so it is only
  proposed, in the report, for the human to decide. Never ccpr's own
  installed files: they are not project-owned state.

Each instinct has a level, defined in the `reflect` step: request, check or
wall. Only a request instinct is applied; a check or wall instinct is
proposed in the report, with the reason prose is not enough.

Each applied instinct is its own commit with an `Instinct:` trailer. The
report `.ccpr-docs/retros/{run}-{phase}-{iteration}.md` lists them under `## Instincts` and the
proposals under `## Proposals`; `ccpr step done reflect` commits it last.

## Exit

The one exit criterion is the report with its five sections, checked by
the engine. There is no human judge: the human sees the list of what was
written at the end of the step and can revert any instinct commit.

## Where the phase is used

The `bugfix`, `change`, `inbox-triage`, `backlog-review`, `knowledge-review` and `release` recipes end with it. `p4-planning`, `p5-sprint` and `p6-qa`
reference the step as `retro/reflect` and carry the report as an exit
criterion of their own. The report file is per phase and iteration
(`{run}-{phase}-{iteration}`), so an earlier use never satisfies a later
gate. `{phase}` is the phase that carries the exit criterion: `p4-planning`,
`p5-sprint` or `p6-qa` when the step is referenced, `retro` in the
standalone use of `bugfix`. `{iteration}` is the run's current iteration.
