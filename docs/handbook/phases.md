# Phases and recipe authoring

Phases that any recipe can reuse, and what to know when you write your own recipe or phase.

## Shared phases

Phases in `src/ccpr/data/phases/*/manifest.md`, usable by any recipe:

- **`holistic-review`**: reviews everything a phase or iteration changed as
  one range (`iteration_base..HEAD`) with `code-reviewer` on `opus`, writing
  `.ccpr-docs/reviews/<run>-<phase>-<iteration>.md`. The orchestrator writes the
  file, since the reviewer has no `Write`. Its exit criterion is a
  `fresh: true` review, because the phase's only agent cannot be its own
  `gate_by`.
- **`retro`**: the orchestrator reflects on the run's record and on the
  session (above all the human's corrections) and applies 0 to 3 instincts
  without asking per instinct; "nothing learned" is valid.
  - Knowledge an agent needs goes under `## Instincts` in its
    `.claude/agent-memory/<agent>/MEMORY.md`, below the managed stack block.
    Knowledge for the orchestrator goes into `.claude/rules/<topic>.md`.
  - Each instinct is its own commit with an `Instinct:` trailer
    (`Instinct-Revoked:` reverses one).
  - A change to the process under `.ccpr-custom/` is only proposed in the
    report for the human to decide; never a file of the installed package.
  - A lesson that needs a check or a wall instead of prose (see
    [ADR 0010](../adr/0010-wall-check-request.md)) is only proposed in the
    report, with its level.
  - It writes `.ccpr-docs/retros/<run>-<phase>-<iteration>.md`, whose sections are
    the phase's exit check, and shows the human a short list of what was
    written.
  - Used by `bugfix`, `change`, `inbox-triage`, `backlog-review`, `knowledge-review` and `release` and, as the shared step
    `retro/reflect`, by `p4-planning`, `p5-sprint` and `p6-qa`.

## Authoring recipes

`ccpr check [PATH...]` validates recipes, phases, steps, agents and (when
named) `ccpr.config.yml`; see
[`ccpr check`](commands.md#ccpr-check). Notes for recipe
authors:

- A phase's `steps` entry may be written `<phase-id>/<step-id>`, for example
  `holistic-review/review`, to reuse a step file of another phase. Only the
  step file is taken over, not that phase's manifest, so its exit criteria
  stay the referencing phase's business. One level only; the qualified string
  is the step's id inside the referencing phase (`ccpr step done
  holistic-review/review`). A local step `review` and a reused
  `holistic-review/review` are two independent steps.
- A step file's frontmatter `id` must equal its file name without `.md`.
- A step's agent must be `orchestrator` or a member of the phase's
  effective team; `ccpr check` reports the phase, step and agent otherwise.
  A project's own agent (`.ccpr-custom/agents/`) counts as a team member
  and as a step agent, but never as a judge, see
  [Own agents](storage.md#own-agents).
  This is stricter than the run-time team guard, which also admits core
  agents, the `gate_by` agent and the judges of the gate's review criteria
  (a regulatory pack's included).
- A step may declare `unattended: true` (only an `orchestrator` step may;
  recipes cannot): it needs no human while it runs, as one headless session
  per unit of work. Today only `p5-sprint/build` does.
- The `inbox` gate criterion (`- type: inbox`, no other fields) passes when
  no inbox entry is `open` and no finding waits in `incoming/` (not yet
  ingested), and otherwise lists the open entry ids and the number waiting.
  It reads only the inbox, so it needs no work-item provider.
- The `unchanged` gate criterion (`- type: unchanged`, `paths: [...]` as git
  pathspecs relative to the project root) passes when nothing under those
  paths differs from the phase's start (`iteration_base` in the run file; a
  DoD criterion uses `run_base`): modified, deleted and new untracked files
  all count, and a failure names them. Every phase with a non-empty effective
  team gets it implicitly over `.ccpr-custom/`, `ccpr.config.yml` and
  `.claude/rules/constitution.md`; a phase that legitimately writes one of them lists it
  under `may_change:` in its manifest. A `read_only` phase is the same check
  over the whole project. Files ignored by git are invisible to the check, so
  a project that git-ignores e.g. `.ccpr-custom/` gets no protection for it.
- Only `senior-developer`, `debugger`, `devops` and `pentester` carry `Bash`;
  other agents rely on the engine to run checks as `command` criteria.
