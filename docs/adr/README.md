# Architecture decision records

Short records of design decisions: context, decision, consequences,
accepted risks. Numbered, never renumbered.

- [0001](0001-write-protection-layers.md): write protection for engine state (fail-closed harness, state guard, run-file tamper check) and its limits
- [0002](0002-work-items-and-conditional-gate-passes.md): work-item providers, milestones, and gate passes with conditions
- [0003](0003-credentials-outside-the-repository.md): tokens in a user-local file, https-only transport rule
- [0004](0004-run-state-flow-and-gate-engine.md): run file, flow engine, gate engine, inbox
- [0005](0005-team-mcp-guards-and-context-hooks.md): team guard, MCP tool guard, context hooks
