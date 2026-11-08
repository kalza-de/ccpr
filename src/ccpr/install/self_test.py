"""Post-install/session-start verification for `ccpr init`.

Returns `CheckResult` records (id, status, message), not printed text, so the
CLI, the session-start hook and `--json` render the same checks their own way.
`quick=True` restricts the run to cheap, local, network-free checks (every
session start); the default also verifies the work-item provider is reachable.

Checks:
- agent copies: `.claude/agents/*.md` byte-identical to `<data_root>/agents/*.md`
  and no leftover copy of an agent ccpr no longer ships (else fail).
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
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from ccpr import credentials
from ccpr import paths as ccpr_paths
from ccpr.engine.workitems.http import NoRedirectHandler
from ccpr.engine.workitems.provider import WorkItemAuthError, WorkItemError
from ccpr.engine.workitems.youtrack import FIELDS_NOT_CHECKED, missing_project_fields, optional_field_gap
from ccpr.install import agents as agents_mod
from ccpr.install import legacy as legacy_mod
from ccpr.install.settings import PERMISSION_RULES, hook_command
from ccpr.resolver import load_config
from ccpr.schema.check import CONFIG_FILENAME
from ccpr.schema.document import load_yaml_document
from ccpr.schema.hook_registry import HookRegistry

_YOUTRACK_TIMEOUT_SECONDS = 5
_YOUTRACK_PING_PATH = "/api/users/me?fields=login"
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
    results = []
    source_dir = data_root / "agents"
    dest_dir = project_root / ".claude" / "agents"

    source_files = sorted(source_dir.glob("*.md")) if source_dir.is_dir() else []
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

    managed = agents_mod.read_managed_block(project_root / ".gitignore")
    stale_names = sorted({Path(entry).name for entry in managed} - source_names)
    for name in stale_names:
        dest = dest_dir / name
        if dest.is_file() and not dest.is_symlink():
            results.append(
                CheckResult(
                    f"agent-copy:{name}",
                    "fail",
                    f"{dest}: stale copy -- {name} is no longer shipped in {source_dir}, "
                    "run `ccpr init` again to remove it",
                )
            )

    return results


def _check_legacy_entries(project_root):
    findings = legacy_mod.find_legacy_entries(project_root)
    if findings:
        noun = "finding" if len(findings) == 1 else "findings"
        return [CheckResult("legacy-entries", "fail", f"{len(findings)} {noun}: " + "\n".join(findings))]
    return [CheckResult("legacy-entries", "ok", "no entries of the submodule installation")]


def _check_settings(data_root, project_root):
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
            results.append(
                CheckResult(check_id, "fail", f"settings.json: missing hook for {entry.event}/{entry.name}")
            )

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
    if work_items.provider == "files":
        return [_check_files_provider(project_root)]
    return _check_youtrack_provider(work_items.youtrack, project_root)


def _check_files_provider(project_root):
    try:
        workitems_dir = ccpr_paths.verify_state_dir(project_root, "workitems")
    except ccpr_paths.UnsafeStatePathError as exc:
        # A symlinked .ccpr-state/workitems should fail loudly here, not later as
        # a WorkItemValidationError on the first `ccpr item` call.
        return CheckResult("workitems-files", "fail", str(exc))
    if workitems_dir.is_dir():
        return CheckResult("workitems-files", "ok", f"{workitems_dir}: present")
    return CheckResult(
        "workitems-files",
        "warn",
        f"{workitems_dir}: not created yet -- the files provider creates it lazily on first work-item write",
    )


def _check_youtrack_provider(youtrack, project_root):
    try:
        resolved, token_error = credentials.resolve_token(youtrack.instance, project_root=project_root)
    except credentials.CredentialsError as exc:
        # resolve_token() raises for plain http to a non-loopback host without
        # the allow_insecure_http opt-in; report it as an ordinary failing check.
        return [CheckResult("workitems-youtrack-token", "fail", str(exc))]
    if token_error is not None:
        return [CheckResult("workitems-youtrack-token", "fail", token_error)]

    # The transparency line is a CheckResult (not a bare print) so it goes through
    # the same rendering as every other check, including `--json`; its position
    # ahead of "...-reachable" means "before the live request".
    checking = CheckResult(
        "workitems-youtrack-checking",
        "info",
        f"checking {_checking_target(youtrack, resolved)} with {resolved.source_description}",
    )

    reachable = _check_youtrack_reachable(youtrack.label, resolved.base_url, resolved.value)
    results = [checking, CheckResult("workitems-youtrack-token", "ok", "youtrack token resolved"), reachable]
    if reachable.status == "ok":
        results.append(_check_youtrack_fields(youtrack, project_root))
    return results


def _check_youtrack_fields(youtrack, project_root):
    """The project lacks a required field (fail), only the milestone or sprint
    field (warn), or none (ok). A failing listing is a fail with its message."""
    check_id = "workitems-youtrack-fields"
    try:
        required, optional = missing_project_fields(project_root, youtrack)
    except WorkItemAuthError:
        return CheckResult(check_id, "warn", f"{youtrack.label}: {FIELDS_NOT_CHECKED}")
    except WorkItemError as exc:
        return CheckResult(check_id, "fail", f"{youtrack.label}: {exc}")
    problems = []
    if required:
        names = ", ".join(repr(name) for name in required)
        problems.append(f"project {youtrack.project!r} has no custom field {names} -- add the field to this project in youtrack")
    problems.extend(optional_field_gap(name, key) for name, key in optional)
    if not problems:
        return CheckResult(check_id, "ok", f"{youtrack.label}: project fields present")
    return CheckResult(check_id, "fail" if required else "warn", f"{youtrack.label}: " + "; ".join(problems))


def _checking_target(youtrack, resolved):
    """The tracker as named in the config plus the host the local entry stores,
    so the human sees where the secret goes before it is sent.
    """
    return f"{youtrack.label} ({resolved.base_url})"


def _check_youtrack_reachable(label, base_url, token):
    url = base_url.rstrip("/") + _YOUTRACK_PING_PATH
    request = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
    )
    opener = urllib.request.build_opener(NoRedirectHandler)

    try:
        with opener.open(request, timeout=_YOUTRACK_TIMEOUT_SECONDS):
            pass
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            message = f"{label}: authentication failed (HTTP {exc.code}) -- check the token"
        elif exc.code == 404:
            message = f"{label}: not found (HTTP 404) -- check base_url"
        else:
            message = f"{label}: HTTP {exc.code}"
        return CheckResult("workitems-youtrack-reachable", "fail", message)
    except urllib.error.URLError as exc:
        return CheckResult(
            "workitems-youtrack-reachable",
            "fail",
            f"{label}: unreachable -- {exc.reason} (check host/VPN)",
        )
    except OSError as exc:
        return CheckResult("workitems-youtrack-reachable", "fail", f"{label}: unreachable -- {exc}")
    except ValueError:
        # http.client's header-injection guard raises a ValueError whose message
        # embeds the raw header value, i.e. the token. Never surface its text.
        return CheckResult(
            "workitems-youtrack-reachable",
            "fail",
            f"{label}: the resolved token contains a character that isn't valid in an HTTP header",
        )

    return CheckResult("workitems-youtrack-reachable", "ok", f"{label}: reachable")
