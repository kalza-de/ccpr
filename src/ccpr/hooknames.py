"""The hooks ccpr ships, by name: the one place that says which `ccpr hook <name>`
subcommands exist and whether each is a guard or a context hook.

A guard blocks (exit 2) and fails closed; a context hook never blocks. The hook
registry (`hooks/registry.yml`) refers to hooks by these names, the settings
merge builds its shell command from the kind, and `ccpr hook` dispatches on the
name (`ccpr.hooks.entrypoints`). Kept outside `hooks/` so the registry schema can
use it.
"""

import re

HOOK_KINDS = {
    "team-guard": "guard",
    "session-start": "context",
    "prompt-status": "context",
    "subagent-start": "context",
}

# Lower-case words joined by hyphens. Always matched with `.fullmatch()`: `$` also
# matches before a trailing "\n". The name is interpolated into a shell command
# (`ccpr.install.settings.hook_command`), so nothing else may pass.
# Keep the `^`/`$` anchors: the settings merge slices them off.
SAFE_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
