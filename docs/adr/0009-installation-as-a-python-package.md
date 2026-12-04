# 0009 Installation as a Python package

- Status: Accepted, implemented
- Date: 06.10.2026
- Supersedes: [ADR 0006](0006-installation-model.md)

## Context

[ADR 0006](0006-installation-model.md) put ccpr into each project as a git
submodule at `.ccpr/`. In practice that model cost more than it gave:

- Setup is several steps per project and per clone (submodule add or
  `update --init`, then `.ccpr/bin/ccpr init`), and an update is a submodule
  bump plus `init` plus `runs upgrade` for every open run.

> **Note 2026-10-22 (IC-192), see the Addendum 14.10.2026 below:** `runs upgrade` is removed; the version rules are now implemented (`ccpr_version` in `ccpr.config.yml`, set only by `ccpr config pin-version`; each run records `ccpr_version`; older installed than either is refused with exit `4`, newer warns).

- The checkout inside the project needs its own protection: a `.ccpr/**`
  zone in the state guard, `.ccpr` banned as a path word in Bash commands, a
  main session without Grep and Glob. Each of these produced follow-up
  defects (setup steps that the guard then denied, reads that were blocked).
- The project root is derived from a directory named exactly `.ccpr`, so any
  other layout needs `--project`.
- Developing ccpr with ccpr needs a nested copy of itself.

The goals behind 0006 still hold: everything a project learns stays in the
project, ccpr writes nothing into `~/.claude`, and the version a project
expects is recorded.

## Decision

**ccpr is a Python package (Python 3.10 or newer), installed once per
machine.** It is installed as a tool, preferably with `uv`, `pipx` works the
same way:

```sh
# while ccpr is not published: from git, pinned to a tag
uv tool install "git+ssh://git@<git-host>/<org>/ccpr.git@v0.4.0"
# once published
uv tool install ccpr==0.4.0
```

One command, one package. Both work-item providers (`files`, `youtrack`)
ship in it ([ADR 0011](0011-less-engine-machinery.md)). The source of the
package is a user-local matter and never appears in a project file.

- **Version from the git tag only** (`hatch-vcs`); development builds get a
  unique dev version.
- **Runtime data ships as package data** (agents, recipes, phases,
  regulatory packs, orchestrator brief, hook registry), read through
  `importlib.resources`. The JSON Schemas are generated to the repo-root
  `schemas/` by `python -m ccpr.schema --write` and are not package data.
- **Hooks are subcommands** (`ccpr hook <name>`). The `bin/` wrapper and the
  per-hook entry scripts go away.
- **Project root** comes from `CLAUDE_PROJECT_DIR`, `--project` or
  `git rev-parse --show-toplevel`, not from a `.ccpr` directory.

**Global framework, project knowledge.** What is the same for every project
lives in the installed package; what belongs to one project stays versioned
in that project:

| Global (installed package) | In the project (versioned) |
| --- | --- |
| Engine, CLI, hooks | `ccpr.config.yml` (provider, gate commands, companion level, expected ccpr version) |
| Agent definitions (generic roles) | Agent memory `.claude/agent-memory/<agent>/` |
| Recipes, phases, steps | Rules `.claude/rules/` (constitution, instincts) |
| Schemas, regulatory packs, baseline rules | Own recipes `.ccpr-local/` |
| | State `.ccpr-state/` (runs, inbox, work items of the `files` provider) |

*19.11.2026: superseded in part by [ADR 0014](0014-project-file-layout.md): the project's own recipes and phases are in `.ccpr-custom/` now.*

ccpr still writes nothing into `~/.claude`. The only file outside the
project is the user-local credentials file
([ADR 0003](0003-credentials-outside-the-repository.md)). The worktrees of
runs and of the sprint runner lie inside the project, in `.ccpr-worktrees/`.

*04.12.2026 (IC-441): worktrees moved from the sibling directory into `.ccpr-worktrees/` inside the project.*

**Agent definitions are never adapted in a project.** Agent knowledge goes
into agent memory, rules into `.claude/rules/`, processes into
`.ccpr-local/`.
*19.11.2026: superseded in part by [ADR 0014](0014-project-file-layout.md): the project's own recipes and phases are in `.ccpr-custom/` now.*

> **Note 2026-12-03 (IC-437):** "Never adapted" still holds for the shipped agents. A project that needs a role ccpr does not ship defines a new agent of its own in `.ccpr-custom/agents/`; `init` copies it into `.claude/agents/` like a shipped one. It cannot take over a shipped agent's name. See [ADR 0007](0007-recipe-and-phase-model.md).

**`ccpr init` stays technical**: no questions, idempotent, safe on every
clone and in CI. It creates the directories, copies the agents into
`.claude/agents/` (gitignored), merges hook registrations and permission
rules into `.claude/settings.json` without overwriting other entries,
maintains `.gitignore`/`.gitattributes` and ends with a self-test. It
recognises and replaces hook entries of the submodule layout. Configuration
is the job of the `project-setup` recipe. Two changes to today's `init`:

- `init` always overwrites the gitignored agent copies with the installed
  definitions and names each copy that differed, one line per agent, with
  no diff and no prompt. The session start warns when a copy differs from
  the installed definition.
- The permission rules it merges: the `SendMessage` deny, `Edit(...)` deny
  rules for run files and the settings files, `ask` rules for the five human
  actions (`decide`, `runs abandon`, `gate-manual`, `config pin-version`,
  `config permission-mode`; one rule each) and a narrow allow rule for ccpr's own
  commands ([ADR 0010](0010-wall-check-request.md)). This part has landed.

> **Note 2026-10-22 (IC-192), see the Addendum 14.10.2026 below:** `runs upgrade` is removed, so the `ask` rules cover `decide`, `runs abandon`, `gate-manual` and `config pin-version`.

**No Claude Code plugin.** A thin plugin could register agents and hooks
natively, but it would not replace `init`: plugins cannot set permission
rules, and those rules are the core of what `init` writes. A plugin would
add a second install step and a coupling between plugin and package
versions, against the goal of a simpler setup, and its namespaced agent
names would ripple through recipes, the team guard and tests. The problem
it would solve, drifting agent copies, is handled by overwriting them.
Reconsidered only if maintaining `init` turns out to hurt.

**Hooks fail closed even when `ccpr` is missing.** A guard's registered
command carries its own failure message, because a missing executable
cannot report anything:

```json
{ "type": "command", "command": "ccpr hook team-guard || { echo 'ccpr guard failed or ccpr is not on PATH, see the ccpr README' >&2; exit 2; }", "timeout": 30 }
```

Context hooks (status line, session start) are registered without this
suffix, so a failure there never blocks a session. `ccpr` must be on `PATH`
for every way Claude Code is started (terminal, IDE, desktop app); no
absolute path goes into the committed `settings.json`.

**Permission mode.** ccpr never changes the permission mode on its own and
never globally. `init` adds the allow rule for ccpr's own commands, so ccpr
works in the mode the human picked; deny and ask rules keep precedence over
allow. The `project-setup` recipe asks whether to change the mode for this
project (no change by default, accept edits, auto) and, only on request,
writes it into `.claude/settings.local.json` (per person and project,
gitignored) with `ccpr config permission-mode <acceptEdits|auto>`, a separate
command and not a field of `ccpr config write`. It is human-only: an `ask`
rule makes Claude Code prompt on every call, because `Bash(ccpr:*)` is allowed
and `settings.local.json` is not committed, so an agent could otherwise raise
the mode unseen. An existing `permissions.defaultMode` is replaced and the
command names the old value; every other entry stays. Never into `~/.claude`,
never into the committed `settings.json`, since a mode can behave differently
for a colleague.

**Versions.** `ccpr.config.yml` records `ccpr_version`, the version the
project expects; a run file records the version it started with (this
replaces `ccpr_ref`; closed run files that still carry `ccpr_ref` stay
valid). Updates are meant to happen between runs.

- Installed version newer than expected: a warning (status line), work
  continues. A command for an open run is refused only when its recipe or
  current phase no longer exists; the way out is `runs abandon` plus
  `runs start --at-phase`.
- Installed version older than expected: refused, so an older engine never
  writes run files of a newer schema.
- Messages name the expected and the installed version, never a source or
  URL.

**In the ccpr repository itself** the installed, tagged ccpr is the tool and
the working tree is the workpiece. ccpr is never installed in editable mode
there: a guard broken in the working tree would fail closed and block the
very session that should repair it. Tests run against the working tree in a
virtual environment.

> **Note 2026-10-31 (IC-120):** "Never installed in editable mode" means the tool on PATH. The editable install inside the repository's `.venv`, which makes the tests run against the working tree, is intended; `.venv/bin` is never put on PATH for a session. A change reaches sessions through a new tag, a reinstall and `ccpr init` in the project (README "### Update"), because changed agent definitions, hook registrations and permission rules take effect only after `init`.

## Consequences

- One install per machine; every project and clone then only needs
  `ccpr init`.
- Updating is a package update, not a change in each project.
- No `.ccpr/` zone to protect, no `.ccpr` path word to ban, no special
  project-root detection.
- PyYAML becomes a normal dependency instead of a vendored copy.

## Accepted drawbacks

- `ccpr` must be on `PATH`, including for IDE and desktop launches.
- The version applies per machine, not per project. Two projects that need
  different versions need `uvx` or separate tool environments.
- More setup per machine and in CI while the package is not published (git
  access to the repository, a deploy key in CI).
- Agent copies stay in the project (gitignored); every clone needs
  `ccpr init`, and a local edit to a copy is overwritten on the next `init`.

## Alternatives considered

- **Keep the submodule** ([ADR 0006](0006-installation-model.md)). Rejected
  for the costs listed under Context.
- **Install into `~/.claude`.** Still rejected: ccpr does not write there.
- **Editable install as the `ccpr` on PATH in the ccpr repository.**
  Rejected, see above.
- **A separate package per tracker provider.** Rejected for now, see
  [ADR 0011](0011-less-engine-machinery.md).
- **A Claude Code plugin for agents and hooks.** Rejected, see "No Claude
  Code plugin" above.

## Addendum 14.10.2026

- **Project root (deviates from "Project root" under Decision).** The root
  is the main checkout. The start directory is `--project`, else
  `CLAUDE_PROJECT_DIR`, else the working directory (hooks: start directory
  `CLAUDE_PROJECT_DIR`, else the payload's `cwd`); the root is the parent of
  the git common directory as resolved by `gitops.common_dir()` (git's
  `--git-common-dir` output, relative or absolute, resolved in Python; no
  `--path-format=absolute`, so no git 2.31 requirement). Reason:
  `git rev-parse --show-toplevel` returns a linked worktree, and a bare
  `ccpr` inside an item worktree must act on the main checkout. One function
  serves the CLI and the hooks. No git repository, or a common directory
  not named `.git` (the project is itself a submodule or uses a separate git
  directory), is a loud error in the CLI and the team guard (the context
  hooks stay silent). Commands that need the configuration check
  that `ccpr.config.yml` exists at the root; `init`, `config detect` and
  `config write` do not.
- **Hook entries of the submodule layout (replaces "It recognises and
  replaces hook entries of the submodule layout" above).** `init` detects
  them (hook commands that run `python3` on a ccpr hook script,
  `.ccpr/bin/ccpr` permission rules, a `.ccpr` submodule) and aborts before
  writing anything, naming the manual steps. Only the ccpr repository used
  that layout, and it removes the entries by hand when it switches.

  > **Note 2026-11-05 (IC-240):** a `git init` accepted in step 1 is the only possible exception to "before writing anything".
- **Context hooks (replaces "Context hooks … are registered without this
  suffix" above).** Since K3 they carry a non-blocking suffix:
  `ccpr hook <name> 2>/dev/null || { rc=$?; echo "<message>" >&2; exit 1; }`.
  An older ccpr without the `hook` subcommand exits 2 at argument parsing,
  and exit 2 from a `UserPromptSubmit` hook blocks the prompt; the suffix
  turns every non-zero code into 1, a non-blocking error. A failure there
  still never blocks a session.
- **Ask rules (replaces the human actions listed above).** `runs upgrade`
  is removed: with the version rules above nothing requires it, since a
  newer ccpr only warns and a missing recipe or phase is left through
  `runs abandon` plus `runs start --at-phase`. The ask rules currently cover
  three human actions (`decide`, `runs abandon`, `gate-manual`), one rule
  each; K5 (IC-192) may add one for changing `ccpr_version`. The
  `.ccpr/bin/ccpr` prefix was dropped before K3. Since IC-192 and IC-198 the
  ask rules also cover `config pin-version` and `config permission-mode`
  (five rules in all).
- **Autonomous operation (an instance that runs ccpr on its own).** The
  instance owns the ccpr version; operators update `ccpr_version` in the
  project configs when they update the instance.

## Addendum 26.11.2026 (IC-400, IC-402)

- **Minimum Python version (replaces "Python 3.10 or newer" under
  Decision).** The minimum is now Python 3.12. Reason: Python 3.10 has had
  no security updates since October 2026, and 3.12 is supported until about
  October 2028. `uv tool install` fetches a matching interpreter, so
  installing with uv is unaffected; a system Python 3.11 (for example on
  Debian 12) is no longer enough.
- **Install source (replaces the example lines under Decision).** ccpr is
  published from the public GitHub repository and installed from a git tag:
  `uv tool install "git+https://github.com/kalza-de/ccpr@<tag>"`. It is not on
  PyPI; publishing there would be its own decision (IC-402, IC-376).
