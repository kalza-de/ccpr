# 0005 Team guard, MCP tool guard, and context hooks

- Status: Accepted, partly superseded by [ADR 0010](0010-wall-check-request.md) (implemented)
- Date: 29.09.2026

> **MCP tool guard removed (IC-178).** The sections below that describe the MCP tool guard and the `mcp_tools` phase field record the original decision; that code no longer exists. A leftover `mcp_tools` in a phase or recipe is rejected as removed.
>
> **Partly superseded.** [ADR 0010](0010-wall-check-request.md) removed the MCP tool guard and the state-guard protection of `.claude/settings.json` (replaced by a Claude Code deny rule). The team guard and the context hooks stay; the human-decision prompt is an `ask` rule, not a hook. Hooks run as `ccpr hook <name>` subcommands ([ADR 0009](0009-installation-as-a-python-package.md), implemented).

## Context

Recipes name which subagents work in a phase, and phases may limit
which MCP tools are usable. Prose instructions are not enforcement. The
session also needs to know its run without the user repeating it, but
injecting context must never block a prompt.

## Decision

`ccpr init` registers four hooks (`hooks/registry.yml`): the team guard and three context hooks. Guard
mechanics are in ADR 0001.

**Team guard** (entry point `_team_guard` in `src/ccpr/hooks/entrypoints.py`, logic `src/ccpr/hooks/team.py`).
`PreToolUse` on `Agent`/`Task`. A subagent starts only if it is in the
core pack, the run's effective team, or its judges (the phase's `gate_by`
and review-criterion reviewers; DoD judges once the DoD is due). Core
pack: `project-guide`, `wingman`, and Claude Code's read-only built-ins
`Explore` and `claude-code-guide`. No recipe can list any other built-in
(`general-purpose`, `Plan`, ...): the resolver knows only ccpr's agents and
the project's own agents, so such a listing fails `ccpr check` as an unknown
agent and the guard blocks the launch. A new role comes through an own agent
in `.ccpr-custom/agents/`. No bound run: core pack
only. Any inconsistency (unresolvable recipe, invalid run file, unsafe
session id) fails closed. Agents load from ccpr's own `agents/` and the
project's `.ccpr-custom/agents/`.
`SendMessage` is denied via `.claude/settings.json`, so a subagent cannot
be continued outside this check. *Superseded by [ADR 0010](0010-wall-check-request.md): the state guard that denied a subagent any write to that file is gone; an `Edit(.claude/settings.json)` deny rule protects it now.*

> **Note 2026-12-03 (IC-437):** The sentence that other built-ins "need an explicit recipe listing" was wrong from the start of the resolver check (IC-91): no recipe could list them. The text above now matches the code. The guard still decides by name only, so an own agent in the phase team starts like a shipped one, and one outside the team is blocked. Own agents may be team members and step agents, never judges (see [ADR 0007](0007-recipe-and-phase-model.md)).

> **Note 2026-12-15 (IC-447):** The judges of a phase are the review criteria of its gate as `gate.phase_criteria()` lists them: the manifest's `exit` criteria and the criteria of the `regulatory` packs of `ccpr.config.yml` whose tags match the phase. Before, the guard knew only the manifest's, so the judges of a pack criterion were blocked. A bound run whose config or pack is invalid now blocks every subagent with the cause named; own agents stay forbidden as pack judges (the pack loader refuses them, ADR 0007).

**MCP tool guard** *(superseded: removed, see the note at the top)* (`hooks/mcp_guard.py`, removed since; logic `scripts/ccpr/hooks/mcp.py`, removed since).
`PreToolUse` on `mcp__.*`. A phase manifest's optional `mcp_tools` is a
list of globs over `mcp__<server>__<tool>`, matched case-sensitively; a
recipe phase entry can override it. Undeclared: unrestricted. Declared,
even empty: only matches are allowed (empty denies all MCP). Applies to
main session and subagents alike. No bound run is the one open case,
since there is no phase to restrict by; every other inconsistency fails
closed.

**A block is not routed around.** When a hook, a permission prompt or any
other guard blocks an action, the orchestrator brief tells the orchestrator
not to do it itself as a workaround, but to report the block and ask the
human (`orchestrator/BRIEF.md`). This is a prompt rule; no hook enforces it.

**Context hooks are not guards** (`ccpr hook session-start`, `prompt-status`,
`subagent-start`; logic `src/ccpr/hooks/context.py`, run by
`src/ccpr/hooks/context_harness.py`). They never block. Exit 2 blocks a
`UserPromptSubmit` outright, and on `SessionStart` shows a noisy error,
so any internal failure degrades to one line
`[ccpr] <name> unavailable: <reason>` and exit 0. Output per hook
(plain stdout on exit 0 is added to the model's context but not shown to
the user; `systemMessage` in a JSON object is shown to the user; a live
probe on 26.10.2026 checked both, and that stderr on exit 0 is shown
nowhere):

- `SessionStart` prints exactly one JSON object, in one write:
  `{"hookSpecificOutput": {"hookEventName": "SessionStart",
  "additionalContext": <text>}}`, plus a top-level `systemMessage` only
  when something is wrong that the user must see: the orchestrator brief
  missing, empty or unreadable, at most five failing self-test lines plus
  one line with the number of failed checks and the `ccpr init` hint, and
  the `self-test unavailable: <reason>` line. Other section degrades (inbox,
  config status, open runs, recipes, current run) stay in
  `additionalContext` only. The degrade line and the deadline line use
  the same shape, as both `systemMessage` and `additionalContext`. A
  deadline that fires after the report has started writing writes
  nothing more (the watchdog only exits), so the watchdog never adds a
  second object. The forced exit can still cut the report's own write,
  for example when stdout is a full pipe: stdout is then a truncated JSON
  object. Otherwise it is one complete object or empty.
- `UserPromptSubmit` prints plain text and never a `systemMessage`: the
  event also fires when a background agent's result comes back, so a
  `systemMessage` would repeat. Its degrade line is plain stdout, which
  reaches the model.
- `SubagentStart` needs a JSON envelope for its context, so its degrade
  line goes to stderr and stdout stays valid JSON or empty. Platform
  limit: a `systemMessage` of this event is not shown to the user, and
  the generated hook command discards stderr (`2>/dev/null`), so a
  degraded `SubagentStart` reaches neither the user nor the subagent.

A failure to start `ccpr` at all (exit 127) is a different failure, handled
by the shell fallback of the hook command and not covered here.

- `SessionStart` injects the orchestrator brief
  (`orchestrator/BRIEF.md`), open runs, the bound run, inbox counts, a
  missing-config hint and failing quick self-test checks. It exports
  `CCPR_SESSION_ID` through `$CLAUDE_ENV_FILE`. If a Claude Code version
  gives no such file, the export is skipped and the orchestrator passes
  `--run <id>` explicitly.
- `UserPromptSubmit` injects one line, recomputed from the run file on
  every prompt (never cached, so a phase change or `/compact` shows up
  at once):
  `[ccpr] <recipe> · <phase> iter <n> · next: <action> · team: <agents> + core pack`
  Roughly 110 characters (~28 tokens) and under 150 ms; the session
  brief is ~2.5-3 KB once per session.

- `SubagentStart` gives a new subagent the baseline rules (every subagent, read from the package's data root, so the project cannot weaken them), the project constitution's rules (every subagent, read from `.claude/rules/constitution.md` at run time) and points it at the current step document.
  A live run showed the orchestrator briefing a debugger from habit while
  the step document said the triage note was the only output; every rule
  that only lived in prose wobbled, every hook-enforced one held. Context
  returned from this event
  (`{"hookSpecificOutput": {"hookEventName": "SubagentStart",
  "additionalContext": ...}}`) reaches the subagent before its first
  prompt, so it does not depend on the briefing. The payload's
  `session_id` is the main session's (Claude Code hooks documentation),
  so the run is found through the same session binding as above. The
  text comes from project-controlled recipe files, so the block says so
  ("Project recipe step <step> (<agent>), from <path>:"), all of it is
  sanitised (control, C1, bidi, zero-width and tag characters removed), and
  the instruction is worded as precedence, not command: "Read the step
  document before anything else; its constraints take precedence over the
  orchestrator's briefing where they conflict." Output: run, phase, the
  step's document path relative to the project (never truncated), its
  declared outputs and constraints (at most six each, with a count of what
  was left out). Only steps whose `agent` equals the spawned `agent_type`
  are listed; a helper no step names, or a payload without `agent_type`,
  gets no step pointer. With more than one open run the payload names none
  of them, so no subagent gets a pointer, not even one of the bound run; one
  notice line names the first ten open run ids (then a count of the rest)
  and says the briefing must name the run and its step document. No bound run, closed run or no current step: no
  step pointer, but the baseline rules and the constitution rules still
  come.
  The whole output is held to 9000 characters (Claude Code keeps hook
  output above 10000 out of the model's context): the baseline, the
  findings duty, the step pointer and the notes stay whole, the
  constitution gets the room left, Should rules are cut first and then Must
  rules from the end of file order, and the Must line ends with
  "(K more Must rules, read .claude/rules/constitution.md before you act)". A baseline file that cannot be read or holds no rule, or a failing
  step lookup, is named in the context as `<part> unavailable: <reason>`
  and does not remove the other parts; an unreadable constitution file adds
  nothing, and an unsafe session id only drops the step pointer; a
  failure of the whole hook leaves stdout empty (the failure line goes to
  stderr, since stdout must be valid JSON or empty). Limits: the event cannot block a subagent, and a
  subagent can still ignore the context; it raises the odds, it does not
  enforce. `ccpr next --json` carries the same `documents`/`constraints`,
  and the orchestrator brief asks for the path at the start of every
  briefing as a second layer. Run ids read from the session binding must
  match the recipe-id shape, so a hand-edited binding cannot walk out of
  `.ccpr-state/runs/`.

**Unbound session.** A session is unbound when it has no binding, a
binding to a missing run file, or a binding to a closed run
(`session.bound_open_run()`, one helper for every hook-side reader).
A branch switch, stash or clean hides the run file while the local binding
stays, and the session must not be locked out. Per reader:

- Team guard: core pack only (blocks other agents: "no run is bound").
- MCP guard: unrestricted. There is no phase to restrict by; deliberate. *Superseded: the MCP guard is removed.*
- `gate-manual`: an `ask` rule, so a human always confirms, bound or not.
- Status line and `SessionStart`: shown as unbound; `SubagentStart`: the baseline and constitution rules only, no step pointer.

Only a close in this checkout deletes bindings (every session's binding to
that run); a close elsewhere (a teammate's, then a pull) leaves yours
behind, bound to a run file that is now `status: closed`. A missing run file
keeps the binding, and auto-bind never
overwrites it: run files live in the working tree, so a branch switch can
hide an open run for a while, and rebinding to the one open run of the
other branch would let a later `gate` or `step` advance the wrong run once
the file is back. A binding to a closed run reads as unbound and is replaced
by the next auto-bind (a teammate's close arrives as a closed run file, so
this is the usual case). A run file that exists but is invalid is
not unbound: the team guard fails closed and the CLI shows the error. A run file
that only differs from `HEAD` loads and warns ([ADR 0011](0011-less-engine-machinery.md)).

The CLI and the hooks agree: when there is no binding or it points to a
closed run, and exactly one run is open, the CLI binds the session to it
(`--run` changes no binding; no or unsafe `CCPR_SESSION_ID`: no binding, the
single open run is still selected; several open runs: error). A failing bind
is a warning, not an error. This also happens from read-only commands
(`status`, `next`), which subagents may run. Accepted: it only binds an
unbound or closed-bound session to the single open run the CLI already acts on.

Session ids (checked live with `claude -p`, 03.10.2026): `claude --resume
<id>` and `claude --continue` keep the session id, so a resumed session
keeps its binding. `--fork-session` yields a new id: an unbound session.

Coverage meta-tests: guards need allowed/forbidden/broken-input tests
(`tests/test_hook_guard_coverage.py`); context hooks need
normal/degrades-gracefully tests (`tests/test_hook_context_coverage.py`).

## Consequences

- The team limit holds for main session and subagents without
  relying on agent descriptions. (The MCP limit this record also named is removed.)
- A broken context hook costs a line of noise, never a blocked prompt.

## Accepted risks

- The team guard inherits the limits of the harness in ADR 0001 (layer 1); it judges intent at
  decision time.
- The team guard decides on the requested `tool_input.subagent_type`, not on
  who is calling: it never reads `agent_type` or `agent_id`, so the main
  session and any subagent face the same allowed set, which depends only on
  the session's run and phase. A payload it cannot resolve (no
  `subagent_type` on an `Agent` call, no readable run) is blocked; a `Task`
  call without `subagent_type` passes as not being a subagent launch.
- *Superseded (the MCP guard is removed):* a git operation that hides the bound run file (switch, stash, clean) made
  a phase with `mcp_tools` read as unbound, so MCP was unrestricted until the
  file was back. Acceptable under the over-eager-agent threat model.
- The live behaviours (status line after a phase change, `SessionStart`
  after `/compact`, `CCPR_SESSION_ID` in the environment) need a manual
  check in a real Claude Code session; only the recompute logic is
  covered by an automated test.
