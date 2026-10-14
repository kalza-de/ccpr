"""Typed access helpers for the Claude Code hook JSON payload.

Field names verified against https://code.claude.com/docs/en/hooks:
`session_id` and `cwd` are common to every event; `tool_name` and `tool_input`
are `PreToolUse` fields; `agent_type` names the agent (a subagent's, or the
`--agent` name of a main session). No accessor reads `agent_id`.

Every accessor raises `TypeError` on a wrong-typed field instead of coercing;
inside `run_guard()` that fails closed. `get_session_id()` is strict (raises if
absent) because guards key their fail-closed logic on identity. The other accessors return `None` when absent;
a guard that needs one can enforce it via `required_fields` on `run_guard()`.

`session_id` is untrusted and ends up in a per-session file path, so
`ccpr.sessionid.sanitize_session_id()` uses an allowlist, which cannot miss a character class
the way a blocklist can.
"""

from ..engine import gitops


def _get_str(payload, field):
    value = payload.get(field)
    if not isinstance(value, str):
        raise TypeError(f"{field}: expected a string, got {type(value).__name__}")
    return value


def _get_optional_str(payload, field):
    value = payload.get(field)
    if value is not None and not isinstance(value, str):
        raise TypeError(f"{field}: expected a string, got {type(value).__name__}")
    return value


def get_session_id(payload):
    """The hook-supplied `session_id`, not sanitized: use
    `sanitize_session_id()` before making it a path component.
    """
    return _get_str(payload, "session_id")


def get_tool_name(payload):
    """The tool name, or `None` for events without one."""
    return _get_optional_str(payload, "tool_name")


def get_tool_input(payload):
    """The tool input object; `{}` if absent."""
    value = payload.get("tool_input")
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise TypeError(f"tool_input: expected an object, got {type(value).__name__}")
    return value


def get_cwd(payload):
    return _get_optional_str(payload, "cwd")


def project_root_from_payload(payload, env):
    """The project's main checkout for a hook call.

    The start directory is `$CLAUDE_PROJECT_DIR` if set and non-empty, else the
    payload's `cwd`; `gitops.project_root()` resolves it through the git common
    dir, so a subdirectory or a linked worktree gives the main checkout.

    Raises `gitops.ProjectRootError` (naming the cause) when neither is given or
    the start directory is not a usable project. The process working directory is
    never a fallback: a hook cannot know it is the project's.
    """
    cwd = get_cwd(payload)
    if not (env or {}).get("CLAUDE_PROJECT_DIR") and not cwd:
        raise gitops.ProjectRootError("no CLAUDE_PROJECT_DIR and no payload cwd to find the project from")
    return gitops.project_root(env=env or {}, cwd=cwd)


def get_agent_type(payload):
    """The agent's name (a subagent's, or the `--agent` name of a main session),
    or `None`. Not a subagent test.
    """
    return _get_optional_str(payload, "agent_type")

