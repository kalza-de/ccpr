"""Claude Code subagent definition schema (`agents/<name>.md` frontmatter).

Field inventory verified against the Claude Code docs:
https://code.claude.com/docs/en/sub-agents.md (frontmatter reference).

Two fields are intentionally narrower than upstream to avoid an open
`dict[str, Any]`:

- `mcpServers` upstream also accepts a mapping of inline per-server
  configs (transport-specific shapes). Only the "list of server names"
  form is modeled; an inline mapping is refused, and a server is defined in
  the project's `.mcp.json` and named here.
- `experimental` upstream is an open options mapping (e.g.
  `cacheTtl: 5m`). Modeled as `dict[str, str]`: free keys, typed values.

`name` must equal the file's stem and `autoCompactWindow` must be at least
`AUTO_COMPACT_WINDOW_MINIMUM`; the generic loader checks types only, so both
checks live in `ccpr.schema.document.load_agent_document`.
"""

from dataclasses import dataclass
from typing import Annotated, Literal

from .jsonschema_annotations import Minimum


# Agent types Claude Code starts on its own (case-sensitive), read from
# https://code.claude.com/docs/en/sub-agents.md; the page does not say the list
# is complete. A project agent with one of these names would override the
# built-in (documented for `Explore`), so `ccpr check` and `ccpr init` refuse it.
CLAUDE_CODE_BUILTIN_AGENTS = frozenset(
    {"Explore", "Plan", "general-purpose", "claude", "statusline-setup", "claude-code-guide", "web-fetch"}
)

# Smallest `autoCompactWindow` Claude Code honours (it ignores a smaller value).
AUTO_COMPACT_WINDOW_MINIMUM = 100000

AutoCompactWindow = Annotated[int, Minimum(AUTO_COMPACT_WINDOW_MINIMUM)]

PermissionMode = Literal["default", "acceptEdits", "auto", "dontAsk", "bypassPermissions", "plan", "manual"]


@dataclass
class HookCommand:
    """One command a hook runs."""

    type: Literal["command"]  # discriminator; currently the only supported hook kind
    command: str  # shell command to run


@dataclass
class HookMatcher:
    """One matcher entry within a hook event's list."""

    hooks: list[HookCommand]  # commands run for this matcher
    matcher: str | None = None  # tool-name pattern; omitted for events with no matcher (e.g. Stop)


@dataclass
class AgentHooks:
    """Hook definitions, keyed by the (fixed) set of documented events."""

    PreToolUse: list[HookMatcher] | None = None  # runs before a tool call
    PostToolUse: list[HookMatcher] | None = None  # runs after a tool call
    Stop: list[HookMatcher] | None = None  # runs when the (sub)agent stops


@dataclass
class Agent:
    """A Claude Code subagent definition's frontmatter."""

    name: str  # must equal the filename stem
    description: str  # when to delegate to this subagent
    tools: str | list[str] | None = None  # comma-separated string or list; inherits all tools if omitted
    disallowedTools: str | list[str] | None = None  # tools to deny; applied before `tools`
    model: str | None = None  # e.g. sonnet/opus/haiku/fable, a full model id, or "inherit"
    permissionMode: PermissionMode | None = None  # permission mode for this subagent's tool calls
    maxTurns: int | None = None  # agentic turn limit before the subagent is marked partial
    skills: list[str] | None = None  # skills to preload for this subagent
    mcpServers: list[str] | None = None  # MCP server names to make available (see module docstring)
    hooks: AgentHooks | None = None  # lifecycle hooks for this subagent
    memory: Literal["user", "project", "local"] | None = None  # persistent cross-session memory scope
    background: bool | None = None  # keep running in the background even when Claude wants foreground
    omitClaudeMd: bool | None = None  # launch without CLAUDE.md files
    effort: Literal["low", "medium", "high", "xhigh", "max"] | None = None  # reasoning effort level
    isolation: Literal["worktree"] | None = None  # run in a temporary git worktree
    color: Literal["red", "blue", "green", "yellow", "purple", "orange", "pink", "cyan"] | None = None  # display color
    initialPrompt: str | None = None  # auto-submitted first turn when run as a main session
    autoCompactWindow: AutoCompactWindow | None = None  # auto-compaction window; an integer of at least 100000
    experimental: dict[str, str] | None = None  # experimental options (see module docstring)
