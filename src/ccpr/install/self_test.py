"""Post-install/session-start verification for `ccpr init`.

Returns `CheckResult` records (id, status, message), not printed text, so the
CLI, the session-start hook and `--json` render the same checks their own way.
`quick=True` restricts the run to cheap, local, network-free checks (every
session start); the default also verifies the work-item provider is reachable.

Checks:
- agent copies: `.claude/agents/*.md` byte-identical to `<data_root>/agents/*.md` and
  the valid own agents in `.ccpr-custom/agents/*.md`, and no leftover copy of an agent
  without a source (else fail); each refused own agent file is a fail of its own.
- legacy entries of the submodule installation (`ccpr.install.legacy`): any finding fails,
  the message is the finding lines.
- every hook in `<data_root>/hooks/registry.yml` registered in `.claude/settings.json` with
  the expected command, and every `PERMISSION_RULES` entry present. A hook name
  that is not a `ccpr hook` subcommand (`ccpr.hooknames`) fails the registry
  load; the lookup is in the code mapping and never runs a hook.
- `ccpr.config.yml`: absent -> `info` (a later recipe creates it); present ->
  must validate.
- work-item provider: `files` -> its state directory exists or is created
  lazily; `youtrack` -> a token resolves for its `instance` from the user-local
  credentials file and (unless `quick`) the API answers. Never falls back to
  `files` on a youtrack problem: that would hide a broken provider behind
  wrong data.

Only `youtrack.instance` is read from the project config; which secret is
sent, and to which host, is resolved from the user-local credentials entry of
that name (see `ccpr.credentials` and
docs/adr/0003-credentials-outside-the-repository.md). No
redirect away from the entry's `base_url` is followed
(`ccpr.engine.workitems.http.NoRedirectHandler`) and the token never appears in
a message.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from ccpr.engine.workitems import provider_class
from ccpr.install import agents as agents_mod
from ccpr.install import legacy as legacy_mod
from ccpr.install.claudedir import verify_claude_dir
from ccpr.install.settings import PERMISSION_RULES, hook_command
from ccpr.paths import UnsafeStatePathError
from ccpr.resolver import LOCAL_SOURCE_DIR, agent_source_files, load_config
from ccpr.schema.check import CONFIG_FILENAME
from ccpr.schema.document import load_yaml_document
from ccpr.schema.hook_registry import HookRegistry

REGISTRY_MISSING_REASON = "missing -- the ccpr installation is incomplete (package data); reinstall ccpr"


@dataclass(frozen=True)
class CheckResult:
    """One self-test check outcome.

    `status` is one of "ok", "warn", "fail", "info". Only "fail" makes
    `ccpr init` exit non-zero -- "warn"/"info" are surfaced but don't
    block.
    """

    id: str
    status: str
    message: str


def self_test(project_root, data_root, *, quick=False):
    """Run every check and return the full list of `CheckResult`."""
    project_root = Path(project_root)
    data_root = Path(data_root)

    results = []
    results.extend(_check_agent_copies(data_root, project_root))
    results.extend(_check_legacy_entries(project_root))
    results.extend(_check_settings(data_root, project_root))
    results.extend(_check_config_and_provider(project_root, quick=quick))
    return results


def _check_agent_copies(data_root, project_root):
    try:
        verify_claude_dir(project_root, agents_mod.DEST_SUBDIR.name)
    except UnsafeStatePathError as exc:
        return [CheckResult("agent-copies", "fail", str(exc))]

    results = []
    source_dir = data_root / "agents"
    own_source_dir = project_root / LOCAL_SOURCE_DIR / "agents"
    dest_dir = project_root / ".claude" / "agents"

    source_files, source_issues = agent_source_files(data_root, project_root)
    source_names = {src.name for src in source_files}

    for src in source_files:
        dest = dest_dir / src.name
        check_id = f"agent-copy:{src.name}"
        if not dest.is_file() or dest.is_symlink():
            results.append(CheckResult(check_id, "fail", f"{dest}: missing (expected a copy of {src})"))
            continue
        if dest.read_bytes() != src.read_bytes():
            results.append(CheckResult(check_id, "fail", f"{dest}: content differs from {src}"))
            continue
        results.append(CheckResult(check_id, "ok", f"{dest}: matches {src}"))

    results.extend(_own_agent_source_failures(source_issues))
    refused_names = {Path(issue.file).name for issue in source_issues}

    managed = agents_mod.read_managed_block(project_root / ".gitignore")
    stale_names = sorted({Path(entry).name for entry in managed} - source_names - refused_names)
    for name in stale_names:
        dest = dest_dir / name
        if dest.is_file() and not dest.is_symlink():
            results.append(
                CheckResult(
                    f"agent-copy:{name}",
                    "fail",
                    f"{dest}: stale copy -- {name} has no agent source (shipped in {source_dir}, "
                    f"own in {own_source_dir}), run `ccpr init` again to remove it",
                )
            )

    return results


def _own_agent_source_failures(source_issues):
    """One fail per refused own agent file, naming the file and every reason."""
    reasons_by_stem = {}
    for issue in source_issues:
        reasons_by_stem.setdefault(Path(issue.file).stem, []).append(issue.format())
    return [
        CheckResult(f"agent-source:{stem}", "fail", "; ".join(reasons)) for stem, reasons in reasons_by_stem.items()
    ]


def _check_legacy_entries(project_root):
    findings = legacy_mod.find_legacy_entries(project_root)
    if findings:
        noun = "finding" if len(findings) == 1 else "findings"
        return [CheckResult("legacy-entries", "fail", f"{len(findings)} {noun}: " + "\n".join(findings))]
    return [CheckResult("legacy-entries", "ok", "no entries of the submodule installation")]


def _check_settings(data_root, project_root):
    try:
        verify_claude_dir(project_root)
    except UnsafeStatePathError as exc:
        return [CheckResult("settings-file", "fail", str(exc))]

    settings_path = project_root / ".claude" / "settings.json"
    if not settings_path.is_file():
        return [CheckResult("settings-file", "fail", f"{settings_path}: missing")]

    try:
        data = json.loads(settings_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [CheckResult("settings-file", "fail", f"{settings_path}: invalid JSON: {exc}")]

    results = [CheckResult("settings-file", "ok", f"{settings_path}: present")]
    results.extend(_check_registry_hooks(data_root, data))
    results.extend(_check_permission_rules(data))
    return results


def _check_registry_hooks(data_root, settings_data):
    registry_path = data_root / "hooks" / "registry.yml"
    if not registry_path.is_file():
        return [
            CheckResult(
                "hooks-registry",
                "fail",
                f"{registry_path}: {REGISTRY_MISSING_REASON}",
            )
        ]

    result = load_yaml_document(registry_path, HookRegistry)
    if not result.ok:
        return [
            CheckResult(
                "hooks-registry", "fail", f"{registry_path}: failed to load: {[i.format() for i in result.issues]}"
            )
        ]

    hooks = settings_data.get("hooks", {}) if isinstance(settings_data.get("hooks"), dict) else {}
    results = []

    for entry in result.document.hooks:
        expected_command = hook_command(entry.name)
        check_id = f"hook:{entry.event}/{entry.name}"
        groups = hooks.get(entry.event, []) if isinstance(hooks.get(entry.event), list) else []
        found = any(
            isinstance(group, dict)
            and any(
                isinstance(hook, dict) and hook.get("command") == expected_command
                for hook in (group.get("hooks") or [])
            )
            for group in groups
        )
        if found:
            results.append(CheckResult(check_id, "ok", f"settings.json: {entry.event}/{entry.name} registered"))
        else:
            results.append(CheckResult(check_id, "fail", f"settings.json: missing hook for {entry.event}/{entry.name}"))

    return results


def _check_permission_rules(settings_data):
    permissions = settings_data.get("permissions", {})
    if not isinstance(permissions, dict):
        permissions = {}

    results = []
    for kind, rules in PERMISSION_RULES.items():
        present = permissions.get(kind, [])
        for rule in rules:
            check_id = f"permission:{kind}:{rule}"
            if isinstance(present, list) and rule in present:
                results.append(CheckResult(check_id, "ok", f"settings.json: {rule} is in permissions.{kind}"))
            else:
                results.append(
                    CheckResult(check_id, "fail", f"settings.json: {rule} is missing from permissions.{kind}")
                )
    return results


def _check_config_and_provider(project_root, *, quick):
    config_load = load_config(project_root)
    if config_load.path is None:
        return [
            CheckResult(
                "config-missing",
                "info",
                f"no {CONFIG_FILENAME} found -- the project-setup recipe will create one",
            )
        ]

    if config_load.issues:
        # One id per issue, so independent problems in one file do not collide
        # in --json output.
        return [
            CheckResult(f"config-invalid:{issue.field}", "fail", f"{config_load.path}: {issue.format()}")
            for issue in config_load.issues
        ]

    results = [CheckResult("config-valid", "ok", f"{config_load.path}: valid")]
    if quick:
        # The provider check is excluded from quick mode entirely, not just its
        # network call.
        return results

    results.extend(_check_work_items_provider(project_root, config_load.config.work_items))
    return results


def _check_work_items_provider(project_root, work_items):
    checks = provider_class(work_items).self_test_checks(project_root, work_items)
    return [CheckResult(check_id, status, detail) for check_id, status, detail in checks]
