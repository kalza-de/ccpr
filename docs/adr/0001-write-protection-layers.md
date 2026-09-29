# 0001 Write protection for engine state: layers and their limits

- Status: Accepted
- Date: 29.09.2026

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

**1. Hook harness fails closed** (`scripts/ccpr/hooks/harness.py`).
A guard is a pure `decide(payload) -> Decision`. `run_guard()` owns
everything untrusted and maps every failure to exit 2: bad or oversized
stdin, an exception (including `SystemExit`/`KeyboardInterrupt`), a
non-`Decision` return value, a missing field, and exceeding its own
wall-clock deadline (a daemon timer, much tighter than Claude Code's
600 s default). Each guard needs a test module covering allowed,
forbidden and broken input; a meta-test fails the suite otherwise.

**2. State guard at the tool-call layer**
(`hooks/state_guard.py`, logic in `scripts/ccpr/hooks/state.py`). A
`PreToolUse` guard on `Write`/`Edit`/`MultiEdit`/`NotebookEdit`/`Bash`
denies writes into protected zones:

- `.ccpr-state/runs/**`: everyone; `.ccpr-state/inbox/**`: only
  creating a new `*.md` in `incoming/`; the rest of `.ccpr-state/**`: denied.
- `.ccpr-local/**`: main session only; `.ccpr/**`: everyone denied.
- `.claude/agent-memory/<name>/**`: a subagent may write only its own
  directory; a read-only agent (no `Write`/`Edit`) only that directory.
- `.git/**`, including the run-hash store below, and the resolved git
  common dir (a linked worktree's common dir lies outside its root).
- `ccpr item add|set` and `ccpr milestone add`: planning agents and the
  main session only.

Paths are resolved (symlinks, `..`, case-folded) before a rule applies;
anything unresolvable is denied.

The `Bash` rule is deliberately coarse: a command that names a protected
fragment (`.ccpr-state`, `run-hashes`, `ccpr/sessions`, `.git/`) is denied,
whatever the command does. The text is case-folded, line continuations
are joined and `\` is read as `/`. `.ccpr/` is not a fragment, because
agents read recipes there (Write/Edit still deny writing it). Subagents
are also denied `.ccpr-local` and another agent's memory directory.
The engine CLI (`.ccpr/bin/ccpr ...`) passes like any command that names
no fragment.

Why coarse: the guard serves a drifting or over-eager agent (a naive
`sed -i`, `echo >`, `cp` onto a protected path), not a deliberately
adversarial one, which a PreToolUse hook cannot stop. Earlier versions
tried to prove commands read-only (an allowlist, redirect handling,
segment splitting); that was a growing pile of parsing whose false
positives and bypasses kept needing new rules, and it still could not
see through `python -c` or variable expansion. A blocklist of write
commands was rejected earlier for missing whole classes (`git apply`,
`git update-index`, `patch`, `rsync`, `curl -o`); a fragment rule does
not depend on the command.

Trade-off: **reading protected state through Bash is denied too**
(`cat .ccpr-state/runs/x.md`). Reads go through the Read/Grep tools or
`ccpr status`; the denial message says so.

**3. Run-file tamper check in the engine**
(`scripts/ccpr/engine/integrity.py`). Every engine write records a hash
of the run file's frontmatter under `<git-common-dir>/ccpr/run-hashes/`.
Every engine read accepts the file only if it matches that hash or the
frontmatter committed at `HEAD`; otherwise `RunTamperedError`. Accepting
the `HEAD` content additionally requires that the last commit touching
the run file has the engine's subject `chore(ccpr): <run id> <event>`,
so a hand edit followed by `git commit -am wip` is refused. A
fast-forward keeps the teammate's engine commit and passes; a merge
commit that resolved a conflict on the run file, a squash merge and a
shallow clone whose boundary commit is not the engine's fail closed.
The Markdown body is not covered. It fails closed and does not try to
tell malice from accident; recovery is a fresh run or re-committing the
boundary.

## Consequences

- A crash, timeout or malformed payload in a guard blocks the action
  instead of allowing it.
- A hand-edited run file is caught on the next engine read even if the
  state guard missed the write that produced it.
- Guards are pattern matchers over tool input; they add guard code that
  must be kept small and tested.

## Accepted risks

Stated plainly, so nobody reads more into these layers than they give:

- **The tamper check is tamper-evidence, not authenticity.** Its hash
  store is unkeyed and writable by any process running as the user, and
  content committed at `HEAD` is accepted. Someone who can write both
  the run file and the store, or commit the edit under an engine-looking
  subject, is not stopped. The subject check catches drift (a hand edit
  committed as `wip`), not forgery.
- **PreToolUse hooks cannot stop a deliberately adversarial agent.**
  A `Bash` command hidden behind `python -c`, command substitution,
  variable expansion (`$IFS`, base64) is not seen. More text patterns
  were rejected as an unwinnable blocklist; the actual boundary is that
  `.ccpr-state/` is git-tracked, so every mutation is a reviewable diff.
- **TOCTOU.** A hook decides before Claude Code performs the write; a
  concurrent actor can swap a symlink or race the "create only" inbox
  check in between. A hook cannot hand over a file descriptor or make
  the write atomic. The tamper check backstops run files, not inbox files.
- The tamper check's `runs.list_open()` and `runs_for_work_item()`
  listings are deliberately unverified; they are display, not trust.
- `MultiEdit` is mapped defensively but is not a live Claude Code tool.
- The coarse `Bash` rule over-blocks: any command that merely names a
  fragment is denied, including harmless ones such as a `.git/` inside
  a remote URL.
