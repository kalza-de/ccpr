"""The hooks ccpr ships, by name: the one place that says which `ccpr hook <name>`
subcommands exist and whether each is a guard or a context hook.

A guard blocks (exit 2) and fails closed; a context hook never blocks. The hook
registry (`hooks/registry.yml`) refers to hooks by these names, the settings
merge builds its shell command from the kind, and `ccpr hook` dispatches on the
name (`ccpr.hooks.entrypoints`). `MANDATORY_HOOKS` names the entries a registry
must contain (name, event, matcher); the registry schema refuses one without
them. Kept outside `hooks/` so the registry schema can use it.
"""

import re

# Wall-clock budget for one guard or context hook run (`ccpr.hooks.harness`).
# Far below Claude Code's 600 s default, which is fail-open on expiry.
DEFAULT_DEADLINE_SECONDS = 10

# The `timeout` (seconds) `ccpr init` registers for a hook. Above
# DEFAULT_DEADLINE_SECONDS so the harness's own deadline fires first; Claude
# Code's timeout is a distant backstop.
REGISTERED_HOOK_TIMEOUT_SECONDS = 30

HOOK_KINDS = {
    "team-guard": "guard",
    "session-start": "context",
    "prompt-status": "context",
    "subagent-start": "context",
}

# The hooks every registry must register, as (name, event, matcher). A registry
# entry counts only when all three match; `timeout` is not part of it. Checked in
# `HookRegistry.validate()`, so `ccpr init` and the self-test both refuse a registry
# without one. Keep the values equal to `hooks/registry.yml`.
MANDATORY_HOOKS = (
    ("team-guard", "PreToolUse", "Agent|Task"),
    ("session-start", "SessionStart", None),
    ("prompt-status", "UserPromptSubmit", None),
    ("subagent-start", "SubagentStart", None),
)

# Lower-case words joined by hyphens. Always matched with `.fullmatch()`: `$` also
# matches before a trailing "\n". The name is interpolated into a shell command
# (`ccpr.install.settings.hook_command`), so nothing else may pass.
# Keep the `^`/`$` anchors: the settings merge slices them off.
SAFE_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
