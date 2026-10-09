"""`ccpr init` -- technical, idempotent setup of a project's ccpr install.

Submodules: `gitops` (git repo detection/setup), `layout` (state
directories), `agents` (agent file sync + gitignore), `settings`
(`.claude/settings.json` merge), `self_test` (post-install
verification), `run` (the orchestrator `run_init()` called from
`ccpr.cli`).
"""
