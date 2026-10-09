"""Hook registry schema (`hooks/registry.yml` in the data root, plain YAML, no frontmatter).

Lists the guard scripts ccpr ships that `ccpr init` registers into a
project's `.claude/settings.json`. Loaded via
`ccpr.schema.document.load_yaml_document`, so unknown fields and type
mismatches are reported the same way as every other ccpr file kind.

Hook JSON shape and event names verified against
https://code.claude.com/docs/en/hooks.md: `matcher` is only meaningful
for `PreToolUse`/`PostToolUse` (a tool-name pattern); other events, including
`SubagentStart`, fire unconditionally here and should omit it.

`script` is restricted to a plain, flat filename (`SAFE_SCRIPT_PATTERN`)
because it is interpolated into a shell command string
(`ccpr.install.settings.hook_command`) and used to build a path under
`hooks/`. `/`, `..`, quotes and shell metacharacters are rejected at
this schema boundary, so a later, less-trusted registry stays safe.

One literal exception: a script may live directly under `hooks/context/`,
the convention separating never-blocking context hooks
(`ccpr.hooks.context_harness`) from fail-closed guards
(`ccpr.hooks.harness`). Only the exact prefix `context/` is accepted, no
other subdirectory. This also keeps the guard-coverage meta-test
(`tests/hooks/guard_coverage.py`, which globs `hooks/*.py`
non-recursively) scoped to guards. See
docs/adr/0005-team-mcp-guards-and-context-hooks.md.
"""

import re
from dataclasses import dataclass
from typing import Literal

# Always matched with `.fullmatch()`: `$` also matches before a trailing
# "\n", so "guard.py\n" would pass `.match()`. Keep the `^`/`$` anchors:
# `ccpr.install.settings._HOOK_COMMAND_RE` slices them off
# (`SAFE_SCRIPT_PATTERN.pattern[1:-1]`).
SAFE_SCRIPT_PATTERN = re.compile(r"^(?:context/)?[A-Za-z0-9_.-]+\.py$")


@dataclass
class HookRegistryEntry:
    """One guard script ccpr registers as a Claude Code hook."""

    event: Literal[
        "PreToolUse",
        "PostToolUse",
        "UserPromptSubmit",
        "Notification",
        "Stop",
        "SubagentStart",
        "SubagentStop",
        "PreCompact",
        "SessionStart",
        "SessionEnd",
    ]
    script: str  # path relative to `.ccpr/hooks/` in the project, e.g. "some_guard.py"
    matcher: str | None = None  # tool-name pattern; only meaningful for PreToolUse/PostToolUse
    timeout: int = 30  # seconds

    def validate(self):
        issues = []
        if self.timeout <= 0:
            issues.append("timeout: must be a positive number of seconds")
        if not SAFE_SCRIPT_PATTERN.fullmatch(self.script):
            issues.append(
                "script: must be a plain filename ending in .py, relative to hooks/ "
                "(no path separators, quotes, or shell metacharacters), optionally "
                "prefixed with the literal 'context/' for a context hook"
            )
        return issues


@dataclass
class HookRegistry:
    """Top-level `hooks/registry.yml` document (in the data root)."""

    hooks: list[HookRegistryEntry]
