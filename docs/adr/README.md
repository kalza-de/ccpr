# Architecture decision records

Short records of design decisions: context, decision, consequences,
accepted risks. Numbered, never renumbered.

Records 0009 to 0011 describe a target state that is being implemented;
until then the records they supersede describe the current code.

- [0001](0001-write-protection-layers.md): write protection for engine state (fail-closed harness, state guard, run-file tamper check) and its limits; superseded by 0010
- [0002](0002-work-items-and-conditional-gate-passes.md): work-item providers, run-to-item coupling, milestones, and gate passes with conditions; partly superseded by 0011
- [0003](0003-credentials-outside-the-repository.md): tokens in a user-local file, https-only transport rule
- [0004](0004-run-state-flow-and-gate-engine.md): run file, version pin, flow engine, gate engine, inbox; partly superseded by 0009 and 0011
- [0005](0005-team-mcp-guards-and-context-hooks.md): team guard, MCP tool guard, context hooks; partly superseded by 0010
- [0006](0006-installation-model.md): ccpr as a project submodule, separated zones, technical-only `init`; superseded by 0009
- [0007](0007-recipe-and-phase-model.md): recipe and phase format, fixed order, extension by new names
- [0008](0008-project-knowledge-and-instincts.md): instincts as reviewed commits in native Claude Code locations
- [0009](0009-installation-as-a-python-package.md): ccpr as a Python package installed per machine, project knowledge stays in the project, versions, permission mode
- [0010](0010-wall-check-request.md): the protection model: wall, check, request; two guards left, the `unchanged` gate criterion
- [0011](0011-less-engine-machinery.md): no claiming, unconditional resets, conditional passes only with an existing item, soft run-file trust, provider interface in the core
