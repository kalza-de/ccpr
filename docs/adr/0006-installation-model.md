# 0006 Installation model: ccpr as a project submodule, separated zones, technical-only init

- Status: Superseded by [ADR 0009](0009-installation-as-a-python-package.md) (implemented)
- Date: 04.10.2026

> **Superseded.** [ADR 0009](0009-installation-as-a-python-package.md) replaces the submodule with a Python package installed per machine. The package installation is implemented; this record is history only. Current behaviour is in ADR 0009 and the handbook.

## Context

ccpr is a framework (engine, hooks, recipes, agents) that many projects use,
while everything a project learns with it (rules, agent memory, its own
recipes, run state) belongs to that project. An installation model has to
answer four questions: where the framework lives, how a project pins the
version it was built with, who may change what, and what a setup command
may do on its own.

## Decision

**ccpr lives in the project, as a git submodule at `.ccpr/`.**

- The project root is the parent of a directory named exactly `.ccpr`
  (`detect_project_root()` in `scripts/ccpr/paths.py`, removed since). With any other
  layout the commands that act on a project need `--project <dir>`.
- The version is pinned by the submodule pointer in the project repo. A run
  file also records `ccpr_ref`, the checkout's `HEAD` when the run started;
  how a changed `HEAD` is handled is in
  [ADR 0004](0004-run-state-flow-and-gate-engine.md) ("Version pin and drift"),
  the mechanics in [storage](../handbook/storage.md#how-the-project-points-at-it).
- The entry point is the wrapper `.ccpr/bin/ccpr`. It is not pip-installed:
  it adds its own `scripts/` directory to the import path and starts the CLI.
- There is no `ccpr update`. The human updates the submodule with git and
  commits the pointer, then confirms each open run with `ccpr runs upgrade`
  ([commands](../handbook/commands.md#ccpr-runs-upgrade)). Updating the
  checkout is plain git, so ccpr adds no second way to do it.

> **Note 2026-10-22 (IC-192), see [ADR 0009](0009-installation-as-a-python-package.md), Addendum 14.10.2026:** `runs upgrade` is removed and `ccpr_ref` is replaced by `ccpr_version` (the project's expected version, set only by `ccpr config pin-version`, and the version each run records). Exit `4` is now a version refusal: the installed ccpr is older than the project's `ccpr_version` or than the version the open run recorded, or the run's recipe or phase is gone; a newer installed ccpr only warns. The way out of a missing recipe or phase is `ccpr runs abandon` plus `ccpr runs start --at-phase`.

- ccpr needs git (the version pin and the commit-bound state depend on it).
  Without a repository `init` offers `git init` on a terminal and fails
  otherwise. An empty `.ccpr/` gets `git submodule update --init`.

> **Note 2026-10-31 (IC-195), see [ADR 0009](0009-installation-as-a-python-package.md):** `init` no longer runs `git submodule update` (since IC-193); the package installation replaced the submodule model described here.

**Separated zones.** The checkout is a directory of its own. ccpr writes
into the project only at a few fixed, documented places; the two shared
places, `.claude/agents/` and `.claude/settings.json`, are merged entry by
entry, never replaced:

| Zone | Path | Owner | Versioned |
| --- | --- | --- | --- |
| ccpr checkout | `.ccpr/` | ccpr, read-only in the project | its own repo, pinned by the pointer |
| Project knowledge | `.claude/rules/`, `.claude/agent-memory/` | the project | with the project |
| Project state | `.ccpr-state/` | the engine | with the project |
| Project recipes and phases | `.ccpr-local/` | the project | with the project |

Details, writers and protection per place: [storage](../handbook/storage.md).

*19.11.2026: superseded in part by [ADR 0014](0014-project-file-layout.md): the project's own recipes and phases are in `.ccpr-custom/` now.*

- The checkout stays clean. No agent writes `.ccpr/**`. *Superseded: the state guard that denied it to everyone ([ADR 0001](0001-write-protection-layers.md)) is gone; this is a request now ([ADR 0010](0010-wall-check-request.md)).*
  Because the checkout is never modified inside the project, updating it is
  only a change of the submodule pointer.
- Rules and agent memory (`.claude/`) and run state (`.ccpr-state/`) are
  committed with the project and never go into `.ccpr/`; the engine is the
  only writer of run state.
- ccpr writes nothing into `~/.claude`; `init` writes only inside the
  project. The one deliberate file outside the project is the user-local
  credentials file, because secrets must not be versioned
  ([ADR 0003](0003-credentials-outside-the-repository.md)). Run and sprint
  worktrees lie inside the project, in `.ccpr-worktrees/`
  ([storage](../handbook/storage.md#c-local-only)).

  *04.12.2026 (IC-441): worktrees moved from the sibling directory into `.ccpr-worktrees/` inside the project.*

**Agents are copied, not symlinked.** `init` copies `agents/*.md` into
`.claude/agents/` as plain files, so the copies are pinned to the
checked-out ccpr version and can be verified byte for byte. ccpr never writes
through a symlink there. Mechanics, the managed `.gitignore` block and
conflicts:
[storage](../handbook/storage.md#written-by-ccpr-init-not-committed).

**ccpr sets no permission mode.** `init` merges its hook registrations and its
permission rules into the project's `.claude/settings.json`: the `SendMessage`
deny, `Edit` denies for the run files and the two settings files, `ask` rules
for the four human actions (eight rules, two command prefixes each) and the
allow rule `Bash(ccpr:*)`. It leaves
every other entry as it is (the file is rewritten as indented JSON), and
never sets `permissions.defaultMode`
(`src/ccpr/install/settings.py`). How often Claude Code asks is the
project's or the person's choice in their own Claude settings.

> **Note 2026-11-01 (IC-198), see [ADR 0009](0009-installation-as-a-python-package.md):**
> `init` still sets no permission mode, but "ccpr sets no permission mode" no
> longer holds as a whole. The human-only command `ccpr config permission-mode`
> writes `permissions.defaultMode` on request into the person's
> `.claude/settings.local.json`, never into `settings.json`. The ask rules are
> now one per human action (five), not the eight named above (see ADR 0009).

**`init` is technical only.**

- Idempotent: a second run changes nothing. Safe on every clone and in CI.
- It asks no configuration questions; those belong to the `project-setup`
  recipe ([walkthrough](../handbook/recipes/project-setup.md)). The only
  prompt is the `git init` offer above.
- It commits only the `.ccpr-state` scaffold; the rest is left to the human.
- It ends with a self-test of its own writes, including provider
  reachability when a provider is configured; a failure makes `init` exit
  non-zero. Steps and checks: [`ccpr init`](../handbook/commands.md#ccpr-init).

## Consequences

- Updating ccpr is a normal, reviewable git change in the project.
- A project can be cloned, `ccpr init` run, and work continues with the same
  ccpr version, agents and hooks.
- Agent copies appear in `.claude/agents/` but not in git history; every
  clone must run `init`.
- Project agents in `.claude/agents/` stay untouched but cannot take part in
  recipes (recipes name ccpr's own agents; but see the note of 2026-12-03).
- Users update by hand and must confirm drifted runs one by one.

> **Note 2026-10-22 (IC-192), see [ADR 0009](0009-installation-as-a-python-package.md), Addendum 14.10.2026:** There is no drift to confirm any more and `runs upgrade` is removed; see the note above. A user raises the project's `ccpr_version` with `ccpr config pin-version`.

> **Note 2026-10-23 (IC-193, IC-163):** `init` no longer ignores `.claude/` as a whole. A blanket ignore line (`.claude`, `.claude/`, `/.claude`, `/.claude/`, each also with `/*` or `/**`) in `.gitignore` is replaced by `.claude/settings.local.json`, and the replacement is reported; the agent copies stay ignored one by one in the managed block, so agent memory, rules and `settings.json` can be committed. `init` also writes `.claude/agent-memory/**/MEMORY.md merge=union` to `.gitattributes` (once), because agents append to `MEMORY.md` on parallel branches.

> **Note 2026-12-03 (IC-437):** A project can define its own agents in `.ccpr-custom/agents/<name>.md`. `init` copies them to `.claude/agents/` like the shipped ones: plain files, listed in the managed `.gitignore` block, removed when the source is gone, a conflict when a foreign file has the name. `init` validates them first and refuses an invalid one before it writes anything (`invalid own agent: <file>: <field>: <reason>`). The self-test and the session start report a drifted copy and an invalid source. A hand-made file in `.claude/agents/` stays unusable; it moves to `.ccpr-custom/agents/` (see the [handbook](../handbook/storage.md#own-agents)).

## Alternatives considered

- **Install into `~/.claude`.** Rejected: the version would not be pinned per
  project, and a project would depend on machine-local state.
- **Symlinked agents.** Rejected: copies are pinned to the checked-out
  version and can be verified byte for byte, and ccpr never writes through a
  symlink in `.claude/`.
- **A `ccpr update` command.** Rejected: the update is a git operation on the
  project's own submodule, so ccpr leaves it to the human.
- **ccpr setting a permission mode.** Rejected: the permission mode is not
  ccpr's call. *Superseded 2026-11-01 (IC-198, [ADR 0009](0009-installation-as-a-python-package.md)):
  only on request, only per person and project, through the human-only
  `ccpr config permission-mode`.*
