"""`ccpr config` -- setup tooling for `ccpr.config.yml`: `detect`,
`write --answers`, `credentials --answers`, `show`, `propose-mappings`, `pin-version`,
`permission-mode`. The `project-setup` recipe calls this; nobody hand-writes the YAML.

`detect` reports what `ccpr.setup.detect` finds. `write` merges that with a
`--answers <file.yml>` (`SetupAnswers`) into a full config, validates it,
prints a unified diff against the existing file (a second run is a
reconfigure) and writes atomically unless `--dry-run`. `show` prints the
config on disk. `pin-version [<version>]` is the only way `ccpr_version` is set
(`write` never sets it: over an invalid config it keeps a valid one, writes as
before when there is none, and refuses when a present one is invalid or the
file cannot be read as YAML): it writes the installed version, or exactly the
version it is given, and refuses (exit 1, file untouched) an unknown installed
version without an argument and a string that is not a PEP 440 version.
Its ask rule and the deny on editing `ccpr.config.yml` keep an agent from
changing the pin.

`permission-mode <acceptEdits|auto>` sets `permissions.defaultMode` in
`.claude/settings.local.json` of the project and nowhere else, keeping every
other entry and naming a replaced value. It refuses (exit 1, file untouched) a
symlink or a file that is not a JSON object. Its ask rule keeps an agent from
raising the mode: `settings.local.json` is not committed, so nobody would see it.

An answers file's `youtrack_credentials` never lands in `ccpr.config.yml`:
`write` sends it to the user-local credentials file
(`credentials.upsert_credential()`) and states the exact binding
(`binding $YOUTRACK_TOKEN to https://yt.example in <path>`; with `--json`
the `credentials_*` fields); `credentials --answers` files only that entry and writes no config. In a real write the binding is stated right
after the config and the credentials file are written; with `--dry-run` it
is stated without writing either, so it can be read before confirming.
With an `instance` the entry is keyed by that name and carries the host, so
the config holds no host. `show` reports only whether a credentials entry
exists, never the token or a host from the credentials file.

Exit codes as in `ccpr check`/`ccpr init`: 0 ok; 1 validation error (invalid
answers/merged config/regulatory pack; nothing written); 2 usage error.

See docs/adr/0003-credentials-outside-the-repository.md.
"""

import dataclasses
import difflib
import json
import os
import sys
from pathlib import Path

from .. import credentials, versioning
import yaml
from ..engine import gate, gitops
from ..install import settings
from ..engine.workitems import WorkItemError, WorkItemValidationError, provider_class
from ..atomic import write_atomic
from ..paths import data_root
from ..resolver import LOCAL_SOURCE_DIR, load_config
from ..schema.check import CONFIG_FILENAME
from ..schema.config import DEFAULT_MILESTONE_FIELD, BacklogReviewConfig, ProjectConfig, ProjectMeta, SetupAnswers
from ..schema.document import (
    DocumentReadError,
    YamlParseError,
    load_yaml_document,
    read_text_no_follow,
    safe_load_yaml,
)
from ..schema.loader import dump_dataclass, load_dataclass
from ..setup.detect import config_issues, config_symlink_reason, detect
from ..text_safety import sanitize_for_terminal
from . import context


def build_parser():
    return context.build_group_parser("ccpr config", None, SUBCOMMANDS)


@context.guarded("ccpr config")
def run(argv):
    return context.run_group(build_parser(), argv)


def _add_project_flag(parser):
    parser.add_argument(
        "--project",
        metavar="<dir>",
        help="start directory of the project root lookup (default: CLAUDE_PROJECT_DIR, else the working directory)",
    )


def _add_json_flag(parser):
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON instead of plain text")


# ---------------------------------------------------------------- detect


def _configure_detect(parser):
    _add_project_flag(parser)
    _add_json_flag(parser)


def _run_detect(args):
    project_root = gitops.project_root(args.project)
    result = detect(project_root)
    issues = config_issues(project_root)

    if args.json:
        payload = dataclasses.asdict(result)
        if issues:
            payload["config_issues"] = issues
        print(json.dumps(payload, indent=2))
    else:
        print(f"project root: {result.project_root}")
        print(f"git host: {result.git_host} (remote: {result.git_remote_url or '(none)'})")
        print(f"languages: {', '.join(result.languages) or '(none detected)'}")
        if result.frameworks:
            print(f"frameworks: {', '.join(result.frameworks)}")
        print(f"docs/ present: {result.has_docs_dir}")
        print(f"greenfield: {result.is_greenfield}")
        print(f"existing config: {result.existing_config}")
        for issue in issues:
            print(f"config issue: {sanitize_for_terminal(issue)}")
        if result.suggested_commands:
            print("suggested commands:")
            for name, command in result.suggested_commands.items():
                print(f"  {name}: {command}")
        _print_command_gaps(result.command_gaps)

    return context.EXIT_OK


def _print_command_gaps(gaps):
    if not gaps:
        return
    print("command gaps:")
    for name, gap in gaps.items():
        print(sanitize_for_terminal(f"  {name}: {gap['command']} -- {gap['reason']}"))


# ------------------------------------------------------------------ show


def _config_load_failure(prog, loaded):
    """The exit code for a config `load_config()` found but that cannot be used
    (a symlink, which is never followed here, or a file with issues, which are
    printed and followed by one error line); `None` if `loaded.config` is usable.
    """
    symlink_reason = config_symlink_reason(loaded.path)
    if symlink_reason is not None:
        context.print_error(prog, f"{loaded.path}: {symlink_reason} -- nothing done")
        return context.EXIT_ENGINE_ERROR
    if loaded.config is None:
        for issue in loaded.issues:
            context.print_notice(prog, issue.format())
        context.print_error(prog, f"{loaded.path} is invalid -- nothing done")
        return context.EXIT_ENGINE_ERROR
    return None


def _configure_show(parser):
    _add_project_flag(parser)
    _add_json_flag(parser)


def _run_show(args):
    project_root = gitops.project_root(args.project)
    loaded = load_config(project_root)
    if loaded.path is None:
        if args.json:
            print(json.dumps({"exists": False, "path": str(project_root / CONFIG_FILENAME)}, indent=2))
        else:
            print(f"no {CONFIG_FILENAME} found at {project_root / CONFIG_FILENAME}")
        return context.EXIT_OK
    failure = _config_load_failure("ccpr config show", loaded)
    if failure is not None:
        return failure
    config_path = loaded.path

    work_items = loaded.config.work_items
    provider = provider_class(work_items)
    credentials_status = provider.credentials_status(project_root, work_items)
    insecure_http_warning = provider.insecure_http_warning(project_root, work_items)

    if args.json:
        payload = {"exists": True, "path": str(config_path), "config": dataclasses.asdict(loaded.config)}
        if credentials_status is not None:
            entry = {
                "exists": credentials_status.kind == "found",
                "source": credentials_status.detail if credentials_status.kind == "found" else None,
            }
            if credentials_status.kind == "error":
                entry["error"] = credentials_status.detail
            payload[f"{credentials_status.tracker}_credentials"] = entry
        if insecure_http_warning is not None:
            payload["insecure_http_warning"] = insecure_http_warning
        print(json.dumps(payload, indent=2))
    else:
        print(config_path.read_text(encoding="utf-8"), end="")
        if credentials_status is not None:
            prefix = f"{credentials_status.tracker} credentials"
            if credentials_status.kind == "found":
                print(f"{prefix}: found ({credentials_status.detail})")
            elif credentials_status.kind == "missing":
                print(
                    f"{prefix}: not found for {credentials_status.label} -- "
                    f"run `ccpr config credentials --answers <file>` (checked {credentials.credentials_path()})"
                )
            else:
                print(f"{prefix}: error reading {credentials.credentials_path()}: {credentials_status.detail}")
        if insecure_http_warning is not None:
            print(insecure_http_warning)

    return context.EXIT_OK


# ------------------------------------------------------ propose-mappings


def _configure_propose_mappings(parser):
    _add_project_flag(parser)
    parser.add_argument(
        "--answers",
        metavar="<file.yml>",
        help="read work_items from this answers file instead of ccpr.config.yml (it wins over an existing config)",
    )


def _run_propose_mappings(args):
    """Print a type/state/priority mapping proposal from the configured
    tracker. Reads `work_items.youtrack` from the validated config, or from
    the answers file with `--answers`, and resolves the token and host by
    instance through `ccpr.credentials`; neither comes from an argument.
    """
    prog = "ccpr config propose-mappings"
    project_root = gitops.project_root(args.project)
    if args.answers is not None:
        answers, failure = _load_answers(prog, args.answers, outcome="nothing done")
        if failure is not None:
            return failure
        work_items = answers.work_items
    else:
        loaded = load_config(project_root)
        if loaded.path is None:
            context.print_error(
                prog, f"no {CONFIG_FILENAME} at {project_root / CONFIG_FILENAME} -- run `ccpr config write` first"
            )
            return context.EXIT_ENGINE_ERROR
        failure = _config_load_failure(prog, loaded)
        if failure is not None:
            return failure
        work_items = loaded.config.work_items
    provider = provider_class(work_items)

    # The binding, before anything is sent: which secret goes to which host.
    # Never the value; a missing entry is reported by the request itself.
    status = provider.credentials_status(project_root, work_items)
    if status is not None and status.kind == "error":
        context.print_error(prog, status.detail)
        return context.EXIT_ENGINE_ERROR
    if status is not None and status.kind == "found":
        binding = f"using {status.detail} for {status.label}"
        print(f"{prog}: {sanitize_for_terminal(binding)}", file=sys.stderr)

    try:
        proposal = provider.propose_mappings(project_root, work_items)
    except WorkItemValidationError as exc:
        context.print_error(prog, str(exc))
        return context.EXIT_ENGINE_ERROR
    unmatched = proposal.pop("unmatched")
    defaults = proposal.pop("defaults")
    print(
        "# proposal: a ccpr value matches a tracker value of the same name, ignoring case, hyphen, space and "
        "underscore (ASCII names), then gets the default values the tracker has; a ccpr value with no match is left out"
    )
    print(sanitize_for_terminal(yaml.safe_dump(proposal, sort_keys=False), multiline=True), end="")
    # Comments, so pasting the output into an answers file can never ingest them.
    guesses = [
        f"{map_name}.{value} = {', '.join(names)}"
        for map_name, entries in defaults.items()
        for value, names in entries.items()
    ]
    if guesses:
        print(sanitize_for_terminal(f"# default guesses, check them: {'; '.join(guesses)}"))
    for map_name, names in unmatched.items():
        if names:
            print(sanitize_for_terminal(f"# tracker values not placed in {map_name}: {', '.join(names)}"))
    unplaced = sum(len(names) for names in unmatched.values())
    if unplaced:
        noun = "tracker value is" if unplaced == 1 else "tracker values are"
        warning = (
            f"{unplaced} {noun} not placed. Every tracker value must be mapped to a ccpr value, "
            "or reading an item that has an unmapped value fails"
        )
        print(f"# warning: {warning}")
        print(f"{prog}: warning: {warning}", file=sys.stderr)
    return context.EXIT_OK


# ----------------------------------------------------------------- write


def _configure_write(parser):
    _add_project_flag(parser)
    parser.add_argument(
        "--answers",
        required=True,
        metavar="<file.yml>",
        help="answers file (ccpr.schema.config.SetupAnswers; complete example in the project-setup `write` step)",
    )
    parser.add_argument("--dry-run", action="store_true", help="show what would change without writing")
    _add_json_flag(parser)


def _load_answers(prog, answers_arg, *, outcome="nothing written"):
    """`(answers, None)` for the answers file `answers_arg`, or `(None, exit
    code)` after printing why it cannot be used (missing: usage error; invalid:
    the issues, then an engine error); `outcome` ends the invalid-answers error.
    """
    if not Path(answers_arg).is_file():
        print(f"{prog}: error: --answers {answers_arg}: no such file", file=sys.stderr)
        return None, context.EXIT_USAGE_ERROR
    answers_result = load_yaml_document(Path(answers_arg), SetupAnswers)
    if not answers_result.ok:
        for issue in answers_result.issues:
            context.print_notice(prog, issue.format())
        print(f"{prog}: error: {answers_arg}: invalid answers -- {outcome}", file=sys.stderr)
        return None, context.EXIT_ENGINE_ERROR
    return answers_result.document, None


def _filing_json_fields(filing):
    """The `credentials_*` fields of a `--json` payload; `filing` is `None` when
    no credentials were given.
    """
    return {
        "credentials_written": filing is not None and filing.written,
        "credentials_path": str(filing.path) if filing is not None else None,
        "credentials_source": filing.source if filing is not None else None,
        "credentials_base_url": filing.base_url if filing is not None else None,
        "credentials_instance": filing.instance if filing is not None else None,
        "credentials_previous_base_url": filing.previous_base_url if filing is not None else None,
        "credentials_login": filing.login if filing is not None else None,
    }


def _print_filing(filing):
    """Printed right after the credentials file is written; with `--dry-run`
    it is printed without writing, so the human reads which secret binds to
    which host before confirming. Never the token value.
    """
    login_part = f" (login {filing.login})" if filing.login else ""
    target = f"{filing.base_url} (instance {filing.instance!r})"
    print(f"binding {filing.source} to {target} in {filing.path}{login_part}")
    if filing.previous_base_url is not None:
        print(f"rebinding: {filing.previous_base_url} -> {filing.base_url}")
    if filing.written:
        print(f"wrote {filing.path}")
    else:
        print(f"dry run -- {filing.path} not written")


def _insecure_http_warning(provider, project_root, work_items, entry, filing, *, dry_run):
    return provider.insecure_http_warning(
        project_root,
        work_items,
        entry=entry if dry_run else None,
        target=filing.path if filing is not None else None,
    )


def _run_write(args):
    project_root = gitops.project_root(args.project)
    answers, failure = _load_answers("ccpr config write", args.answers)
    if failure is not None:
        return failure
    if answers.youtrack_credentials is not None and not provider_class(answers.work_items).takes_credentials:
        print(
            "ccpr config write: error: youtrack_credentials given but work_items.provider is not "
            "'youtrack' -- nothing written",
            file=sys.stderr,
        )
        return context.EXIT_ENGINE_ERROR

    config_path = project_root / CONFIG_FILENAME
    symlink_reason = config_symlink_reason(config_path)
    if symlink_reason is not None:
        print(f"ccpr config write: error: {config_path}: {symlink_reason} -- nothing written", file=sys.stderr)
        return context.EXIT_ENGINE_ERROR
    if os.path.lexists(config_path) and not config_path.is_file():
        print(f"ccpr config write: error: {config_path} is not a regular file -- nothing written", file=sys.stderr)
        return context.EXIT_ENGINE_ERROR

    try:
        existing_config, existing_issues, kept_pin = _load_existing_config_for_carryover(config_path)
    except _PinCannotBeKept as exc:
        refusal = (
            f"{config_path} is invalid and its ccpr_version cannot be kept ({exc}) -- nothing written; "
            "repair the file by hand, or delete it, run ``ccpr config write`` again and have the human "
            "run ``ccpr config pin-version``."
        )
        context.print_error("ccpr config write", refusal)
        return context.EXIT_ENGINE_ERROR
    if existing_issues:
        context.print_notice(
            "ccpr config write", _invalid_existing_config_notice(config_path, existing_issues, kept_pin)
        )

    detected = detect(project_root)
    merged = build_config(detected, answers, existing_config=existing_config)
    if kept_pin is not None:
        merged = dataclasses.replace(merged, ccpr_version=kept_pin)

    uncarried_gaps = {name: gap for name, gap in detected.command_gaps.items() if name not in (merged.commands or {})}

    validation_issues = _validate_merged_config(merged)
    if validation_issues:
        for issue in validation_issues:
            context.print_notice("ccpr config write", f"{config_path}: {issue.field_path}: {issue.reason}")
        print("ccpr config write: error: merged config is invalid -- nothing written", file=sys.stderr)
        return context.EXIT_ENGINE_ERROR

    invalid_packs = invalid_regulatory_packs(data_root(), merged.regulatory, project_root / LOCAL_SOURCE_DIR)
    if invalid_packs:
        details = "; ".join(f"{name}: {reason}" for name, reason in invalid_packs)
        print(
            f"ccpr config write: error: invalid regulatory pack(s) -- {details} -- nothing written",
            file=sys.stderr,
        )
        return context.EXIT_ENGINE_ERROR

    provider = provider_class(merged.work_items)
    try:
        provider.check_credentials_writable(project_root)
    except WorkItemValidationError as exc:
        print(f"ccpr config write: error: {exc} -- nothing written", file=sys.stderr)
        return context.EXIT_ENGINE_ERROR

    new_text = render_config_yaml(merged)
    old_text = config_path.read_text(encoding="utf-8") if config_path.is_file() else ""
    diff_text = _unified_diff(old_text, new_text)

    written = False
    if not args.dry_run:
        write_atomic(config_path, new_text)
        written = True

    # A token source goes to the user-local credentials file, keyed by the
    # merged config's instance name (the entry holds the host).
    filing = None
    if answers.youtrack_credentials is not None:
        try:
            filing = provider.file_credentials(
                project_root, merged.work_items, answers.youtrack_credentials, dry_run=args.dry_run
            )
        except WorkItemError as exc:
            # config_path is already written here; don't claim "nothing written".
            context.print_error("ccpr config write", f"{exc} -- credentials not written")
            return context.EXIT_ENGINE_ERROR
    insecure_http_warning = _insecure_http_warning(
        provider, project_root, merged.work_items, answers.youtrack_credentials, filing, dry_run=args.dry_run
    )

    if args.json:
        payload = {
            "path": str(config_path),
            "config": dump_dataclass(merged, drop_none=True),
            "diff": diff_text,
            "written": written,
            **_filing_json_fields(filing),
        }
        if uncarried_gaps:
            payload["command_gaps"] = uncarried_gaps
        if insecure_http_warning is not None:
            payload["insecure_http_warning"] = insecure_http_warning
        print(json.dumps(payload, indent=2))
    else:
        print(diff_text if diff_text else "no changes")
        if written:
            print(f"wrote {config_path}")
        elif args.dry_run:
            print(f"dry run -- {config_path} not written")
        _print_command_gaps(uncarried_gaps)
        if filing is not None:
            _print_filing(filing)
        if insecure_http_warning is not None:
            print(insecure_http_warning)

    return context.EXIT_OK


# ----------------------------------------------------------- credentials


def _configure_credentials(parser):
    _add_project_flag(parser)
    parser.add_argument(
        "--answers",
        required=True,
        metavar="<file.yml>",
        help="answers file with work_items and youtrack_credentials (the same file `write` takes)",
    )
    parser.add_argument("--dry-run", action="store_true", help="show the binding without writing")
    _add_json_flag(parser)


def _run_credentials(args):
    """File only the answers' `youtrack_credentials` in the user-local
    credentials file, keyed by the answers' instance. Never touches
    `ccpr.config.yml`, never reads or prints a token value.
    """
    prog = "ccpr config credentials"
    project_root = gitops.project_root(args.project)
    answers, failure = _load_answers(prog, args.answers)
    if failure is not None:
        return failure
    provider = provider_class(answers.work_items)
    if not provider.takes_credentials:
        context.print_error(prog, "work_items.provider is not 'youtrack' -- nothing written")
        return context.EXIT_ENGINE_ERROR
    if answers.youtrack_credentials is None:
        context.print_error(prog, "answers have no youtrack_credentials -- nothing written")
        return context.EXIT_ENGINE_ERROR
    try:
        provider.check_credentials_writable(project_root)
    except WorkItemValidationError as exc:
        context.print_error(prog, f"{exc} -- nothing written")
        return context.EXIT_ENGINE_ERROR
    try:
        filing = provider.file_credentials(
            project_root, answers.work_items, answers.youtrack_credentials, dry_run=args.dry_run
        )
    except WorkItemError as exc:
        context.print_error(prog, f"{exc} -- credentials not written")
        return context.EXIT_ENGINE_ERROR
    insecure_http_warning = _insecure_http_warning(
        provider, project_root, answers.work_items, answers.youtrack_credentials, filing, dry_run=args.dry_run
    )
    if args.json:
        payload = _filing_json_fields(filing)
        if insecure_http_warning is not None:
            payload["insecure_http_warning"] = insecure_http_warning
        print(json.dumps(payload, indent=2))
    else:
        _print_filing(filing)
        if insecure_http_warning is not None:
            print(insecure_http_warning)
    return context.EXIT_OK


# ----------------------------------------------------------- pin-version


def _configure_pin_version(parser):
    _add_project_flag(parser)
    parser.add_argument(
        "version",
        nargs="?",
        metavar="<version>",
        help="the version to expect (default: the installed ccpr version)",
    )


def _version_to_pin(requested):
    """The version `pin-version` writes, or the refusal message when there is none."""
    if requested is None:
        installed = versioning.installed_version()
        if installed == versioning.UNKNOWN_VERSION:
            return None, (
                f"the installed ccpr version is {installed} (no ccpr distribution found), "
                f"so a version must be passed: `{versioning.PIN_VERSION_COMMAND} <version>`"
            )
        return installed, None
    if requested == versioning.UNKNOWN_VERSION:
        return None, (
            f"{requested} is not a version that can be pinned (it means no ccpr distribution was found); "
            f"run `{versioning.PIN_VERSION_COMMAND} <version>`"
        )
    if versioning.invalid_version_reason(requested):
        return None, (
            f"not a valid version: {requested} (a valid one looks like 0.4.0); "
            f"run `{versioning.PIN_VERSION_COMMAND} <version>`"
        )
    return versioning.normalised(requested), None


def _run_pin_version(args):
    prog = "ccpr config pin-version"
    version, refusal = _version_to_pin(args.version)
    if refusal is not None:
        context.print_error(prog, refusal)
        return context.EXIT_ENGINE_ERROR

    project_root = gitops.project_root(args.project)
    loaded = load_config(project_root)
    if loaded.path is None:
        context.print_error(
            prog, f"no {CONFIG_FILENAME} at {project_root / CONFIG_FILENAME} -- run `ccpr config write` first"
        )
        return context.EXIT_ENGINE_ERROR
    failure = _config_load_failure(prog, loaded)
    if failure is not None:
        return failure

    write_atomic(loaded.path, render_config_yaml(dataclasses.replace(loaded.config, ccpr_version=version)))
    print(f"pinned ccpr_version {version} in {loaded.path}")
    return context.EXIT_OK


# ------------------------------------------------------ permission-mode

PERMISSION_MODES = ("acceptEdits", "auto")


def _configure_permission_mode(parser):
    _add_project_flag(parser)
    parser.add_argument(
        "mode",
        choices=PERMISSION_MODES,
        metavar="<" + "|".join(PERMISSION_MODES) + ">",
        help="the permission mode for this project, for you only",
    )


def _run_permission_mode(args):
    prog = "ccpr config permission-mode"
    project_root = gitops.project_root(args.project)
    try:
        previous = settings.set_default_mode(project_root, args.mode)
    except settings.InvalidSettingsError as exc:
        context.print_error(prog, sanitize_for_terminal(str(exc)))
        return context.EXIT_ENGINE_ERROR

    path = project_root / ".claude" / "settings.local.json"
    replaced = f" (was {sanitize_for_terminal(str(previous))})" if previous is not None else ""
    print(f"set permissions.defaultMode {args.mode}{replaced} in {path}")
    return context.EXIT_OK


class _PinCannotBeKept(Exception):
    """The `ccpr_version` of an invalid existing config is unreadable or invalid."""


def _load_existing_config_for_carryover(config_path):
    """`(config, issues, kept_pin)`: the existing `ccpr.config.yml`, the base
    `build_config()` applies the answers onto, or `(None, [], None)` if absent.
    `_run_write` refuses a symlink or a path that exists but is not a regular
    file before calling this, so here `not is_file()` means the file is absent.
    If it fails validation nothing is carried over from it except a valid
    `ccpr_version`: `(None, issues, pin)`, `pin` being `None` when the file
    sets none. Raises `_PinCannotBeKept` when the file is not readable YAML or
    its `ccpr_version` is present but invalid.
    """
    if not config_path.is_file():
        return None, [], None
    result = load_yaml_document(config_path, ProjectConfig)
    if result.ok:
        return result.document, [], None
    return None, result.issues, _read_pin_of_invalid_config(config_path)


def _not_valid_yaml(exc):
    lines = str(exc).splitlines()
    return f"not valid YAML: {lines[0] if lines else type(exc).__name__}"


def _read_pin_of_invalid_config(config_path):
    try:
        data = safe_load_yaml(read_text_no_follow(config_path))
    except DocumentReadError as exc:
        raise _PinCannotBeKept(str(exc)) from exc
    except YamlParseError as exc:
        raise _PinCannotBeKept(_not_valid_yaml(exc)) from exc
    pin = data.get("ccpr_version") if isinstance(data, dict) else None
    if pin is None:
        return None
    if not isinstance(pin, str):
        raise _PinCannotBeKept(f"ccpr_version must be a string, got {type(pin).__name__}")
    reason = versioning.invalid_version_reason(pin)
    if reason is not None:
        raise _PinCannotBeKept(f"ccpr_version {reason}")
    return pin


_MAX_NOTICE_ISSUES = 3


def _invalid_existing_config_notice(config_path, issues, kept_pin=None):
    shown = "; ".join(f"{issue.field}: {issue.reason}" for issue in issues[:_MAX_NOTICE_ISSUES])
    more = f" (+{len(issues) - _MAX_NOTICE_ISSUES} more)" if len(issues) > _MAX_NOTICE_ISSUES else ""
    except_pin = f" except ccpr_version {kept_pin}" if kept_pin is not None else ""
    return f"{config_path} is invalid, so nothing is carried over from it{except_pin}: {shown}{more}"


def build_config(detected, answers, *, existing_config=None):
    """Apply `SetupAnswers` onto the existing config (a reconfigure) or, for a
    brand new one, onto `version` 1 plus a fresh `detect()` suggestion for
    `commands`.

    Carry-over is the default by construction: only fields the answers
    actually give are replaced, so a config field the answers don't mention
    (or that was added to the schema later) survives. An explicit empty
    list/dict clears a field (rendered absent, not `[]`/`{}`).
    """
    base = existing_config or ProjectConfig(
        version=1,
        work_items=answers.work_items,
        companion_level=answers.companion_level,
        commands=detected.suggested_commands or None,
    )
    given = {
        f.name: getattr(answers, f.name) or None
        for f in dataclasses.fields(ProjectConfig)
        if getattr(answers, f.name, None) is not None
    }
    return dataclasses.replace(base, **given, project=_merge_project(detected, answers, base.project))


def _merge_project(detected, answers, existing_project):
    """`project.type` can't be detected, so an omitted `project_type` carries the
    existing `type` (and `key`) over. `git_host` prefers: explicit answer,
    non-`unknown` detection (more likely accurate than a stale value), existing
    value. No project block at all unless the answers or an existing config
    name one. A project block without a type is left for validation to
    reject rather than silently dropped.
    """
    answered = {"type": answers.project_type, "git_host": answers.git_host, "key": answers.project_key}
    if existing_project is None and not any(answered.values()):
        return None

    project = existing_project or ProjectMeta(type=None, git_host="unknown")
    if not answered["git_host"] and detected.git_host != "unknown":
        answered["git_host"] = detected.git_host
    return dataclasses.replace(project, **{field: value for field, value in answered.items() if value})


def _validate_merged_config(config):
    """Re-run the merged config through the generic loader: constructing
    `ProjectConfig` directly bypasses its `validate()`.
    """
    _, issues = load_dataclass(dump_dataclass(config, drop_none=True), ProjectConfig)
    return issues


def invalid_regulatory_packs(data_root, regulatory, custom_root=None):
    """`[(pack_name, reason), ...]` for each `regulatory` entry that
    `ccpr.engine.gate.load_regulatory_pack()` can't resolve, among the shipped
    packs and those in `custom_root/regulatory/`.

    Reuses that function (not a file-exists check) so `write` never accepts a
    pack the gate would later reject on name, presence or parse.
    """
    if not regulatory:
        return []
    invalid = []
    for name in regulatory:
        try:
            gate.load_regulatory_pack(data_root, name, custom_root)
        except gate.UnknownRegulatoryPackError as exc:
            invalid.append((name, str(exc)))
    return invalid


def render_config_yaml(config):
    data = dump_dataclass(config, drop_none=True)
    youtrack = data.get("work_items", {}).get("youtrack")
    # Older loaders reject a key they do not know, so the default stays out.
    if youtrack is not None and youtrack.get("milestone_field") == DEFAULT_MILESTONE_FIELD:
        del youtrack["milestone_field"]
    if data.get("backlog_review") == dataclasses.asdict(BacklogReviewConfig()):
        del data["backlog_review"]
    return yaml.safe_dump(data, sort_keys=False, default_flow_style=False)


def _unified_diff(old_text, new_text):
    lines = difflib.unified_diff(
        old_text.splitlines(keepends=True),
        new_text.splitlines(keepends=True),
        fromfile=f"{CONFIG_FILENAME} (current)",
        tofile=f"{CONFIG_FILENAME} (new)",
    )
    return "".join(lines)


SUBCOMMANDS = (
    context.Subcommand(
        "detect",
        "report what the project looks like (languages, commands, git host), without writing anything",
        _configure_detect,
        _run_detect,
    ),
    context.Subcommand(
        "write",
        "merge the detected facts and an answers file into ccpr.config.yml (shows a diff; --dry-run writes nothing)",
        _configure_write,
        _run_write,
    ),
    context.Subcommand(
        "credentials",
        "file only the answers' youtrack_credentials in your user-local credentials file; writes no ccpr.config.yml",
        _configure_credentials,
        _run_credentials,
    ),
    context.Subcommand("show", "show the ccpr.config.yml on disk", _configure_show, _run_show),
    context.Subcommand(
        "propose-mappings",
        "propose the type/state/priority mapping from the configured tracker",
        _configure_propose_mappings,
        _run_propose_mappings,
    ),
    context.Subcommand(
        "pin-version",
        "set the ccpr version the project expects (default: the installed one); the only way ccpr_version is set",
        _configure_pin_version,
        _run_pin_version,
    ),
    context.Subcommand(
        "permission-mode",
        "set the Claude Code permission mode (acceptEdits or auto) for you only, in .claude/settings.local.json",
        _configure_permission_mode,
        _run_permission_mode,
    ),
)
