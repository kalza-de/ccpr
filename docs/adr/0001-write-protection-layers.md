# 0001 Write protection for engine state: layers and their limits

- Status: Superseded by [ADR 0010](0010-wall-check-request.md) and [ADR 0011](0011-less-engine-machinery.md) (implemented)
- Date: 29.09.2026

> **Superseded.** [ADR 0010](0010-wall-check-request.md) replaced this protection model and [ADR 0011](0011-less-engine-machinery.md) the run-file trust: the state guard, the path hardening and the unattended mode are gone; the fail-closed harness (layer 1) stays for the remaining guard. This record does not describe the current code; it is kept as history, and the superseded parts below are marked.

## Context

Engine decisions (which agents may start, which phase is current) are
made from files an agent can also reach with ordinary file tools:
`.ccpr-state/runs/<run>.md`, `.ccpr-local/`, the `.ccpr/` submodule and
`.git/`. A hand-edited run file could widen an agent's own team or
advance a phase. Claude Code hooks are the only interception point
ccpr has, and two facts about them shape the design:

- A hook that crashes exits 1, which Claude Code treats as a
  non-blocking error: the action goes through.
- A `command` hook that times out is also non-blocking on
  `PreToolUse`. Only exit code 2 blocks unconditionally.

## Decision

Three layers, each independent of the others.

**1. Hook harness fails closed** (`src/ccpr/hooks/harness.py`).
A guard is a pure `decide(payload) -> Decision`. `run_guard()` owns
everything untrusted and maps every failure to exit 2: bad or oversized
stdin, an exception (including `SystemExit`/`KeyboardInterrupt`), a
non-`Decision` return value, a missing field, and exceeding its own
wall-clock deadline (a daemon timer, much tighter than Claude Code's
600 s default). Each guard needs a test module covering allowed,
forbidden and broken input; a meta-test fails the suite otherwise.
A guard may also return `ask` (exit 0 plus a `permissionDecision: "ask"`
JSON) for actions only a human may take; block stays exit 2 and any error,
including a failed delivery of the ask, still exits 2.
*Superseded: the `ask` outcome is gone from the harness; a guard only allows (exit 0) or blocks (exit 2). Human-only actions rest on Claude Code `ask` rules ([ADR 0010](0010-wall-check-request.md)).*

**2. State guard at the tool-call layer**
(`hooks/state_guard.py`, removed since; logic in `scripts/ccpr/hooks/state.py`, removed since).

> **Superseded by [ADR 0010](0010-wall-check-request.md).** The state guard, its path zones, the Bash text rules, the human-only `ask` hook and the unattended mode (`CCPR_UNATTENDED`) are removed. Their replacements: deny rules for run files and settings files, the `unchanged` gate criterion, `ask` rules for the human-only actions, and requests. The text below is kept as history.

A
`PreToolUse` guard on `Write`/`Edit`/`MultiEdit`/`NotebookEdit`/`Bash`
denies writes into protected zones:

- `.ccpr-state/runs/**`: everyone; `.ccpr-state/inbox/**`: only
  creating a new `*.md` in `incoming/`; the rest of `.ccpr-state/**`: denied.
- `.ccpr-local/**`: main session only; `.ccpr/**`: everyone denied.
- `ccpr.config.yml` in the project root, and anything below a directory of that
  name (the engine reads such a directory as an invalid config; the `.ccpr/` copy is
  covered by `.ccpr/**`): main session only, since it decides which regulatory
  criteria and recipe sources apply.
- `.claude/settings.json` and `.claude/settings.local.json` (exactly these
  two paths): main session only. For Write/Edit the zone is also taken from
  the path as written (symlinks not followed) and the stricter decision wins,
  so a protected path that is a symlink to a file outside the project stays
  protected. They hold the hook registration and the
  `SendMessage` deny, so a subagent that could edit them could switch the
  guards off. `ccpr init` writes settings.json from Python, not through a
  Claude tool, so it is unaffected.
- `.claude/rules/**` (the project constitution): main session only, since
  the human decides what it says and the orchestrator writes only what the
  human confirmed.
- `.claude/agent-memory/<name>/**`: a subagent may write only its own
  directory; a read-only agent (no `Write`/`Edit`) only that directory.
  The content hash behind a phase's `read_only` check excludes this
  directory (like `.ccpr-state/`), so an agent can write its own memory
  during a read-only phase: writes under it are outside the read-only
  check, and the state guard's own-directory rule is the only limit on them.
- The same zones inside a linked git worktree of the project, even one outside
  the project tree (the item worktrees of the sprint build): the guard asks git
  for the worktree root of the target and applies the rules relative to it too.

  > **Note 2026-11-05 (IC-240), see [ADR 0012](0012-sprint-item-worktrees.md):** the sprint-worktree design (one linked worktree per item) is recorded there; this rule is history.
- `.git/**`, including the session bindings under its common dir, and the resolved git
  common dir (a linked worktree's common dir lies outside its root).
- `ccpr item add|set` and `ccpr milestone add`: planning agents and the
  main session only. Matched on the raw command and on its shell-normalised
  form (quotes, backslashes and `${...}` expansions removed), like the
  transitions below. a `--state` other than `open` on them is the main
  session's alone (any spelling argparse accepts), so a planning agent cannot
  walk an item through ready, resolved or done past the narrow commands. The narrow item transitions have their own
  rows: `item resolve` for `senior-developer` and the main session,
  `item accept|reject` for the main session only (it records the
  acceptance verdict), `item ask` open to every role.
- Engine run transitions (`ccpr gate`, `step`, `outcome`, `decide`,
  `runs start|select|bind`, `sprint start`, `inbox ingest|mark-seen|resolve`): the main
  session only. A subagent could otherwise judge its own gate or advance a
  run; the orchestrator is the single caller. Read-only commands (`status`,
  `next`, `roadmap`, `runs`, `inbox`, `check`) stay open to subagents: `ccpr
  inbox` only reads, while `ccpr inbox ingest` writes (it moves files from
  `incoming/` into `entries/` or `rejected/`) and is therefore a transition,
  and work items keep the per-agent rule above (planning is not a run
  transition). The command text is matched both as written and after
  removing backslashes, quotes and `${...}` expansions (`$IFS` read as a
  space, `${x:-word}` as `word`), so shell quoting does not hide a
  command. Residuals, accepted because the guard targets a drifting agent
  and not an adversary: variable indirection (`a=ccpr; $a gate`), `eval`,
  `python -c`, command substitution (`$(...)`, backticks), brace
  expansion, globs, feeding a command through `$(cat f)` or `xargs`,
  nested default expansions (`${x:-${y:-runs}}`), escape sequences inside
  `$'...'` and a renamed copy of the wrapper. The
  match is on text, so merely mentioning an engine command (a commit
  message, a grep pattern) can be denied to a subagent; that fails closed
  by design.
- Human-only actions in the main session return `ask` instead of allow:
  `ccpr decide`, and `ccpr gate --judge` on a `manual` criterion. Claude
  Code then prompts the human (also in auto mode) and shows the reason to
  them, not to the model. The criterion type is read from the bound run's
  due gate without evaluating it; an unbound run, unknown criterion id,
  `--project` or an unreadable command asks too, so doubt falls toward the
  human. Non-manual judgements (e.g. a `review` criterion recorded from a
  reviewer's verdict) are unaffected. The `ask` prompt is the
  human-approval channel today; a frontend or a ticket round trip may
  replace it later. A block from any other rule wins over an ask
  (deny > ask > allow).
- The ask only works where Claude Code can show a prompt. In
  `bypassPermissions` only a hook `deny` is honoured (the call would run
  without a prompt) and in `dontAsk` an ask becomes a denial, so the hook
  reads `permission_mode` from the payload and returns `deny` for those
  two modes, telling the model to have the human switch to a prompting
  mode. A missing or unknown mode keeps the ask (no guessing). Auto mode
  prompts for an ask since Claude Code v2.1.211. Non-interactive
  `claude -p` shows no prompt and is not detectable from the payload, so
  human judgements need an interactive session.

Paths are resolved (symlinks, `..`, case-folded) before a rule applies;
anything unresolvable is denied.

The `Bash` rule is deliberately coarse: a command that names a protected
fragment (`.ccpr-state`, `.ccpr`, `.ccpr/`, `ccpr/sessions`, `.git`)
is denied, whatever the command does. The text is case-folded, line
continuations are joined and `\` is read as `/`. `.git` and `.ccpr` count only as a
whole path word (preceded by start, whitespace, `/`, a quote, `=` or a
shell operator; followed by end, whitespace, `/`, a quote or a shell operator), so
`.gitignore`, `.github/` and `repo.git` URLs pass while `cd .git` and
`echo x > .git` are denied. Subagents are also denied `.ccpr-local` and
`ccpr.config.yml` as a path word (the main session may write both) and `.claude` itself: a subagent's Bash
may not name `.claude` as a path word at all (`rm -rf .claude`,
`git restore .claude`, `find .claude -delete`, `git restore :.claude`, `$HOME/.claude/...` and
`/abs/proj/.claude/x` are all denied (the leading boundary includes `:`
for git pathspecs and `rev:path`); `.claudeignore` and `my.claude`
pass). The hook registration and the `SendMessage` deny live in its
settings files, and every spelling variant of one file (`.claude//x`,
`.claude/./x`, quoted parts) is caught because the directory is, not the
file. A subagent writes its own memory with Write/Edit, whose path rule
is unchanged; reading goes through Read/Grep/Glob. The main session is
unaffected.

The single exemption is invoking the engine wrapper: an occurrence of
`.ccpr/bin/ccpr` followed by whitespace or the end is blanked out before
the `.ccpr` check, because shipped docs call `.ccpr/bin/ccpr` or a bare
`ccpr`. Residual: a write whose target is the wrapper path itself
(`echo x > .ccpr/bin/ccpr `) is not caught by the Bash rule; Write/Edit
still deny `.ccpr/**`. Reads of recipes under `.ccpr/` go through Read.

`.ccpr` is a path word like `.git` (also after `:` or `^`, the git pathspec
and `rev:path` forms; the older `.ccpr/` substring stays beside it, so the rule
is strictly stricter than before; an option-glued `-C.ccpr` without a slash is
a residual, as for `.git`), so `cd .ccpr`, `git -C .ccpr log` and
`ls .ccpr` are denied too; there is no read-only git allowlist. Reading the
ccpr submodule's history is a human action in a terminal; agents read files
under `.ccpr` with Read/Grep.

The second exemption is the setup commit (`phases/setup/commit.md` step 3),
which has to name `.ccpr` to commit the submodule pointer. Committing the
pointer never changes a file inside ccpr. The exemption applies only when the
whole command (case-folded, continuations joined, trimmed) fullmatches
`git add -- <paths>` or `git commit -m "chore: set up ccpr" -- <paths>` (single
or double quotes) with `<paths>` one or more of `SETUP_COMMIT_PATHS` in
`state.py`; any other option, path, glob, operator, redirection or second
command leaves the deny in place. It is main session only and not in an unattended session (`CCPR_UNATTENDED=1`
removes it), it is matched on the command before the wrapper path is blanked,
and it lifts the two `.ccpr` fragments alone: `.ccpr-state`, `.git` and the engine-command rules
still apply.

The `ccpr.config.yml` Bash match is by name only, so for a subagent it also blocks
Bash reads of the file and any `*/ccpr.config.yml` path (for example
`tests/fixtures/ccpr.config.yml`); that over-blocking is deliberate, as with the
other fragments, and Read and Grep still work. Because a name match cannot see
what a command does, a subagent's `ccpr config write` and `ccpr config
propose-mappings` (which writes the config, or calls the tracker with a token) are
denied as commands too; `config show` and `config detect` stay open.

One accepted residual of the config protection: bulk git commands such as `git
checkout .`, `git restore .` or `git stash` can revert an uncommitted config
edit, which falls under the existing reset/clean residual below. Only the
project root's config is ever loaded, so a file under `ccpr_root` has no effect.

**Unattended sessions.** `ccpr sprint run` sets `CCPR_UNATTENDED=1` for the
sessions it starts; the hooks inherit it and nothing a session runs can change it.
Then no human can answer an `ask`, so every human-only action (`decide`,
`runs abandon`, `runs upgrade`, a manual gate judgement) is a plain denial (`sprint run` is denied
in every Claude Code session, ask or not); the
main session may not write `ccpr.config.yml`, `.claude/settings*.json`,
`.claude/rules/**` or `.ccpr-local/**` (nor name them in Bash, like a subagent);
and `item add|set --state` takes only `open` or `in-progress` (`done` comes
from `item accept`, `resolved` from `item resolve`, `ready` is a human's).
Without the variable nothing changes. `close-stories` therefore has to stay an
interactive step: it commits the agents' memory under `.claude/agent-memory/`,
which an unattended session could not name in Bash.

> **Note 2026-10-22 (IC-192), see [ADR 0009](0009-installation-as-a-python-package.md), Addendum 14.10.2026:** `runs upgrade` no longer exists; the human-only actions are `decide`, `runs abandon`, `gate-manual` and `config pin-version`. Unattended mode itself is gone ([ADR 0010](0010-wall-check-request.md)).

Residuals of the work-item rules (`item add|set`, `ask`, `resolve`, `accept|reject`, the
`--state` limit), all because the match is on the command text:

- A tracker MCP server, if the user installs one, lets a subagent change item
  states past these rules: the `ask` rules do not cover it, and ccpr ships
  no tracker MCP server.
- An `item ask` text (or any command) that quotes a guarded command, such as
  `ccpr item accept`, can be denied to a subagent; this fails safe, the agent
  rephrases the question.
- The engine commits item state at once, but `git reset --hard`, `git checkout .`
  and `git stash` can still revert it, like the config edit above (the
  reset/clean residual of the `.claude` rule below).
- A `--state` value given through a variable (`--state "$S"`) is not read.
- The sprint runner trusts an engine commit by its subject prefix (`chore(ccpr):`),
  which a session could forge; the unattended hooks deny the writes themselves.
- From inside an unattended session, `env -u CCPR_UNATTENDED claude -p ...` would
  start a session without the hard mode. It needs Bash permission for `claude`,
  which the runner's allow list does not give.

Residuals of the `.claude` rule, all because the match is on literal
path text: commands that never name it and still damage it, such as
`git clean -fdx` (deletes the usually-gitignored `settings.local.json`),
`git reset --hard`, `git stash -u`, a `cd` first with relative names,
globs such as `.cl*`, and quote or escape splitting inside the name
(`.cl''aude`, `.cl\aude`, `${d}ude`), which is not matched. A drifting agent that names the directory is
stopped; a deliberate one is not.

There is no read-only-agent Bash rule (no shipped agent has Bash without
Write/Edit), so built-in agents with Bash, such as Explore and
claude-code-guide, are bound by the fragments only. A bare
`ccpr/sessions` substring over-blocks on purpose. `.git` protection is not complete: `git
update-ref`, `git config core.hooksPath` and `git -C` without naming
`.git` are out of reach.

Why coarse: the guard serves a drifting or over-eager agent (a naive
`sed -i`, `echo >`, `cp` onto a protected path), not a deliberately
adversarial one, which a PreToolUse hook cannot stop. A fragment rule does
not depend on what the command does, so it needs no parsing and has no
per-command bypass to chase.

Trade-off: **reading protected state through Bash is denied too**
(`cat .ccpr-state/runs/x.md`). Reads go through the Read/Grep tools or
`ccpr status`; the denial message says so.

**3. Run-file tamper check in the engine**
(`src/ccpr/engine/integrity.py`).

> **Superseded by [ADR 0011](0011-less-engine-machinery.md).** A run file that differs from `HEAD` is a warning, not a stop: there is no `RunTamperedError` and no doubt logic. The text below is kept as history.

Every engine write of a run file
commits it at once, so `HEAD` is the only trust anchor: an engine read
accepts the file only if its frontmatter equals the frontmatter at
`HEAD`; otherwise `RunTamperedError`, whose message names the way out
(`git diff -- <file>`, then `git checkout -- <file>` to drop the change
or commit it; a file never committed is removed or committed). Those
commands name `.ccpr-state`, which the Bash rule denies the main session
too, so the human runs them (`! <command>` in Claude Code); the guard is
deliberately not widened. No hash
store is kept. When the file matches `HEAD` and the last commit touching
it does not have the engine's subject `chore(ccpr): <run id> <event>`,
an `UnverifiedRunCommitWarning` is emitted on every read (a hook usually
reads first and its stderr is unseen); the emission never raises, even
under `-W error`. It is a warning, not an error: a human `git commit -am`
can commit an edited run file, and a teammate's fresh clone could not
tell that from a hand edit, so failing would reject legitimate state.
Fast-forwards keep the engine subject and stay silent; a hand-resolved
merge, a squash merge, a shallow clone or a failed `git log` warn. The
Markdown body is not covered: a file with equal frontmatter and a
hand-edited body is accepted and carried into the next engine commit. Every
engine write runs the project's commit hooks (no `--no-verify`). A mismatch fails closed and does not try to
tell malice from accident (a command killed between the write and the
commit looks the same as a hand edit), and the engine never commits a
dirty run file by itself.

The engine's own commits (run start, every update, close) contain the run
file and nothing else. Other state files (work items, sprints, milestones,
inbox entries) are never committed by run writes: each is committed at once by
its own write (the files provider, the inbox), and another run's run file is never touched: it would reach `HEAD`, which
the check accepts, under this run's subject.

## Consequences

> **Partly superseded.** The second point depends on the tamper check of layer 3 and no longer holds; see [ADR 0011](0011-less-engine-machinery.md).

- A crash, timeout or malformed payload in a guard blocks the action
  instead of allowing it.
- A hand-edited run file is caught on the next engine read even if the
  state guard missed the write that produced it.
- Guards are pattern matchers over tool input; they add guard code that
  must be kept small and tested.

## Rejected alternatives

- **Proving a Bash command read-only** (an allowlist, redirect handling,
  segment splitting). It was a growing pile of parsing whose false
  positives and bypasses kept needing new rules, and it still could not
  see through `python -c` or variable expansion. The allowlist also denied
  the Bash of built-in agents outright, by accident rather than by design.
- **A blocklist of write commands.** It misses whole classes (`git apply`,
  `git update-index`, `patch`, `rsync`, `curl -o`); the fragment rule does
  not depend on the command.

## Accepted risks

> **Superseded by [ADR 0010](0010-wall-check-request.md) and [ADR 0011](0011-less-engine-machinery.md).** The risks below belong to the removed state guard and tamper check, including the listings named in the `runs.list_open()` bullet (`runs_for_work_item()` no longer exists). The current risks are in ADR 0010. Kept as history.

Stated plainly, so nobody reads more into these layers than they give:

- **The tamper check is tamper-evidence, not authenticity.** Content
  committed at `HEAD` is accepted. Someone who can commit an edit under
  an engine-looking subject is not stopped. The subject warning surfaces drift (a hand
  edit committed as `wip`); it does not prevent or detect forgery.
- **PreToolUse hooks cannot stop a deliberately adversarial agent.**
  A `Bash` command hidden behind `python -c`, command substitution,
  variable expansion (`$IFS`, base64) is not seen. More text patterns
  were rejected as an unwinnable blocklist; the actual boundary is that
  `.ccpr-state/` is git-tracked, so every mutation is a reviewable diff.
- **Git history the engine reads can be rewritten below it.** Engine git
  calls ignore replace refs (`GIT_NO_REPLACE_OBJECTS`), because
  `git replace` is an ordinary command the `Bash` rule lets through. A
  `.git/info/grafts` or `.git/shallow` file still changes what git
  reports as ancestry, so it can make a stale review look fresh to
  `fresh_head`; git has no switch to ignore them. Writing either needs a
  command that hides `.git` from the `Bash` rule, which is the
  adversarial case above. No check on their presence: a shallow clone is
  normal in CI.
- **TOCTOU.** A hook decides before Claude Code performs the write; a
  concurrent actor can swap a symlink or race the "create only" inbox
  check in between. A hook cannot hand over a file descriptor or make
  the write atomic. The tamper check backstops run files, not inbox files.
- The tamper check's `runs.list_open()` and `runs_for_work_item()`
  listings are deliberately unverified; they are display, not trust.
- `MultiEdit` is mapped defensively but is not a live Claude Code tool.
- The coarse `Bash` rule over-blocks: any command that merely names a
  fragment is denied, including harmless ones such as reading
  `.ccpr-state/` in a file name.
- **Engine-command rules are text matches too.** A quoted mention inside
  another command (`git commit -m "fix ccpr gate output"`) is a known false
  positive: a subagent is denied, the main session asked. Recognised
  invocations are `ccpr`, `.ccpr/bin/ccpr`, `python -m ccpr.cli` and
  `.../src/ccpr/cli.py`, with the subcommand optionally quoted and any
  argparse prefix of `--judge`, `--run` and `--project`. Indirections such as
  `$(which ccpr)`, an alias, or piping through `xargs` are not seen.
- **Main session versus subagent** is decided by the payload's `agent_id`,
  present only inside a subagent. `agent_type` alone (a session started with
  `claude --agent <name>`) is a main session, so that orchestrator keeps the
  transitions and gets the human prompts.

## Note 04.10.2026: reads in the main session

The mentions of Read/Grep/Glob above are the tools a reader may have, not what every session has.
Observation, Claude Code 2.1.294: Grep and Glob are absent at runtime in the main session, in `senior-developer` and in `Explore`
(the call is rejected with "No such tool available"); they are present in `code-reviewer`. The `tools:` line of `senior-developer` lists both.
Where they are absent, a read under `.ccpr` is a Read of a known path (step document paths come from
`ccpr next --json`). The Bash denial on `.ccpr` mentioned here is part of the superseded state guard.
