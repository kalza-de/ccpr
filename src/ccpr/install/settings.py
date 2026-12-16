"""`.claude/settings.json` merge for `ccpr init`.

Hook JSON shape and `permissions.deny` syntax verified against
https://code.claude.com/docs/en/hooks.md and .../permissions.md:

    {"hooks": {"<EventName>": [{"matcher": "<pattern>",
        "hooks": [{"type": "command", "command": "<cmd>", "timeout": <s>}]}]},
     "permissions": {"deny": [...], "ask": [...], "allow": [...]}}

`matcher` only applies to `PreToolUse`/`PostToolUse` and is omitted (not `""`)
for other events. `merge_settings()` never sets or touches
`permissions.defaultMode`; `set_default_mode()` sets it only in the user-local
`settings.local.json`, on the human's request (`ccpr config permission-mode`).

Merge identity: a hook entry is ccpr's own iff its `command` exactly matches
what `hook_command()` generates for a hook name (`_HOOK_COMMAND_RE`), not merely
contains a substring. Every run strips all such entries, then re-adds what the
current registry describes, so shrinking the registry removes the entry and a
foreign hook (even one that runs `ccpr hook`) is never touched.

The command is POSIX shell (no `bash`-only syntax: Claude Code may run it under
`sh`) and calls `ccpr` from `PATH`. What the shell does with the exit code:

- A guard blocks only on exit 2, so every other code (127 when `ccpr` is not on
  `PATH`, a crash, a signal) is mapped to 2 with a message. A real block (2)
  passes through with the guard's own reason. Known limit: an older ccpr
  without `ccpr hook` exits 2 itself, so a guard blocks with its usage text
  instead of the message (fail closed, misleading message).
- A context hook must never block (exit 2 would block a prompt), so every
  non-zero code is mapped to 1, a non-blocking error shown to the user. Claude
  Code shows only the first stderr line of such an error, so ccpr's own stderr is
  discarded (a traceback would come first) and the message is the only line; it
  names the command that reproduces the failure.

The messages are one line and use no backtick or `$(`: inside double quotes both
would run a command. Only `$rc` expands.

`settings.json` and `settings.local.json` are never read or written through a
symlink, and neither is anything below a symlinked or non-directory `.claude` (every link is refused, also one
into the project): `merge_settings()`, `set_default_mode()`, `remove_additional_directories()`, `add_allow_rules()` and
`set_auto_compact_window()` raise `InvalidSettingsError` first. Reading through a planted symlink and
merging its content into what is written back would be a file-read primitive
(same stance as `ccpr.install.agents`).
"""

import json
import re
from dataclasses import dataclass, field

from ccpr.atomic import write_atomic
from ccpr.hooknames import HOOK_KINDS, SAFE_NAME_PATTERN
from ccpr.install.claudedir import verify_claude_dir
from ccpr.paths import UnsafeStatePathError

DENIED_TOOL = "SendMessage"

# Actions only the human decides, asked as plain rules.
_HUMAN_ACTIONS = ("decide", "runs abandon", "gate-manual", "config pin-version", "config permission-mode")
_ASK_RULES = tuple(f"Bash(ccpr {action}:*)" for action in _HUMAN_ACTIONS)

# Rules ccpr keeps in `permissions.<list>`. `Edit(...)` rather than `Write(...)`:
# a `Write` rule does not stop the Write tool. Deny and ask win over allow.
PERMISSION_RULES = {
    "deny": (
        DENIED_TOOL,
        "Edit(.ccpr-state/runs/**)",
        "Edit(.claude/settings.json)",
        "Edit(.claude/settings.local.json)",
        "Edit(ccpr.config.yml)",
    ),
    "ask": _ASK_RULES,
    "allow": ("Bash(ccpr:*)",),
}

_DIAGNOSIS = "(127 means ccpr is not on PATH); run ccpr --version to diagnose"


def _guard_text(name):
    message = f"ccpr hook {name} failed closed with exit code $rc {_DIAGNOSIS}"
    return f'ccpr hook {name} || {{ rc=$?; [ "$rc" -eq 2 ] && exit 2; echo "{message}" >&2; exit 2; }}'


def _context_text(name):
    message = (
        f"ccpr hook {name} failed with exit code $rc (127 means ccpr is not on PATH); "
        f"run ccpr --version or reproduce with: ccpr hook {name} </dev/null"
    )
    return f'ccpr hook {name} 2>/dev/null || {{ rc=$?; echo "{message}" >&2; exit 1; }}'


def guard_command(name):
    """The shell command that runs the guard `name`, failing closed. Checks the
    name's shape only (it is interpolated into a shell command); `hook_command()`
    also requires a known hook.
    """
    _require_safe_name(name)
    return _guard_text(name)


def context_command(name):
    """The shell command that runs the context hook `name`, never blocking."""
    _require_safe_name(name)
    return _context_text(name)


def _command_regex(text_for):
    """A regex matching `text_for(name)` for any safe name, the name captured as
    group `name` and every further occurrence required to repeat it.
    """
    marker = "\0"
    parts = text_for(marker).split(marker)
    pattern = re.escape(parts[0])
    for index, part in enumerate(parts[1:]):
        pattern += (f"(?P<name>{SAFE_NAME_PATTERN.pattern[1:-1]})" if index == 0 else "(?P=name)") + re.escape(part)
    return re.compile(pattern)


def _require_safe_name(name):
    if not isinstance(name, str) or not SAFE_NAME_PATTERN.fullmatch(name):
        raise ValueError(f"unsafe hook name: {name!r}")


# The exact shapes the builders above generate, so a foreign command that merely
# runs `ccpr hook` is never mistaken for ccpr's own. Always matched with
# `.fullmatch()`: `.match()` would accept a trailing newline. Only the current
# shapes: an entry of an older format is left alone.
_HOOK_COMMAND_REGEXES = (_command_regex(_guard_text), _command_regex(_context_text))


class InvalidSettingsError(Exception):
    """`.claude/settings.json` exists but is not a valid JSON object. It is
    validated fully before any write and never overwritten in this case.
    """


@dataclass
class SettingsMergeResult:
    """What changed in `.claude/settings.json` on this run."""

    created_file: bool
    changed: bool  # False: the file already had exactly this content and was not written
    hooks_added: list = field(default_factory=list)  # "<event>/<name>"
    hooks_removed: list = field(default_factory=list)
    hooks_unchanged: list = field(default_factory=list)
    rules_added: list = field(default_factory=list)  # "<list>:<rule>"


def hook_command(name):
    """The exact shell command string registered for the hook `name`: the guard
    form or the context form, by the kind `ccpr.hooknames` gives the name.

    Re-checks the name: `validate()` only runs through the loader, and a
    `HookRegistryEntry` can be constructed directly. This is the one place a
    name is interpolated into a shell command.
    """
    if HOOK_KINDS.get(name) == "guard":
        return guard_command(name)
    if HOOK_KINDS.get(name) == "context":
        return context_command(name)
    raise ValueError(f"unknown hook name: {name!r}")


def merge_settings(project_root, registry):
    """Merge `registry`'s hooks and `PERMISSION_RULES` into
    `<project_root>/.claude/settings.json`, creating it if missing. Raises
    `InvalidSettingsError` (writing nothing) if an existing file is unreadable, not
    valid UTF-8 or not a valid JSON object.
    """
    settings_path = _claude_file(project_root, "settings.json")

    if settings_path.is_symlink():
        # Checked first: `is_file()` below would follow the symlink.
        raise InvalidSettingsError(f"{settings_path}: refusing to read/write through a symlink")

    created_file = not settings_path.is_file()
    raw = None
    if created_file:
        data = {}
    else:
        try:
            raw = settings_path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise InvalidSettingsError(f"{settings_path}: invalid JSON: {exc}") from exc
        except (UnicodeDecodeError, OSError) as exc:
            raise InvalidSettingsError(f"{settings_path}: cannot read file: {exc}") from exc
        if not isinstance(data, dict):
            raise InvalidSettingsError(f"{settings_path}: expected a JSON object at the top level")

    prior_names = _extract_ccpr_hooks(data)

    existing_hooks = data.get("hooks")
    if existing_hooks is not None and not isinstance(existing_hooks, dict):
        raise InvalidSettingsError("hooks: expected a JSON object")

    working_hooks = _strip_ccpr_hooks(existing_hooks or {})
    current_names = _add_registry_hooks(working_hooks, registry)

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
        hooks_added=sorted(current_names - prior_names),
        hooks_removed=sorted(prior_names - current_names),
        hooks_unchanged=sorted(prior_names & current_names),
        rules_added=rules_added,
    )


def set_default_mode(project_root, mode):
    """Set `permissions.defaultMode` to `mode` in
    `<project_root>/.claude/settings.local.json`, creating the file if missing,
    keeping every other entry. Returns the replaced value (`None` if there was
    none). Raises `InvalidSettingsError` (writing nothing) if the file is a
    symlink, unreadable, not valid UTF-8 or not a JSON object, or `permissions`
    is not an object.
    """
    local_path = _local_settings_path(project_root)
    data = _load_local_settings(local_path)
    permissions = _local_permissions(data, local_path)

    previous = permissions.get("defaultMode")
    permissions["defaultMode"] = mode
    _write_local_settings(local_path, data)
    return previous


def remove_additional_directories(project_root, directories):
    """Remove each of `directories` from `permissions.additionalDirectories` in
    `<project_root>/.claude/settings.local.json`, keeping every other entry and key. Returns the
    entries removed, in the order of `directories` (none: the file is not written, and a missing file
    is not created). Raises `InvalidSettingsError` (writing nothing) like `set_default_mode()`, and
    if `additionalDirectories` is not an array.
    """
    local_path = _local_settings_path(project_root)
    data = _load_local_settings(local_path)
    permissions = _local_permissions(data, local_path)

    listed = permissions.get("additionalDirectories", [])
    if not isinstance(listed, list):
        raise InvalidSettingsError(f"{local_path}: permissions.additionalDirectories: expected a JSON array")
    removed = [directory for directory in directories if directory in listed]
    if not removed:
        return []
    permissions["additionalDirectories"] = [entry for entry in listed if entry not in removed]
    _write_local_settings(local_path, data)
    return removed


def add_allow_rules(project_root, rules):
    """Add each of `rules` that is missing to `permissions.allow` in
    `<project_root>/.claude/settings.local.json`, creating the file if missing,
    keeping every other entry. Returns the rules added (none: the file is not
    written). Raises `InvalidSettingsError` (writing nothing) like
    `set_default_mode()`, and if `allow` is not an array.
    """
    local_path = _local_settings_path(project_root)
    data = _load_local_settings(local_path)
    permissions = _local_permissions(data, local_path)

    allowed = permissions.setdefault("allow", [])
    if not isinstance(allowed, list):
        raise InvalidSettingsError(f"{local_path}: permissions.allow: expected a JSON array")
    added = [rule for rule in dict.fromkeys(rules) if rule not in allowed]
    if not added:
        return []
    allowed.extend(added)
    _write_local_settings(local_path, data)
    return added


def set_auto_compact_window(project_root, value):
    """Set `autoCompactWindow` to `value` in
    `<project_root>/.claude/settings.local.json`, creating the file if missing,
    keeping every other entry. Returns whether it was set (`False`: the key is
    already there, with any value, and the file is not written). Raises
    `InvalidSettingsError` (writing nothing) like `set_default_mode()`.
    """
    local_path = _local_settings_path(project_root)
    data = _load_local_settings(local_path)

    if "autoCompactWindow" in data:
        return False
    data["autoCompactWindow"] = value
    _write_local_settings(local_path, data)
    return True


def read_auto_compact_window(project_root):
    """The `autoCompactWindow` value in `settings.local.json` (`None` if absent)."""
    return _load_local_settings(_local_settings_path(project_root)).get("autoCompactWindow")


def _claude_file(project_root, name):
    """`.claude/<name>` of the project, after `.claude` itself was checked."""
    try:
        return verify_claude_dir(project_root) / name
    except UnsafeStatePathError as exc:
        raise InvalidSettingsError(str(exc)) from exc


def _local_settings_path(project_root):
    local_path = _claude_file(project_root, "settings.local.json")
    if local_path.is_symlink():
        raise InvalidSettingsError(f"{local_path}: refusing to read/write through a symlink")
    return local_path


def _load_local_settings(local_path):
    """The JSON object of `settings.local.json`, `{}` if the file is missing."""
    if not local_path.is_file():
        return {}
    try:
        data = json.loads(local_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise InvalidSettingsError(f"{local_path}: invalid JSON: {exc}") from exc
    except (UnicodeDecodeError, OSError) as exc:
        raise InvalidSettingsError(f"{local_path}: cannot read file: {exc}") from exc
    if not isinstance(data, dict):
        raise InvalidSettingsError(f"{local_path}: expected a JSON object at the top level")
    return data


def _local_permissions(data, local_path):
    permissions = data.setdefault("permissions", {})
    if not isinstance(permissions, dict):
        raise InvalidSettingsError(f"{local_path}: permissions: expected a JSON object")
    return permissions


def _write_local_settings(local_path, data):
    local_path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(local_path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def _is_ccpr_command(command):
    return _ccpr_hook_name_from_command(command) is not None


def _ccpr_hook_name_from_command(command):
    """The hook name a ccpr-generated `command` was built from, or `None`."""
    if not isinstance(command, str):
        return None
    for regex in _HOOK_COMMAND_REGEXES:
        match = regex.fullmatch(command)
        if match:
            return match.group("name")
    return None


def _extract_ccpr_hooks(data):
    """`{"<event>/<name>", ...}` for every ccpr hook currently present."""
    found = set()
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        return found

    for event, groups in hooks.items():
        if not isinstance(groups, list):
            continue
        for group in groups:
            if not isinstance(group, dict):
                continue
            for hook in group.get("hooks", []) or []:
                if not isinstance(hook, dict):
                    continue
                name = _ccpr_hook_name_from_command(hook.get("command"))
                if name is not None:
                    found.add(f"{event}/{name}")
    return found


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
    resulting `{"<event>/<name>", ...}` set.
    """
    current = set()

    for entry in registry.hooks:
        group = {}
        if entry.matcher is not None:
            group["matcher"] = entry.matcher
        group["hooks"] = [
            {
                "type": "command",
                "command": hook_command(entry.name),
                "timeout": entry.timeout,
            }
        ]
        hooks.setdefault(entry.event, []).append(group)
        current.add(f"{entry.event}/{entry.name}")

    return current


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
