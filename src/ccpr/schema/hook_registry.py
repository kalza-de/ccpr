"""Hook registry schema (`hooks/registry.yml` in the data root, plain YAML, no frontmatter).

Lists the hooks ccpr ships that `ccpr init` registers into a project's
`.claude/settings.json`. Loaded via `ccpr.schema.document.load_yaml_document`, so
unknown fields and type mismatches are reported the same way as every other ccpr
file kind.

Hook JSON shape and event names verified against
https://code.claude.com/docs/en/hooks.md: `matcher` is only meaningful
for `PreToolUse`/`PostToolUse` (a tool-name pattern); other events, including
`SubagentStart`, fire unconditionally here and should omit it.

An entry names its hook (`name`), the `ccpr hook <name>` subcommand the
registered command runs. Which names exist, and whether each is a guard or a
context hook, is the one mapping `ccpr.hooknames.HOOK_KINDS`; `validate()` checks
the name's shape (`SAFE_NAME_PATTERN`, because the name is interpolated into a
shell command by `ccpr.install.settings.hook_command`) and then that it is in
that mapping. A registry naming a hook this ccpr does not have is refused at
load, before any command is built.

The registry must also contain every hook in `ccpr.hooknames.MANDATORY_HOOKS`,
each with that name, event and matcher (`timeout` is not part of the match). An
empty registry, or one without the team guard, is refused at load, so `ccpr init`
and the self-test both reject it.
"""

from dataclasses import dataclass
from typing import Literal

from ccpr.hooknames import (
    DEFAULT_DEADLINE_SECONDS,
    HOOK_KINDS,
    MANDATORY_HOOKS,
    REGISTERED_HOOK_TIMEOUT_SECONDS,
    SAFE_NAME_PATTERN,
)


@dataclass
class HookRegistryEntry:
    """One hook ccpr registers as a Claude Code hook."""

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
    name: str  # the `ccpr hook <name>` subcommand, e.g. "team-guard"
    matcher: str | None = None  # tool-name pattern; only meaningful for PreToolUse/PostToolUse
    timeout: int = REGISTERED_HOOK_TIMEOUT_SECONDS  # seconds

    def validate(self):
        issues = []
        if self.timeout <= DEFAULT_DEADLINE_SECONDS:
            issues.append(
                f"timeout: must be more than the {DEFAULT_DEADLINE_SECONDS}s hook deadline, "
                "so the harness's own deadline fires first"
            )
        if not SAFE_NAME_PATTERN.fullmatch(self.name):
            issues.append(
                "name: must be lower-case words joined by hyphens "
                "(no path separators, quotes, or shell metacharacters)"
            )
        elif self.name not in HOOK_KINDS:
            issues.append(f"name: {self.name!r} is not a hook ccpr has; known hooks: {', '.join(sorted(HOOK_KINDS))}")
        return issues


@dataclass
class HookRegistry:
    """Top-level `hooks/registry.yml` document (in the data root)."""

    hooks: list[HookRegistryEntry]

    def validate(self):
        present = {(h.name, h.event, h.matcher) for h in self.hooks}
        return [
            f"hooks: mandatory hook {name!r} is missing (event {event}, matcher {matcher or 'none'})"
            for name, event, matcher in MANDATORY_HOOKS
            if (name, event, matcher) not in present
        ]
