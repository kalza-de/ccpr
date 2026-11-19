# Architecture decision records

Short records of design decisions: context, decision, consequences,
accepted risks. Numbered, never renumbered.

Implemented: 0009 (installation as a package), 0010, 0012, and 0011 except the
provider interface, which is still open. Where a record is implemented, the
records it supersedes are history and mark their superseded parts; where it is
not, they still describe the current code.

- [0001](0001-write-protection-layers.md): write protection for engine state (fail-closed harness, state guard, run-file tamper check) and its limits; superseded by 0010 and 0011; its worktree rule is history, see 0012
- [0002](0002-work-items-and-conditional-gate-passes.md): work-item providers, run-to-item coupling, milestones, and gate passes with conditions; partly superseded by 0011
- [0003](0003-credentials-outside-the-repository.md): tokens in a user-local file, https-only transport rule
- [0004](0004-run-state-flow-and-gate-engine.md): run file, version pin, flow engine, gate engine, inbox; partly superseded by 0009 and 0011
- [0005](0005-team-mcp-guards-and-context-hooks.md): team guard, context hooks (the MCP tool guard is removed); partly superseded by 0010
- [0006](0006-installation-model.md): ccpr as a project submodule, separated zones, technical-only `init`; superseded by 0009
- [0007](0007-recipe-and-phase-model.md): recipe and phase format, fixed order, extension by new names
- [0008](0008-project-knowledge-and-instincts.md): instincts as reviewed commits in native Claude Code locations
- [0009](0009-installation-as-a-python-package.md): ccpr as a Python package installed per machine, project knowledge stays in the project, versions, permission mode
- [0010](0010-wall-check-request.md): the protection model: wall, check, request; one guard left, the `unchanged` gate criterion
- [0011](0011-less-engine-machinery.md): no claiming, unconditional resets, conditional passes only with an existing item, soft run-file trust, provider interface in the core
- [0012](0012-sprint-item-worktrees.md): sprint build: one linked git worktree per item on `item/<id>`, the main checkout stays on the integration branch, merge commits only
- [0013](0013-one-worktree-per-run.md): accepted: every code-building run (recipe field `worktree: true`) and the sprint in its own worktree, landing through a merge commit after `main` is merged in; run state stays on `main`; changes 0012 (IC-204)
- [0014](0014-project-file-layout.md): accepted: `.ccpr-custom/` for the project's recipes and phases, `.ccpr-docs/` (tracked, never ignored) for ccpr's output documents, `.ccpr-state/` for state; no automatic migration, a loud refusal names the `git mv` (IC-228)
