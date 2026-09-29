# 0005 Team guard, MCP tool guard, and context hooks

- Status: Accepted
- Date: 29.09.2026

## Context

Playbooks name which subagents work in a phase, and phases may limit
which MCP tools are usable. Prose instructions are not enforcement. The
session also needs to know its run without the user repeating it, but
injecting context must never block a prompt.

## Decision

`ccpr init` registers five hooks (`hooks/registry.yml`). Guard
mechanics are in ADR 0001.

**Team guard** (`hooks/team_guard.py`, logic `scripts/ccpr/hooks/team.py`).
`PreToolUse` on `Agent`/`Task`. A subagent starts only if it is in the
core pack, the run's effective team, or its judges (the phase's `gate_by`
and review-criterion reviewers; DoD judges once the DoD is due). Core
pack: `project-guide`, `wingman`, and Claude Code's read-only built-ins
`Explore` and `claude-code-guide`. Other built-ins (`general-purpose`,
`Plan`, ...) need an explicit playbook listing. No bound run: core pack
only. Any inconsistency (unresolvable playbook, invalid run file, unsafe
session id) fails closed. Agents load only from ccpr's own `agents/`.
`SendMessage` is denied via `.claude/settings.json`, so a subagent cannot
be continued outside this check.

**MCP tool guard** (`hooks/mcp_guard.py`, logic `scripts/ccpr/hooks/mcp.py`).
`PreToolUse` on `mcp__.*`. A phase manifest's optional `mcp_tools` is a
list of globs over `mcp__<server>__<tool>`, matched case-sensitively; a
playbook phase entry can override it. Undeclared: unrestricted. Declared,
even empty: only matches are allowed (empty denies all MCP). Applies to
main session and subagents alike. No bound run is the one open case,
since there is no phase to restrict by; every other inconsistency fails
closed.

**Context hooks are not guards** (`hooks/context/session_start.py`,
`prompt_status.py`, logic `scripts/ccpr/hooks/context.py`, run by
`context_harness.py`). They never block. Exit 2 blocks a
`UserPromptSubmit` outright, and on `SessionStart` shows a noisy error,
so any internal failure degrades to one line
`[ccpr] <name> unavailable: <reason>`. Plain stdout on exit 0 is added to
context, so no JSON envelope is needed. Behaviour verified against the
Claude Code hooks documentation (24.09.2026).

- `SessionStart` injects the orchestrator brief
  (`orchestrator/BRIEF.md`), open runs, the bound run, inbox counts, a
  missing-config hint and failing quick self-test checks. It exports
  `CCPR_SESSION_ID` through `$CLAUDE_ENV_FILE`. If a Claude Code version
  gives no such file, the export is skipped and the orchestrator passes
  `--run <id>` explicitly.
- `UserPromptSubmit` injects one line, recomputed from the run file on
  every prompt (never cached, so a phase change or `/compact` shows up
  at once):
  `[ccpr] <playbook> · <phase> iter <n> · next: <action> · team: <agents>`
  Roughly 110 characters (~28 tokens) and under 150 ms; the session
  brief is ~2.5-3 KB once per session.

Coverage meta-tests: guards need allowed/forbidden/broken-input tests
(`tests/test_hook_guard_coverage.py`); context hooks need
normal/degrades-gracefully tests (`tests/test_hook_context_coverage.py`).
`hooks/context/` sits one level deeper so the guard scan skips it.

## Consequences

- Team and MCP limits hold for main session and subagents without
  relying on agent descriptions.
- A broken context hook costs a line of noise, never a blocked prompt.

## Accepted risks

- Both guards inherit the limits in ADR 0001; they judge intent at
  decision time.
- The team guard identifies subagents by the payload's `agent_type`; a
  payload it cannot resolve is treated conservatively.
- The live behaviours (status line after a phase change, `SessionStart`
  after `/compact`, `CCPR_SESSION_ID` in the environment) need a manual
  check in a real Claude Code session; only the recompute logic is
  covered by an automated test.
