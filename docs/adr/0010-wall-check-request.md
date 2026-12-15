# 0010 Wall, check, request: the protection model

- Status: Accepted, implemented (E8)
- Date: 06.10.2026
- Supersedes: [ADR 0001](0001-write-protection-layers.md); the guard parts
  of [ADR 0005](0005-team-mcp-guards-and-context-hooks.md) (MCP tool guard)

## Context

[ADR 0001](0001-write-protection-layers.md) followed one rule: a prompt is a
request, a hook is a wall, so whatever must hold is enforced by a hook. That
rule is the largest single source of complexity in ccpr. Every wall needed:

- a model of the world (engine state, roles, paths),
- protection against being bypassed (more walls: Bash text rules over paths,
  symlink, case-folding and worktree hardening),
- fail-closed machinery, escape hatches and consistency between them.

The state guard alone grew to roughly 37 KB of rules, much of it regular
expressions over Bash command text. Those rules are bypassable by design
(ADR 0001 lists the residual forms), kept producing fix series and also
blocked harmless reads.

Yet the threat model was always an **over-eager agent, not an attacker**.
Many rules were built against an attacker. And what an agent changes inside
the project lands in git, where it is visible and can be repaired.

## Decision

**Trust the agents, but check before a mistake gets expensive.** Every
protection mechanism is assigned one of three levels:

| Level | When | Means |
| --- | --- | --- |
| **Wall** | A mistake is expensive, irreversible or invisible | A hook or a Claude Code permission rule; blocks at once |
| **Check** | A mistake is visible and repairable | A deterministic check at the gate (usually git since the phase started, schema, run file) |
| **Request** | A mistake is cheap | Prompt, rule, agent text |

Extra rule: **a wall must be cheap.** If a wall needs another wall so it
cannot be bypassed, it is really a check.

Walls remain only where roles are concerned (who works, who decides), not to
protect files.

### What remains

**Walls (hooks)**

- **Team guard**: only the core pack, the phase team and the judges may
  start ([ADR 0005](0005-team-mcp-guards-and-context-hooks.md)). *Note 2026-12-15 (IC-447): the judges include those of a configured regulatory pack's criteria, and an invalid config or pack blocks every subagent of a bound run.*
- The guard runs inside the fail-closed harness of ADR 0001 (every failure
  blocks, including a missing `ccpr` executable,
  [ADR 0009](0009-installation-as-a-python-package.md)).

**Walls (Claude Code built-ins, no code of ccpr's own)**

- The `SendMessage` deny.
- **Human-decision prompt**: `ask` rules for `ccpr decide`, `ccpr runs abandon`,
  `ccpr runs upgrade` and `ccpr gate-manual`, and the same four as
  `.ccpr/bin/ccpr ...` while ccpr is a submodule. Verified live for the plain
  `ccpr decide` and `ccpr runs abandon`: they prompt interactively, also in
  auto mode, and are a denial in every headless mode, `bypassPermissions`
  included.

> **Note 2026-10-22 (IC-192), see [ADR 0009](0009-installation-as-a-python-package.md), Addendum 14.10.2026:** `ccpr runs upgrade` is removed; the `ask` rules now cover `ccpr decide`, `ccpr runs abandon`, `ccpr gate-manual` and `ccpr config pin-version`.

- Deny rules for writes to run files and to the settings files, written as
  `Edit(...)` rules: `Edit(.ccpr-state/runs/**)`,
  `Edit(.claude/settings.json)`, `Edit(.claude/settings.local.json)` (the
  latter is gitignored, so git cannot check it). Verified live: an `Edit`
  rule blocks the Write tool, a Bash redirect into the path and a subagent's
  write, in every mode including `bypassPermissions`; a `Write(...)` rule
  does **not** block the Write tool.
- An allow rule `Bash(ccpr:*)`, so ccpr runs without a prompt in whatever
  mode the human picked. Deny and ask rules win over it; a compound command
  (`ccpr status && …`, `cd sub && ccpr decide …`) is judged per part.
- In the sprint runner: the allow-list of the headless sessions (no
  `git push`, only the commands the build step names), `acceptEdits`
  limiting writes to the project, which contains its worktrees.

  *04.12.2026 (IC-441): worktrees moved from the sibling directory into `.ccpr-worktrees/` inside the project.*

**Checks**

- The new gate criterion **`unchanged`** (below).
- Read-only phases: the working tree is unchanged (the existing check; it
  becomes the special case of `unchanged` with the whole project as path).
- Schema check of all frontmatter, including invisible characters.
- The run file is schema-valid; a difference from `HEAD` is a warning, not a check ([ADR 0011](0011-less-engine-machinery.md)).
- Inbox validation on ingest.
- The sprint runner's check of protected paths before each merge, and `done`
  only with a merge.
- Version mismatch ([ADR 0009](0009-installation-as-a-python-package.md)).

**Requests**

Everything else, for example: engine transitions only by the orchestrator;
no subagent sets an item to `done` or `wont-do`; agent definitions are not
adapted; `sprint run` is not started from inside a session; nothing writes
to `.git/`.

### The `unchanged` criterion

"These paths are unchanged since the phase started." The base is the content
of the working tree when the phase began: a git tree the run file records at
phase entry (`iteration_content_base`; the `run_content_base` taken when the
run started for the definition of done; the read-only baseline for read-only
phases). Content, not a commit, so an edit that was already in the working
tree at entry is not counted as a change of the phase. A run file written
before the content bases existed falls back to the commit it records
(`iteration_base`, `run_base`).

- **Scope:** the difference between that tree and the working tree now,
  including new untracked files under the paths and changes committed since.
- **Default paths** for every phase that has subagents: `.ccpr-local/`,
  `ccpr.config.yml`, `.claude/rules/**`. *Since 25.11.2026 (IC-395) the list
  is `.ccpr-custom/`, `ccpr.config.yml` and `.claude/rules/constitution.md`;
  see the addendum at the end.*
- **Exceptions are declared by the phase in its manifest (`may_change`).**
  `project-setup` writes the config and the constitution, `retro` writes
  instincts into `.claude/rules/`; such phases name the paths they may change.
  The exception belongs to what the phase does, so recipes that share a phase
  do not repeat it. A human confirmation is also possible.
- **Ignored files** are invisible to git: the settings are covered by the
  deny rule, the agent copies by the session-start comparison
  ([ADR 0009](0009-installation-as-a-python-package.md)).

### Human-only actions: ask rules and `gate-manual`

Decided 07.10.2026: the human-only actions rest on the `ask` rules above and
nothing else; there is no hook for them. `decide`, `runs abandon` and
`runs upgrade` each end in a visible engine commit that git can revert, so a
form that slips past a rule is not a finding (constitution C6).

> **Note 2026-10-22 (IC-192), see [ADR 0009](0009-installation-as-a-python-package.md), Addendum 14.10.2026:** `runs upgrade` is removed. `ccpr config pin-version` is the human-only way to change `ccpr_version`, under an `ask` rule plus an `Edit(ccpr.config.yml)` deny rule; a tracked config change shows in git, like the other actions here.

A `manual` criterion is judged with `ccpr gate-manual`, the same command as
`ccpr gate` that also takes `--judge` for `manual` criteria, with the full
verdict set in one call; it stores no verdict beforehand and adds no run
state. `ccpr gate --judge` refuses a `manual` criterion and names
`gate-manual`, so the ask rule on `gate-manual` is the prompt.

Threat model: an over-eager agent, not an attacker; what it changes inside
the project lands in git, where it is visible and repairable.

### What goes away

| Mechanism | Becomes |
| --- | --- |
| State guard as a whole (path zones, Bash text rules over paths, work-item roles by regular expression) | deny rules, `unchanged`, run-file check, requests |
| Symlink, lexical, case-folding and worktree hardening; symlink check of the `.ccpr-state` chain | removed (built against an attacker) |
| MCP tool guard | removed: no shipped recipe or phase declares `mcp_tools` |
| Unattended mode of the hooks (`CCPR_UNATTENDED`) | removed: the runner's allow-list protects headless sessions |
| `.ccpr/**` protection, `.ccpr` banned as a path word, main session without Grep/Glob | removed with the submodule ([ADR 0009](0009-installation-as-a-python-package.md)) |
| Subagents may not run engine transitions or `config write` | request; every transition is a visible engine commit, a config change fails `unchanged` |
| Exit `4` on a version pin mismatch | check ([ADR 0009](0009-installation-as-a-python-package.md)) |
| Run file differing from `HEAD` stops every command | warning only, no gate check ([ADR 0011](0011-less-engine-machinery.md)) |

## Consequences

- One guard remains instead of four; the largest hook module disappears with
  its tests.
- Harmless commands (reads, `grep` over the project) are no longer blocked
  by path words.
- The protection model can be explained in one table.

## Accepted risks

- **An agent learns at the gate, not at the attempt**, that it touched
  something protected. A Bash redirect into a run file is denied by the
  `Edit` rule (verified live); other Bash writers such as `sed -i` were not
  tested and are caught by the next engine check.
- **Guard rails, not a sandbox.** The remaining walls stop an over-eager
  agent, not a deliberate one. File protection is a check, not a ban.
- **A hook timeout fails open.** Verified live: a `PreToolUse` hook that runs
  past its registered `timeout` is killed and the tool call goes through. The
  harness's own deadline, well below the registered timeout, keeps a guard
  inside it once the guard runs; a hang before that (interpreter start-up,
  imports) is not covered.
- **Allow rules need a trusted directory.** Verified live: in a directory
  whose trust dialog was never confirmed, the project's allow rules are
  ignored while its deny rules hold. A fresh clone therefore prompts for
  ccpr's commands until trust is confirmed; the sprint runner passes its
  allow-list as a flag and is not affected.
- **A kill of the sprint runner leaves its session running.** The command
  turns `SIGTERM` and `SIGHUP` into the Ctrl+C cleanup, so those end the
  session with the runner. `SIGKILL` cannot be handled: the session keeps
  running without the runner's post-session checks. The runner therefore
  writes a session marker; the next start refuses while that session lives
  and otherwise re-runs the checks over the commits since it started.
- **Built-in behaviour must hold.** The statements above were verified with
  Claude Code 2.1.291 on 06.10.2026; they are re-checked when Claude Code
  changes hook or permission behaviour.

## Alternatives considered

- **Keep the state guard and fix its gaps.** Rejected: each fix added text
  matching that can be bypassed again; the fix series showed the treadmill.
- **Claude Code sandboxing for Bash.** Postponed: new prerequisites (on Linux
  bubblewrap and socat) and an open question about worktrees. Reconsidered
  when the runner's allow-list no longer suffices.

## Addendum 25.11.2026 (IC-395): one list, protected only what sets the measure

**Principle.** Protected is only what sets the measure of a run (config,
recipes, the constitution, the permissions) or holds engine data. Everything
else an agent changes lands in git, where the diff shows it and git reverts it
(constitution C6). A later exception to the protection is measured against
this.

**One list.** The gate's default `unchanged` criterion protects
`.ccpr-custom/`, `ccpr.config.yml` and `.claude/rules/constitution.md`
(`readonly.DEFAULT_UNCHANGED_PATHS`); the other files under `.claude/rules/`
are no longer part of it. `ccpr runs land` and the sprint runner's check after
each item start from the same list and add the engine state `.ccpr-state/` and
everything under `.claude/` (permissions in `settings.json`, agents, hooks)
except `.claude/rules/**`; the agents' memory stays exempt as before. A run
branch that adds or changes a rule other than the constitution lands, one that
changes the constitution, the settings, an agent, `.ccpr-state/`,
`.ccpr-custom/` or the config is refused.

**Removed filter.** The filter of IC-390, which let the move of
`.ccpr-local/` to `.ccpr-custom/` pass the default `unchanged` criterion, is
gone, with its helpers. From the version with IC-395 on, move that layout only
with no run open: close open runs with the old version before installing; otherwise end them with `ccpr runs abandon` after the move (no minimum version).
The filters of IC-366 (a path another run's passed gate accepted), IC-392
(`ccpr.config.yml` changed only in `ccpr_version`) and `merged_from` (what the
landing merge brings in) stay.

**`may_change`.** The `may_change: .claude/rules/**` of `retro`, `p5-sprint`
and `p6-qa` (and of `inbox-sight` and `p4-planning`) stays. It now only
exempts the constitution, as in practice before; it protects nothing else.
