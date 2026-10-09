"""`.claude/settings.json` merge for `ccpr init`.

Hook JSON shape and `permissions.deny` syntax verified against
https://code.claude.com/docs/en/hooks.md and .../permissions.md:

    {"hooks": {"<EventName>": [{"matcher": "<pattern>",
        "hooks": [{"type": "command", "command": "<cmd>", "timeout": <s>}]}]},
     "permissions": {"deny": [...], "ask": [...], "allow": [...]}}

`matcher` only applies to `PreToolUse`/`PostToolUse` and is omitted (not `""`)
for other events. `permissions.defaultMode` is never set or touched: a
project's permission mode is not ccpr's call.

Merge identity: a hook entry is ccpr's own iff its `command` exactly matches
what `hook_command()` generates for a plain script name (`_HOOK_COMMAND_RE`),
not merely contains a substring. Every run strips all such entries, then re-adds
what the current registry describes, so shrinking the registry removes the
entry and a foreign hook (even one mentioning `/.ccpr/hooks/`) is never touched.

`settings.json` is never read or written through a symlink: `merge_settings()`
raises `InvalidSettingsError` first. Reading through a planted symlink and
merging its content into what is written back would be a file-read primitive
(same stance as `ccpr.install.agents`).
"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from ccpr.atomic import write_atomic
from ccpr.schema.hook_registry import SAFE_SCRIPT_PATTERN

DENIED_TOOL = "SendMessage"

# Actions only the human decides, asked as plain rules. The `.ccpr/bin/ccpr`
# forms exist while ccpr lives as a submodule and go once it is installed as a
# package.
_HUMAN_ACTIONS = ("decide", "runs abandon", "runs upgrade", "gate-manual")
_ASK_RULES = tuple(f"Bash({prefix} {action}:*)" for prefix in ("ccpr", ".ccpr/bin/ccpr") for action in _HUMAN_ACTIONS)

# Rules ccpr keeps in `permissions.<list>`. `Edit(...)` rather than `Write(...)`:
# a `Write` rule does not stop the Write tool. Deny and ask win over allow.
PERMISSION_RULES = {
    "deny": (
        DENIED_TOOL,
        "Edit(.ccpr-state/runs/**)",
        "Edit(.claude/settings.json)",
        "Edit(.claude/settings.local.json)",
    ),
    "ask": _ASK_RULES,
    "allow": ("Bash(ccpr:*)",),
}

# The exact shapes `hook_command()` generates, so a foreign command that merely
# contains `/.ccpr/hooks/` is never mistaken for ccpr's own. Reuses
# SAFE_SCRIPT_PATTERN's character class. Always matched with `.fullmatch()`:
# `.match()` would accept a command with an extra trailing newline. Two shapes:
# the fail-closed guard form (the script name appears twice and must agree) and
# the bare form, which context hooks use and older installs used for guards, so
# a re-run still replaces those entries instead of duplicating them.
_SCRIPT_NAME = SAFE_SCRIPT_PATTERN.pattern[1:-1]
_BARE_COMMAND = r'python3 "\$CLAUDE_PROJECT_DIR/\.ccpr/hooks/(?P<bare>' + _SCRIPT_NAME + r')"'
_GUARD_COMMAND = (
    r'python3 "\$CLAUDE_PROJECT_DIR/\.ccpr/hooks/(?P<guard>'
    + _SCRIPT_NAME
    + r')"; rc=\$\?; '
    + r'\[ "\$rc" -eq 0 \] \|\| \[ "\$rc" -eq 2 \] \|\| '
    + r'\{ echo "ccpr guard (?P=guard): exited \$rc -- failed closed" >&2; exit 2; \}; '
    + r'exit "\$rc"'
)
_HOOK_COMMAND_RE = re.compile(f"^(?:{_BARE_COMMAND}|{_GUARD_COMMAND})$")


class InvalidSettingsError(Exception):
    """`.claude/settings.json` exists but is not a valid JSON object. It is
    validated fully before any write and never overwritten in this case.
    """


@dataclass
class SettingsMergeResult:
    """What changed in `.claude/settings.json` on this run."""

    created_file: bool
    changed: bool  # False: the file already had exactly this content and was not written
    hooks_added: list = field(default_factory=list)  # "<event>/<script>"
    hooks_removed: list = field(default_factory=list)
    hooks_unchanged: list = field(default_factory=list)
    rules_added: list = field(default_factory=list)  # "<list>:<rule>"


def hook_command(script):
    """The exact shell command string registered for `script`.

    Re-checks `SAFE_SCRIPT_PATTERN` as defense in depth: `validate()` only runs
    through the loader, and a `HookRegistryEntry` can be constructed directly.
    This is the one place the name is interpolated into a shell command.
    """
    if not SAFE_SCRIPT_PATTERN.fullmatch(script):
        raise ValueError(f"unsafe hook script name: {script!r}")
    # $CLAUDE_PROJECT_DIR is expanded by Claude Code when the hook runs, not
    # by ccpr: this is a literal string.
    bare = f'python3 "$CLAUDE_PROJECT_DIR/.ccpr/hooks/{script}"'
    if script.startswith("context/"):
        # Context hooks fail open by design: a missing interpreter must not
        # stop a session from starting.
        return bare
    # Claude Code blocks only on exit 2. A guard itself only ever exits 0 or 2
    # (`ccpr.hooks.harness.run_guard`), so any other code comes from the
    # launcher (missing or broken python3, a crash, a signal) and would silently
    # turn the guard off: map it to 2. No `exec`, the shell must outlive python3.
    return (
        f"{bare}; rc=$?; "
        '[ "$rc" -eq 0 ] || [ "$rc" -eq 2 ] || '
        f'{{ echo "ccpr guard {script}: exited $rc -- failed closed" >&2; exit 2; }}; '
        'exit "$rc"'
    )


def merge_settings(project_root, registry):
    """Merge `registry`'s hooks and `PERMISSION_RULES` into
    `<project_root>/.claude/settings.json`, creating it if missing. Raises
    `InvalidSettingsError` (writing nothing) if an existing file is not a valid
    JSON object.
    """
    settings_path = Path(project_root) / ".claude" / "settings.json"

    if settings_path.is_symlink():
        # Checked first: `is_file()` below would follow the symlink.
        raise InvalidSettingsError(f"{settings_path}: refusing to read/write through a symlink")

    created_file = not settings_path.is_file()
    raw = None
    if created_file:
        data = {}
    else:
        raw = settings_path.read_text(encoding="utf-8")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise InvalidSettingsError(f"{settings_path}: invalid JSON: {exc}") from exc
        if not isinstance(data, dict):
            raise InvalidSettingsError(f"{settings_path}: expected a JSON object at the top level")

    prior_scripts = _extract_ccpr_scripts(data)

    existing_hooks = data.get("hooks")
    if existing_hooks is not None and not isinstance(existing_hooks, dict):
        raise InvalidSettingsError("hooks: expected a JSON object")

    working_hooks = _strip_ccpr_hooks(existing_hooks or {})
    current_scripts = _add_registry_hooks(working_hooks, registry)

    # One assignment keeps an existing key's position, so an unchanged hook set
    # leaves settings.json byte-identical across re-runs.
    if working_hooks:
        data["hooks"] = working_hooks
    else:
        data.pop("hooks", None)

    rules_added = _merge_permission_rules(data)

    new_text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    changed = new_text != raw
    if changed:
        settings_path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(settings_path, new_text)

    return SettingsMergeResult(
        created_file=created_file,
        changed=changed,
        hooks_added=sorted(current_scripts - prior_scripts),
        hooks_removed=sorted(prior_scripts - current_scripts),
        hooks_unchanged=sorted(prior_scripts & current_scripts),
        rules_added=rules_added,
    )


def _is_ccpr_command(command):
    return isinstance(command, str) and _HOOK_COMMAND_RE.fullmatch(command) is not None


def _ccpr_script_from_command(command):
    """The script name a ccpr-generated `command` was built from, or `None`."""
    if not isinstance(command, str):
        return None
    match = _HOOK_COMMAND_RE.fullmatch(command)
    return (match.group("bare") or match.group("guard")) if match else None


def _extract_ccpr_scripts(data):
    """`{"<event>/<script.py>", ...}` for every ccpr hook currently present."""
    scripts = set()
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        return scripts

    for event, groups in hooks.items():
        if not isinstance(groups, list):
            continue
        for group in groups:
            if not isinstance(group, dict):
                continue
            for hook in group.get("hooks", []) or []:
                if not isinstance(hook, dict):
                    continue
                script = _ccpr_script_from_command(hook.get("command"))
                if script is not None:
                    scripts.add(f"{event}/{script}")
    return scripts


def _strip_ccpr_hooks(hooks):
    """A copy of `hooks` with every ccpr-owned hook removed. A group that held
    only ccpr hooks is dropped, one with foreign hooks keeps those, and an event
    left with no groups is removed. Does not mutate `hooks`.
    """
    result = {}

    for event, groups in hooks.items():
        if not isinstance(groups, list):
            result[event] = groups
            continue

        new_groups = []
        for group in groups:
            if not isinstance(group, dict):
                new_groups.append(group)
                continue
            remaining = [
                hook
                for hook in group.get("hooks", []) or []
                if not (isinstance(hook, dict) and _is_ccpr_command(hook.get("command")))
            ]
            if remaining:
                new_group = dict(group)
                new_group["hooks"] = remaining
                new_groups.append(new_group)
            # else: only ccpr hooks, drop the group.

        if new_groups:
            result[event] = new_groups

    return result


def _add_registry_hooks(hooks, registry):
    """Append one matcher-group per registry entry, in place. Returns the
    resulting `{"<event>/<script>", ...}` set.
    """
    current_scripts = set()

    for entry in registry.hooks:
        group = {}
        if entry.matcher is not None:
            group["matcher"] = entry.matcher
        group["hooks"] = [
            {
                "type": "command",
                "command": hook_command(entry.script),
                "timeout": entry.timeout,
            }
        ]
        hooks.setdefault(entry.event, []).append(group)
        current_scripts.add(f"{entry.event}/{entry.script}")

    return current_scripts


def _merge_permission_rules(data):
    """Append every missing rule of `PERMISSION_RULES`, keeping existing entries.
    Returns the `"<list>:<rule>"` entries added.
    """
    permissions = data.setdefault("permissions", {})
    if not isinstance(permissions, dict):
        raise InvalidSettingsError("permissions: expected a JSON object")

    added = []
    for kind, rules in PERMISSION_RULES.items():
        current = permissions.setdefault(kind, [])
        if not isinstance(current, list):
            raise InvalidSettingsError(f"permissions.{kind}: expected a JSON array")
        for rule in rules:
            if rule not in current:
                current.append(rule)
                added.append(f"{kind}:{rule}")
    return added
