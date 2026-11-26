# ccpr

ccpr is a process framework for Claude Code. Recipes (a bugfix, a
tutor session, a full software project) define phases, teams of
subagents, exit criteria and a definition of done. A deterministic
engine computes the next step from a per-run state file, and hooks
enforce the rules. It is a Python package, installed once per machine,
and never writes to your Claude Code configuration beyond what `init`
merges (below). You talk to Claude in natural language; a small `ccpr`
CLI exists for setup and as an escape hatch.

**Full documentation: the [handbook](docs/handbook/README.md)** (storage,
command reference, ending a run, one guide per recipe). Vision, principles
and terms: [concept](docs/concept.md). Design decisions:
[docs/adr](docs/adr/README.md).

## Install

One install per machine, from a git tag while ccpr is not published
(`pipx install` works the same way):

```sh
uv tool install "git+ssh://git@<git-host>/<org>/ccpr.git@<tag>"
ccpr --version
```

Then, in each project and in each clone of it:

```sh
ccpr init
```

The installed `ccpr` must be on the `PATH` of every Claude Code launch:
the hooks that `init` registers call `ccpr hook <name>`. If `uv` put it
somewhere your launcher does not see, run `uv tool update-shell` and
start a new shell. Where the package comes from is a user-local matter and
never appears in a project file.

`init` is technical setup only, safe to run on every clone and in CI:

- copies `agents/*.md` into `.claude/agents/` (plain files, never
  symlinks, each listed in a managed `.gitignore` block so they are not
  committed and every clone re-creates them with `init`; a file that
  isn't a previous `init` copy is reported as a conflict, not
  overwritten),
- creates `.ccpr-custom/recipes/` and `.ccpr-state/{runs,inbox/incoming}/`,
- merges its hook registrations plus the deny, ask and allow rules of
  `PERMISSION_RULES` into `.claude/settings.json`, appending only what is
  missing and keeping every existing entry; it never touches a project's
  own hooks (a hook counts as ccpr's only if its command exactly matches
  the generated form) or any other existing entry, and never sets
  `permissions.defaultMode` (only `ccpr config permission-mode`, run by the
  human on request, sets it, and only in `.claude/settings.local.json`),
- ends with a self-test of its own writes and exits non-zero if
  anything looks off.

A second run is idempotent. A project's own agents in `.claude/agents/` stay
untouched, but ccpr cannot use them: recipes can only name ccpr's own
agents, and the team guard blocks any other subagent. Flags, exit codes and
every check: [`ccpr init`](docs/handbook/commands.md#ccpr-init).

Interactive configuration is a separate recipe (`project-setup`), not part
of `init`.

### Update

Install the new tag with the same `uv tool install` command, then run
`ccpr init` and, as a human, `ccpr config pin-version`. What happens to open
runs: [Updating ccpr](docs/handbook/commands.md#updating-ccpr).

### Migrating from the submodule installation

For a project that has ccpr as a `.ccpr` submodule. Do it in a terminal,
with no Claude session running in the project, and in this order:

1. Close or abandon every open run.
2. Install the package (above) and check `ccpr --version`.
3. Remove the old hook entries (commands that point into `.ccpr/hooks/`) and
   the `Bash(.ccpr/bin/ccpr ...)` permission rules from
   `.claude/settings.json`. Commit.
4. Only then remove the submodule, and commit:

   ```sh
   git submodule deinit -f .ccpr
   git rm -f .ccpr
   rm -rf .git/modules/.ccpr
   ```

5. `ccpr init`, review `git diff .claude/settings.json`, then
   `ccpr config pin-version` (human), and commit.

Never the other way round: with the submodule gone and the old hook entries
still in place, every hook command fails and blocks each prompt. `ccpr init`
also stops while any of these entries is left
([`ccpr init`](docs/handbook/commands.md#ccpr-init), step 2).

If a session is already locked up that way, start it once with
`claude --settings '{"disableAllHooks": true}'` and repair the settings
file. This switches off the team guard too: use it only to repair. Without
a session, edit `.claude/settings.json` in a terminal.

## Starting a session

Plain `claude` works as before. `ccpr start [claude-args...]`
is the optional way to have the orchestrator greet first: it replaces
itself with an interactive `claude` in the project root, whose first
message asks for the project state. It needs a terminal.

## How it works

- **Run.** One pass through a recipe. Its whole state is one file under
  `.ccpr-state/runs/`, written only by the engine and committed with the
  project, so git history is the audit trail.
- **Recipe.** An ordered list of phases for one kind of job. The
  orchestrator (the main Claude session) works through it; the engine tells
  it the next action.
- **Phase.** A unit of work with its own team of subagents, steps, expected
  documents and an exit gate. A phase can repeat, for example once per
  sprint.
- **Gate.** The check at the end of a phase, and the definition of done at
  the end of a run. A gate lists criteria (a command that must pass, a file
  that must exist, a review by another agent, a confirmation by the human)
  and passes only when all hold. After three failures the human decides:
  retry, pass with conditions, or abort.
- **Guards.** One hook blocks what a recipe does not allow: a subagent
  outside the phase's team. A decision only the human may take (a gate
  decision, abandoning a run, confirming a manual criterion) raises a
  permission prompt through an `ask` rule. Permission rules deny writes to
  the run files and the settings; the gate checks that rules, config and
  local recipes stay unchanged. They are guard rails against mistakes, not a sandbox against a
  hostile agent. See [protection](docs/handbook/storage.md#protection).

You rarely type `ccpr` commands yourself: the orchestrator drives the
engine. The terminal is for when a run is stuck, for debugging and for
headless use. Reference: [commands](docs/handbook/commands.md).

## Shipped recipes

Each links to its guide, which walks through the flow and what you decide
when.

- **`tutor`**: explain code or concepts, read-only.
  [Guide](docs/handbook/recipes/tutor.md).
- **`backlog-review`**: check every open work item against the code, close
  the clear ones and go through the rest with you; starts only with an empty
  inbox. [Guide](docs/handbook/recipes/backlog-review.md).
- **`bugfix`**: fix one known bug test-first: triage, fix, review, retro.
  [Guide](docs/handbook/recipes/bugfix.md).
- **`change`**: build one planned story or task test-first: plan, build,
  review, retro. [Guide](docs/handbook/recipes/change.md).
- **`inbox-triage`**: work off the findings agents filed in the inbox.
  [Guide](docs/handbook/recipes/inbox-triage.md).
- **`project-setup`**: configure `ccpr.config.yml`, the stack notes and the
  project constitution with you.
  [Guide](docs/handbook/recipes/project-setup.md).
- **`release`**: ship one milestone: prepare, deploy, mark it released.
  [Guide](docs/handbook/recipes/release.md).
- **`software-project`**: from discovery to a finished epic; P0 to P6 exist
  so far (discovery, concept, validation, architecture, planning, sprints,
  QA). [Guide](docs/handbook/recipes/software-project.md).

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
  - It writes `.ccpr-docs/retros/<run>-<phase>-<iteration>.md`, whose sections are
    the phase's exit check, and shows the human a short list of what was
    written.
  - Used by `bugfix`, `change`, `inbox-triage`, `backlog-review` and `release` and, as the shared step
    `retro/reflect`, by `p4-planning`, `p5-sprint` and `p6-qa`.

## Project constitution

The rules a project decides on top of the law live in
`.claude/rules/constitution.md`, in the project: a `## Must` section (never
broken) and a `## Should` section (advice), one rule per bullet with a stable
id such as `C1`. The orchestrator and every subagent read it; review criteria
check that no Must rule is broken. The human decides, the orchestrator
writes, in the `constitution` step of `project-setup`
([details](docs/handbook/recipes/project-setup.md#the-constitution-step)).
A legal regime such as GDPR is not a rule; it goes to `regulatory:` in
`ccpr.config.yml`.

## Configuration

`ccpr.config.yml` holds the project's settings: work-item provider,
commands the gates run, recipe sources, regulatory packs. Do not write it by
hand: run the `project-setup` recipe, which drives `ccpr config`
([reference](docs/handbook/commands.md#configuration-ccpr-config)). The
file is versioned and reviewed like code and never holds a secret; tokens
live in a user-local credentials file, see
[credentials and security](docs/handbook/storage.md#credentials-and-security).
The editor schemas in `schemas/*.schema.json` cover it; editors apply them to
plain YAML such as this file, not to frontmatter inside Markdown, which
`ccpr check` validates.

## Authoring recipes

`ccpr check [PATH...]` validates recipes, phases, steps, agents and (when
named) `ccpr.config.yml`; see
[`ccpr check`](docs/handbook/commands.md#ccpr-check). Notes for recipe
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
  This is stricter than the run-time team guard, which also admits core
  agents, the `gate_by` agent and review judges.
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

## Requirements

- Linux or macOS (Windows is not supported)
- Python >= 3.12
- PyYAML and packaging (declared in `pyproject.toml`, installed with the package)
- git

Set `CCPR_DEBUG=1` to print a full traceback when a command hits an unexpected (non-engine) error; the one-line message and exit code `1` stay the same.

## Tests

In this repository the `ccpr` on PATH is always the installed, tagged package, never an editable install of the working tree. The editable install in `.venv` below is for the tests only; see [CONTRIBUTING.md](CONTRIBUTING.md#running-tests).

Dev dependencies: `pytest` (test runner), `pytest-xdist` (runs the suite in parallel by default) and `ruff` (lint check, run as part of the suite; pinned to the version in `CONTRIBUTING.md`).

```sh
python3 -m venv .venv && .venv/bin/pip install -e . pytest pytest-xdist ruff==0.17.5
.venv/bin/python -m pytest
```

Running the suite from the `v0.4.0` tree in a checkout that has the tag `v0.4.0` fails three `build` tests: the fix that clones with `--no-tags` (`tests/_uv_isolation.py`) came after that tag. Later tags are not affected.

The JSON Schemas under `schemas/` are generated from the dataclasses in
`src/ccpr/schema/`. After changing one, regenerate them (development
only); `test_schema_drift.py` fails if the committed files drift:

```sh
PYTHONPATH=src .venv/bin/python -m ccpr.schema --write
```

Every hook guard needs a test module under `tests/hooks/`
(`tests/test_hook_guard_coverage.py` enforces it).

Contribution rules (TDD, commits, docstring conventions): see [CONTRIBUTING.md](CONTRIBUTING.md).
