# 0007 Recipe and phase model: a deliberately simple format, fixed order, extension by new names

- Status: Accepted
- Date: 04.10.2026

## Context

A recipe is read by the orchestrator, an LLM, and the engine only
enforces what it can check mechanically. Every construct the recipe
format gains is something the orchestrator has to interpret correctly on
every run, and a recipe that needs conditions, variables or nesting to
express itself is a program written in prose. What must hold reliably
belongs in the deterministic engine, not in recipe text.

Projects still need to adapt ccpr: add their own recipes, share some
across repositories, and handle situations a shipped recipe does not
cover.

## Decision

**Recipes and phases are Markdown with YAML frontmatter, and the format
stays small.**

- A recipe's frontmatter (`src/ccpr/schema/recipe.py`) holds an id,
  version, title and summary, the work-item and milestone policy, an
  ordered `phases` list, an optional `dod` and `based_on`, and an optional
  `requires` list of preconditions `ccpr runs start` checks before it
  starts the run (today only `inbox-empty`), and an optional boolean
  `worktree` (default `false`) that has `ccpr runs start` give the run its
  own git worktree. Each phase entry may override
  the `team`, map `outcomes` to `continue`, `end:<reason>` or
  `handoff:<recipe-id>`, and set `repeat: per-sprint`. There are no
  conditions, no variables and no nesting. The Markdown body is prose for
  the orchestrator.
- A phase is a manifest plus step files (`schema/phase.py`,
  `schema/step.py`). The manifest holds team, ordered `steps` (with
  `parallel` groups; `<phase-id>/<step-id>` reuses a step file of another
  phase), `exit` criteria, `gate_by`, `read_only` and `may_change` (paths
  the phase writes although the gate's default `unchanged` check protects
  them, [ADR 0010](0010-wall-check-request.md)). A step
  file names its agent and carries the prompt template. A step may
  declare `unattended` (only for the orchestrator's own steps, so one
  headless session per unit of work); a recipe cannot.
- Every file is scanned as a whole (body included) before it is parsed:
  control characters (except tab), format, private-use and surrogate
  characters plus U+FFFC are errors (`schema/document.py`,
  `schema/invisible.py`). The case that motivated it: a U+FFFC in front
  of a key silently disabled the field. Unknown frontmatter fields are
  errors too (`schema/loader.py`). `ccpr check` runs these checks, see
  [commands](../handbook/commands.md).

**The order is fixed.** A run goes through the phases of its recipe in
order: no skipping, no jumping back (the transitions in
`src/ccpr/engine/flow.py`; a `repeat: per-sprint` phase repeats by a
human decision, it never goes back). The order is left in only three
ways, each recorded in the run's commit history:

- a start at a later phase boundary with a non-empty reason
  (`engine/runs.py`, `_resolve_start_point`);
- an `end:` or `handoff:` outcome, which closes the run once the phase's
  exit criteria pass (a handoff only recommends a follow-up recipe, it
  does not start it);
- `ccpr runs abandon` followed by a new start.

Abort and a passed definition of done also end a run, see
[ending a run](../handbook/ending-a-run.md). A recurring special case
gets its own recipe instead of a deviation from an existing one. Rework
happens inside the phase at the gate; the third failed gate in a row
opens a decision, see [ADR 0002](0002-work-items-and-conditional-gate-passes.md)
and [ADR 0004](0004-run-state-flow-and-gate-engine.md).

**The judge is not on the team it judges.** A manifest's `gate_by` must not
be a member of the phase's effective team, also after a recipe's team
override (`src/ccpr/schema/phase.py`, `src/ccpr/resolver.py`). A `review` exit
criterion whose `by` agent is in the effective team is an error unless
it sets `fresh: true`, which means an earlier review does not satisfy it
(`resolver.py`, `schema/criteria.py`); see the accepted risks in
[ADR 0004](0004-run-state-flow-and-gate-engine.md). A recipe's `dod` is
the exception: it spans phases, so there is no single team and its
`review` criteria get no such check (`resolver.py`).

**A project extends ccpr only with new names.**

- Recipes, phases and steps go in `.ccpr-local/` or in directories
  listed under `recipe_sources` in `ccpr.config.yml`. A duplicate id is
  an error, never a merge, so a shipped recipe cannot be shadowed
  (`resolver.py`). Load order and agents: [storage](../handbook/storage.md).
  *19.11.2026: superseded in part by [ADR 0014](0014-project-file-layout.md): the project's own recipes and phases are in `.ccpr-custom/` now.*
- An adapted recipe is a renamed copy with `based_on: <recipe-id>@<version>`.
  `ccpr check` warns when the named recipe has a newer version and fails
  when it does not exist (`resolver.py`). Bringing the copy up to date is
  done by hand, by convention.
- The project's config lists the extra recipe directories it uses
  (`recipe_sources`, relative to the project root), so the project, not
  the user's machine, decides what loads. ccpr loads recipes from no
  user-level location.

Recipe walkthroughs: [tutor](../handbook/recipes/tutor.md),
[bugfix](../handbook/recipes/bugfix.md),
[inbox-triage](../handbook/recipes/inbox-triage.md),
[project-setup](../handbook/recipes/project-setup.md),
[software-project](../handbook/recipes/software-project.md).

> **Note 2026-12-03 (IC-436):** the same extension rule (new names only, never a shadow
> or a merge) applies to regulatory packs in `.ccpr-custom/regulatory/`: a project pack
> with a shipped pack's name is an error, see [ADR 0004](0004-run-state-flow-and-gate-engine.md).

> **Note 2026-12-03 (IC-437):** the same rule applies to agents. A project's own agents live in `.ccpr-custom/agents/<name>.md` (same schema as the shipped ones, name equal to the file name, which is kebab-case lowercase). A name that is a shipped agent's, `orchestrator` or a Claude Code built-in is an error, never a shadow. An own agent may be in a phase or recipe team and a step's agent; it may not be a judge (`gate_by`, a `review` criterion's `by`, a pack's judge): judging stays with shipped agents, so a run cannot change its own judge. `permissionMode` and `hooks` in an own agent are refused. The resolver loads only `.ccpr-custom/agents/`; an `agents/` directory inside a `recipe_sources` directory is ignored. Only `ccpr check` and `ccpr init` enforce this: the runtime does not validate an own agent's frontmatter again. Details: [storage](../handbook/storage.md#own-agents).

## Consequences

- A recipe reads top to bottom. Anyone, and the orchestrator, can see
  what a run will do without evaluating anything.
- Logic that must be reliable (the next action, gate counting, the
  judge rule) lives in code and is tested there.
- Cases the format cannot express become a new recipe, which costs a
  file but no engine feature.
- A copy made with `based_on` does not follow later changes to its
  origin; it only warns.

## Alternatives considered

- **Conditional steps and variables in recipes.** Rejected: they make the
  format a language the orchestrator must interpret, and a wrong reading
  is silent. A conditional flow is a separate recipe.
- **Overriding a shipped recipe by its name.** Rejected: the same id
  would mean different things in different projects, and a ccpr update
  could change or void the override unseen. Renamed copies with
  `based_on` keep the origin visible.
- **`extends` (inherit and merge a recipe).** Not built. Copies with
  `based_on` suffice until keeping them current by hand proves too costly.
