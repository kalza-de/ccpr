"""Detection of entries left by the submodule installation.

A project that used ccpr as a `.ccpr` submodule holds hook commands that run
`python3` on a ccpr hook script, permission rules for `.ccpr/bin/ccpr` and a
`.gitmodules` entry for `.ccpr`. `ccpr init` does not migrate them: it names
them and stops before writing anything, and the human removes them.

Reading is best effort: an unreadable or malformed file yields no finding here,
the step that needs the file reports its own error.
"""

import json
import re
from pathlib import Path

from ccpr import saferead
from ccpr.paths import DOT_CCPR_DIR_NAME

SETTINGS_FILE = ".claude/settings.json"
GITMODULES_FILE = ".gitmodules"

PROCEDURE = (
    f"Remove these entries by hand, in a terminal: delete the legacy hook commands and permission rules "
    f"from {SETTINGS_FILE}, remove the {DOT_CCPR_DIR_NAME} submodule, then run ccpr init again."
)

_PERMISSION_LISTS = ("allow", "ask")
_OLD_BIN = f"{DOT_CCPR_DIR_NAME}/bin/ccpr"
_OLD_HOOKS_DIR = f"{DOT_CCPR_DIR_NAME}/hooks/"
_PYTHON_ON_HOOK_SCRIPT = re.compile(r"\bpython3\s+\"?[^\s\"]*hooks/[^\s\"]*\.py")
_SUBMODULE_PATH_LINE = re.compile(r"^\s*path\s*=\s*(\S+)\s*$")


def find_legacy_entries(project_root):
    """One finding line per legacy entry under `project_root`: the file and the entry."""
    root = Path(project_root)
    return [
        *_settings_findings(_read_json_object(root / SETTINGS_FILE)),
        *_submodule_findings(_read_text(root / GITMODULES_FILE)),
    ]


def _read_text(path):
    try:
        return saferead.read_text(path)
    except saferead.UnsafeFileReadError:
        return ""


def _read_json_object(path):
    try:
        data = json.loads(_read_text(path))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _one_line(text):
    return " ".join(text.splitlines())


def _settings_findings(settings):
    findings = []
    for command in _hook_commands(settings):
        if _OLD_HOOKS_DIR in command or _PYTHON_ON_HOOK_SCRIPT.search(command):
            findings.append(f"{SETTINGS_FILE}: hook command {_one_line(command)}")
    permissions = settings.get("permissions")
    if isinstance(permissions, dict):
        for kind in _PERMISSION_LISTS:
            rules = permissions.get(kind)
            for rule in rules if isinstance(rules, list) else []:
                if isinstance(rule, str) and _OLD_BIN in rule:
                    findings.append(f"{SETTINGS_FILE}: permissions.{kind} rule {_one_line(rule)}")
    return findings


def _hook_commands(settings):
    hooks = settings.get("hooks")
    for groups in hooks.values() if isinstance(hooks, dict) else []:
        for group in groups if isinstance(groups, list) else []:
            entries = group.get("hooks") if isinstance(group, dict) else None
            for entry in entries if isinstance(entries, list) else []:
                command = entry.get("command") if isinstance(entry, dict) else None
                if isinstance(command, str):
                    yield command


def _submodule_findings(gitmodules_text):
    findings = []
    for line in gitmodules_text.splitlines():
        match = _SUBMODULE_PATH_LINE.match(line)
        if match and match.group(1).strip('"').rstrip("/") == DOT_CCPR_DIR_NAME:
            findings.append(f"{GITMODULES_FILE}: submodule path {DOT_CCPR_DIR_NAME}")
    return findings
