# 0010 Wall, check, request: the protection model

- Status: Accepted, not yet implemented (target state)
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
  start ([ADR 0005](0005-team-mcp-guards-and-context-hooks.md)).
- **Human-decision prompt** (`human_guard`): judging a `manual` criterion with
  `ccpr gate --judge` raises a permission prompt. This is a hook because it
  must know the criterion's type. The same hook asks for `ccpr decide`,
  `ccpr runs abandon` and `ccpr runs upgrade` when they are called in a form
  the `ask` rules below do not match (see
  [Decide and abandon through a path or an env prefix](#decide-and-abandon-through-a-path-or-an-env-prefix)).
  It reads the Bash line per part of a compound command and recognises the
  basename `ccpr` at command position; it does not follow variables, `eval`
  or `sh -c`.
- Both guards run inside the fail-closed harness of ADR 0001 (every failure
  blocks, including a missing `ccpr` executable,
  [ADR 0009](0009-installation-as-a-python-package.md)).

**Walls (Claude Code built-ins, no code of ccpr's own)**

- The `SendMessage` deny.
- **Human-decision prompt for `decide` and `abandon`**: `ask` rules
  `Bash(ccpr decide:*)` and `Bash(ccpr runs abandon:*)`. Verified live: they
  prompt interactively, also in auto mode, and are a denial in every headless
  mode, `bypassPermissions` included. They only match a call that starts with
  the word `ccpr`; the hook above covers the other spellings.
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
  `git push`, only the commands the build step names), `acceptEdits` with
  `--add-dir` limiting writes to the project and its worktrees.

**Checks**

- The new gate criterion **`unchanged`** (below).
- Read-only phases: the working tree is unchanged (the existing check; it
  becomes the special case of `unchanged` with the whole project as path).
- Schema check of all frontmatter, including invisible characters.
- The run file is schema-valid and equal to `HEAD`.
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
  `ccpr.config.yml`, `.claude/rules/**`.
- **Exceptions are declared by the phase in its manifest (`may_change`).**
  `project-setup` writes the config and the constitution, `retro` writes
  instincts into `.claude/rules/`; such phases name the paths they may change.
  The exception belongs to what the phase does, so recipes that share a phase
  do not repeat it. A human confirmation is also possible.
- **Ignored files** are invisible to git: the settings are covered by the
  deny rule, the agent copies by the session-start comparison
  ([ADR 0009](0009-installation-as-a-python-package.md)).

### Decide and abandon through a path or an env prefix

The `ask` rules match a call only when it starts with the word `ccpr`.
`.ccpr/bin/ccpr decide ...`, an absolute path or `FOO=1 ccpr decide ...` match
neither an `ask` nor an `allow` rule. In default mode that prompts anyway; in
auto mode, the human's normal mode, it probably does not.

Decided 07.10.2026: **the human-decision hook also covers `ccpr decide` and
`ccpr runs abandon` in these forms** (and `runs upgrade`, which it already
asked for), and it raises the permission prompt like for judging; in a mode
that cannot prompt it denies. Any error in the guard blocks (constitution C4);
for C4 an `ask` counts as non-allow: uncertainty falls toward the human, and
in `bypassPermissions` or `dontAsk` it is a denial. The plain `ask` rules stay.

Why a hook, and not accepting the gap: auto mode is the human's normal mode,
and an over-eager agent whose `ccpr decide` was refused will try the path form
next. The human-only decisions are exactly where the wall must hold.

**The burden of proof is inverted (decided 07.10.2026).** A first version
recognised `ccpr` at command position with a small bash scanner. Review showed
that every bash construct the scanner did not model (comments, here-documents,
`$'...'`, `$( )` in double quotes, redirects, wrapper commands) let a quote
state drift or hid the command, and each error fell toward *allow*. Extending
the scanner per construct would grow a bash parser whose errors still fall
that way. So the hook now asks by default:

- **Mention asks.** A Bash line in which the word `ccpr` (also as a path
  basename, also directly followed by shell punctuation) is followed later in
  the text by `decide`, `abandon`, `upgrade` or `--ju...` is a candidate. This
  text-level net is generous on purpose; false positives are accepted.
- **Exemption only when proven.** A candidate does not ask only if the scanner
  proves every mention is either quoted data (`git commit -m "... ccpr decide
  ..."`, `grep 'ccpr decide' f`) or a plain `ccpr` call at command position
  (after env assignments and `time`, `exec`, `command`, `env`, `nohup` and
  control-flow words) that is judged precisely as before: `decide`,
  `runs abandon`, `runs upgrade` ask; `gate --judge` asks for a `manual` or
  unknown criterion only. The scanner models quotes, backslashes and the
  separators `; & | newline ( )` and the backtick. A line with anything else
  has no proof and asks: an unquoted `#`, `<` or `>` (comments, here-documents,
  redirects), `$'`, `$(` or a backtick inside double quotes, an unterminated
  quote, a backslash-escaped quote, a command word that runs text (`sh`,
  `bash`, `eval`, `xargs`, `sudo`, ...), and any unquoted mention that is not
  the command word: `timeout 60 ccpr decide`, `command -p ccpr decide`,
  `echo ccpr decide`, `C=ccpr; $C decide`.

Because the net is textual, these now ask too: `ccpr${IFS}decide`,
`ccpr $'decide'`, `python -m ccpr.cli decide` and calling
`scripts/ccpr/cli.py` directly (the line contains `ccpr` and `decide`).

Accepted residual, what the hook still does not see: a line that does not
contain the word `ccpr` followed by a human-only form, namely variable
indirection that hides either word (`$C decide`, `ccpr $SUB`), `eval "$x"` and
`sh -c` with a string built at run time, text read from a file or a pipe, and
the case-sensitive basename (`CCPR` on a case-insensitive filesystem). This is
a guard rail for an over-eager agent, not a sandbox.

Cost of the rule: a harmless line that merely mentions `ccpr` and a human-only
word and also uses an unmodelled construct (a here-document with such text,
`ccpr gate --judge ... 2>&1`) asks once more than needed.

The live check of the path and env forms with `tools/live-checks/harness.py`
is done during dogfooding (IC-186), because the new hook only runs in a
session after the submodule bump.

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
| Run file differing from `HEAD` stops every command | warning plus gate failure ([ADR 0011](0011-less-engine-machinery.md)) |

## Consequences

- Two guards remain instead of four; the largest hook module disappears with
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
- **A hard stop of the sprint runner leaves its session running.** Verified
  live: only an interrupt (Ctrl+C) ends the session with the runner; after
  `SIGTERM`, `SIGHUP` or `SIGKILL` the headless session finishes on its own,
  without the runner's post-session checks. A follow-up work item addresses
  this.
- **Built-in behaviour must hold.** The statements above were verified with
  Claude Code 2.1.291 on 06.10.2026; they are re-checked when Claude Code
  changes hook or permission behaviour.

## Alternatives considered

- **Keep the state guard and fix its gaps.** Rejected: each fix added text
  matching that can be bypassed again; the fix series showed the treadmill.
- **Claude Code sandboxing for Bash.** Postponed: new prerequisites (on Linux
  bubblewrap and socat) and an open question about worktrees. Reconsidered
  when the runner's allow-list no longer suffices.
