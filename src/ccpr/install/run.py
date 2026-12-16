"""`ccpr init` orchestrator: git setup -> layout -> agent sync ->
settings merge -> self-test.

Technical setup only, deliberately: no project configuration prompts
beyond "may I run `git init`" live here -- that is a separate,
interactive recipe. This must be safe to run non-interactively on
every clone and in CI, and idempotent (a second run changes nothing).

Before anything is written, entries of the submodule installation are
detected (`ccpr.install.legacy`), an existing `ccpr.config.yml` is checked
with `load_config` and the project's own agents with `load_project_agents`;
any finding aborts with exit 1.

Exit codes: 0 = ok, 1 = a setup step, the legacy detection, the config check or the final self-test failed,
2 = usage error (the project root couldn't be determined: no such directory,
no git repository without a `git init` offer, or a submodule / separate git
directory).
"""

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from ccpr.engine import gitops
from ccpr.engine.worktrees import WORKTREES_DIRNAME, legacy_worktrees_dir
from ccpr.install import agents as agents_mod
from ccpr.install.claudedir import verify_claude_dir
from ccpr.install import layout as layout_mod
from ccpr.install import legacy as legacy_mod
from ccpr.legacy_layout import legacy_local_dir_message
from ccpr.install import projectfiles
from ccpr.install import settings as settings_mod
from ccpr.install.self_test import REGISTRY_MISSING_REASON, self_test
from ccpr import saferead
from ccpr.paths import UnsafeStatePathError
from ccpr.readrules import read_rules_for_root
from ccpr.resolver import load_config, load_project_agents
from ccpr.schema.check import CONFIG_FILENAME
from ccpr.schema.document import load_yaml_document
from ccpr.schema.hook_registry import HookRegistry

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_USAGE_ERROR = 2

AUTO_COMPACT_WINDOW = 500000


@dataclass
class InitOutcome:
    """The result of one `run_init()` call."""

    exit_code: int
    project_root: object  # Path | None -- None only for the usage-error case
    messages: list = field(default_factory=list)  # human-readable progress lines
    errors: list = field(default_factory=list)  # human-readable problem descriptions
    self_test_results: list = field(default_factory=list)  # [{"id", "status", "message"}, ...]

    def as_json_dict(self):
        return {
            "ok": self.exit_code == EXIT_OK,
            "exit_code": self.exit_code,
            "project_root": str(self.project_root) if self.project_root is not None else None,
            "messages": self.messages,
            "errors": self.errors,
            "self_test": self.self_test_results,
        }


def run_init(*, data_root, project=None, non_interactive=False, input_fn=input, stdin_isatty=None):
    """Run `ccpr init`, shipping the agents and hook registry found in `data_root`.
    `project` is the start directory of the project-root lookup (default:
    `CLAUDE_PROJECT_DIR`, else the working directory); `input_fn`/`stdin_isatty`
    are test seams for the interactive `git init` prompt.

    Expected failures are typed and become a clean `EXIT_FAILURE`. The outer
    try/except is the backstop for anything else (a `PermissionError`, a
    non-UTF-8 `.gitignore`): a tool meant to run safely in CI must exit with a
    clear message on its own bugs too, not a traceback.
    """
    try:
        return _run_init_steps(
            data_root=data_root,
            project=project,
            non_interactive=non_interactive,
            input_fn=input_fn,
            stdin_isatty=stdin_isatty,
        )
    except Exception as exc:  # noqa: BLE001 -- deliberate catch-all, see docstring above.
        project_root = Path(project) if project is not None else None
        return InitOutcome(
            EXIT_FAILURE,
            project_root,
            errors=[f"unexpected error: {type(exc).__name__}: {exc}"],
        )


CONFIG_NOT_WRITTEN_HINT = (
    "nothing was written except a git init accepted in this run; repair ccpr.config.yml and run ccpr init again"
)


AGENTS_NOT_WRITTEN_HINT = (
    "nothing was written except a git init accepted in this run; repair the files in .ccpr-custom/agents "
    "and run ccpr init again"
)


CLAUDE_DIR_NOT_WRITTEN_HINT = (
    "nothing was written except a git init accepted in this run; replace the link or file by a real directory "
    "and run ccpr init again"
)


def _unreadable_project_file(project_root, messages, exc):
    return InitOutcome(EXIT_FAILURE, project_root, messages=messages, errors=[f"cannot read a project file: {exc}"])


def _config_errors(project_root):
    """One line per issue of an existing `ccpr.config.yml`; an absent config has none."""
    return [f"invalid {CONFIG_FILENAME}: {issue.format()}" for issue in load_config(project_root).issues]


def _project_agent_errors(data_root, project_root):
    """One line per issue of the project's own agents (`.ccpr-custom/agents/`); none without them."""
    _agents, issues = load_project_agents(data_root, project_root)
    return [f"invalid own agent: {issue.format()}" for issue in issues]


def _run_init_steps(*, data_root, project, non_interactive, input_fn, stdin_isatty):
    start = gitops.start_directory(project)
    try:
        project_root = _resolve_root_offering_git_init(start, non_interactive, input_fn, stdin_isatty)
    except gitops.ProjectRootError as exc:
        return InitOutcome(EXIT_USAGE_ERROR, None, errors=[str(exc)])
    except _GitInitDeclined as exc:
        return InitOutcome(EXIT_FAILURE, None, errors=[str(exc)])

    try:
        verify_claude_dir(project_root, agents_mod.DEST_SUBDIR.name)
    except UnsafeStatePathError as exc:
        return InitOutcome(
            EXIT_FAILURE, project_root, errors=[f"unsafe .claude directory: {exc}", CLAUDE_DIR_NOT_WRITTEN_HINT]
        )

    findings = legacy_mod.find_legacy_entries(project_root)
    if findings:
        return InitOutcome(EXIT_FAILURE, project_root, errors=[*findings, legacy_mod.PROCEDURE])

    legacy_message = legacy_local_dir_message(project_root)
    if legacy_message is not None:
        return InitOutcome(EXIT_FAILURE, project_root, errors=[legacy_message])

    config_errors = _config_errors(project_root)
    if config_errors:
        return InitOutcome(EXIT_FAILURE, project_root, errors=[*config_errors, CONFIG_NOT_WRITTEN_HINT])

    agent_errors = _project_agent_errors(data_root, project_root)
    if agent_errors:
        return InitOutcome(EXIT_FAILURE, project_root, errors=[*agent_errors, AGENTS_NOT_WRITTEN_HINT])

    registry, registry_error = _load_registry(data_root)
    if registry_error is not None:
        return InitOutcome(EXIT_FAILURE, project_root, errors=[registry_error])

    messages = []

    try:
        layout_result = layout_mod.ensure_layout(project_root)
    except UnsafeStatePathError as exc:
        return InitOutcome(EXIT_FAILURE, project_root, messages=messages, errors=[f"unsafe state layout: {exc}"])
    messages.append(f"directories: {len(layout_result.created)} created, {len(layout_result.unchanged)} unchanged")
    state_files = [path for path in layout_result.files if path.startswith(".ccpr-state/")]
    try:
        if state_files:
            gitops.commit_changes(project_root, state_files, "chore(ccpr): init state directories")
    except gitops.GitError as exc:
        return InitOutcome(
            EXIT_FAILURE, project_root, messages=messages, errors=[f"could not commit the state directories: {exc}"]
        )

    try:
        replaced_ignores = projectfiles.replace_blanket_claude_ignore(project_root)
    except saferead.UnsafeFileReadError as exc:
        return _unreadable_project_file(project_root, messages, exc)
    messages.extend(
        f"gitignore: replaced the blanket ignore {line} by {projectfiles.TARGETED_IGNORE}" for line in replaced_ignores
    )
    local_settings_tracked = gitops.is_tracked(project_root, projectfiles.TARGETED_IGNORE)
    if not local_settings_tracked and projectfiles.ensure_targeted_ignore(
        project_root, lambda rel: gitops.is_ignored(project_root, rel)
    ):
        messages.append(f"gitignore: added {projectfiles.TARGETED_IGNORE}")
    try:
        union_merge_written = projectfiles.ensure_union_merge_attribute(project_root)
    except saferead.UnsafeFileReadError as exc:
        return _unreadable_project_file(project_root, messages, exc)
    if union_merge_written:
        messages.append(f"{projectfiles.GITATTRIBUTES_FILE}: added {projectfiles.UNION_MERGE_LINE}")

    agent_result = agents_mod.sync_agents(data_root, project_root)
    messages.append(
        "agents: {} created, {} updated, {} unchanged, {} removed".format(
            len(agent_result.created), len(agent_result.updated), len(agent_result.unchanged), len(agent_result.removed)
        )
    )
    messages.extend(
        f"agent copy overwritten: {rel} differed from the installed definition" for rel in agent_result.updated
    )
    if not agent_result.ok:
        errors = [f"conflict: {rel} already exists and is not a previous ccpr copy" for rel in agent_result.conflicts]
        return InitOutcome(EXIT_FAILURE, project_root, messages=messages, errors=errors)

    try:
        settings_result = settings_mod.merge_settings(project_root, registry)
    except settings_mod.InvalidSettingsError as exc:
        return InitOutcome(EXIT_FAILURE, project_root, messages=messages, errors=[str(exc)])

    messages.append(
        "settings.json: {}, {} hook(s) added, {} removed, {} permission rule(s) added".format(
            _settings_state(settings_result),
            len(settings_result.hooks_added),
            len(settings_result.hooks_removed),
            len(settings_result.rules_added),
        )
    )

    if local_settings_tracked:
        messages.append(
            f"settings.local.json: {projectfiles.TARGETED_IGNORE} is tracked by git, so init added no ignore "
            f"line and wrote no path or rule into it -- run `git rm --cached {projectfiles.TARGETED_IGNORE}`, "
            "then `ccpr init` again"
        )
    else:
        legacy_directory = legacy_worktrees_dir(project_root)
        try:
            removed_directories = settings_mod.remove_additional_directories(
                project_root, list(dict.fromkeys([str(legacy_directory), os.path.realpath(legacy_directory)]))
            )
        except settings_mod.InvalidSettingsError as exc:
            return InitOutcome(EXIT_FAILURE, project_root, messages=messages, errors=[str(exc)])
        messages.extend(
            f"settings.local.json: removed {entry} from permissions.additionalDirectories "
            f"(worktrees now live in {WORKTREES_DIRNAME}/ inside the project)"
            for entry in removed_directories
        )
        data_rules = read_rules_for_root(data_root, project_root)
        try:
            rules_added = settings_mod.add_allow_rules(project_root, data_rules)
        except settings_mod.InvalidSettingsError as exc:
            return InitOutcome(EXIT_FAILURE, project_root, messages=messages, errors=[str(exc)])
        for rule in data_rules:
            if rule in rules_added:
                messages.append(f"settings.local.json: added {rule} to permissions.allow")
            else:
                messages.append(f"settings.local.json: {rule} is already in permissions.allow")
        try:
            window_set = settings_mod.set_auto_compact_window(project_root, AUTO_COMPACT_WINDOW)
        except settings_mod.InvalidSettingsError as exc:
            return InitOutcome(EXIT_FAILURE, project_root, messages=messages, errors=[str(exc)])
        if window_set:
            messages.append(f"settings.local.json: set autoCompactWindow to {AUTO_COMPACT_WINDOW}")
        else:
            existing = settings_mod.read_auto_compact_window(project_root)
            messages.append(f"settings.local.json: autoCompactWindow is already set ({existing}), left as it is")

    self_test_results = self_test(project_root, data_root)
    self_test_dicts = [{"id": r.id, "status": r.status, "message": r.message} for r in self_test_results]
    for result in self_test_results:
        if result.status in ("warn", "info"):
            messages.append(f"self-test: {result.status}: {result.message}")

    failures = [r for r in self_test_results if r.status == "fail"]
    if failures:
        return InitOutcome(
            EXIT_FAILURE,
            project_root,
            messages=messages,
            errors=[f"self-test: {r.message}" for r in failures],
            self_test_results=self_test_dicts,
        )

    messages.append("self-test: ok")
    return InitOutcome(EXIT_OK, project_root, messages=messages, self_test_results=self_test_dicts)


def _settings_state(settings_result):
    if settings_result.created_file:
        return "created"
    return "updated" if settings_result.changed else "unchanged"


class _GitInitDeclined(Exception):
    """The human declined `git init`, or it failed; `stderr` is git's full output then."""

    def __init__(self, message, stderr=None):
        super().__init__(message)
        self.stderr = stderr


def _resolve_root_offering_git_init(start, non_interactive, input_fn, stdin_isatty):
    """The project root of `start`. Where `start` is in no git repository, an
    interactive run offers `git init` there (the resolved `start` then becomes
    the root); a non-interactive one raises `NotAGitRepositoryError`.
    Raises `_GitInitDeclined` when the offer is declined or `git init` fails.
    """
    try:
        return gitops.project_root(start)
    except gitops.NotAGitRepositoryError:
        isatty = sys.stdin.isatty() if stdin_isatty is None else stdin_isatty
        if non_interactive or not isatty:
            raise

    resolved = start.resolve()
    answer = input_fn(
        f"{resolved} is not inside a git repository. Run `git init` there and use it as the project root? [y/N] "
    )
    if str(answer).strip().lower() not in ("y", "yes"):
        raise _GitInitDeclined("aborted -- a git repository is required")

    result = gitops.git_init(resolved)
    if result.returncode != 0:
        stderr = result.stderr.strip()
        raise _GitInitDeclined(f"git init failed: {gitops.first_stderr_line(stderr)}", stderr=stderr)
    return gitops.project_root(resolved)


def _load_registry(data_root):
    registry_path = Path(data_root) / "hooks" / "registry.yml"
    if not registry_path.is_file():
        return None, f"{registry_path}: {REGISTRY_MISSING_REASON}"

    result = load_yaml_document(registry_path, HookRegistry)
    if not result.ok:
        return None, f"{registry_path}: failed to load: {[i.format() for i in result.issues]}"
    return result.document, None
