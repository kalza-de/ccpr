"""The sprint runner: one fresh, headless `claude` session per item of the sprint.

`ccpr sprint run` takes the next pickable item (`sprintitems`), starts a session
that follows the `unattended` step's file for exactly that item, and looks at the
item afterwards. The session's own work (build, review, accept, ask) is done by
the roles and the `ccpr item` commands; the runner only judges the outcome:

    done                                  next item
    open with a new `## Open Questions` entry   parked, next item
    anything else (crash, timeout, silence)     the runner asks "session ended without
                                                result", which parks the item

Sessions run `--permission-mode acceptEdits` (file edits without a prompt; every
other command still goes through the project's allowlist and the hooks, and a
denied command ends up as a question like any other) with `--add-dir` for the
directory the item worktrees live in and read-only `Read` rules for the source
directories outside the project (where the step documents are). They are bound to the run through the
existing session binding, never through a second mechanism. Nothing runs in
parallel and nothing is retried. Session output goes to a log under the git
common dir (local, never committed), next to a `session.json` marker that exists
while a session runs or until its post-session checks ran; a start that finds
one refuses while the session lives and re-checks its commits otherwise.
"""

import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from ..atomic import write_atomic
from ..errors import EngineError
from ..saferead import UnsafeFileReadError, read_text
from ..schema.workitem import TERMINAL_STATES
from ..text_safety import sanitize_for_terminal
from . import flow, gitops, itemflow, runs, session, sprintitems, stepdocs
from .worktrees import run_branch, run_worktree_path, worktrees_dir

CLAUDE_BIN_ENV = "CCPR_CLAUDE_BIN"  # a test hook: the binary to run instead of `claude`
DEFAULT_TIMEOUT_SECONDS = 3 * 60 * 60
_KILL_GRACE_SECONDS = 5


# The states a runner session moves items through; a tracker that cannot write one of them stops it up front.
RUNNER_STATES = ("open", "in-progress", "resolved", "done")


class RunnerRefusedError(EngineError):
    """The runner may not start: wrong step, unsafe checkout, no `claude`."""


@dataclass
class SprintRunResult:
    done: list = field(default_factory=list)  # item ids
    parked: list = field(default_factory=list)  # (item id, first line of the reason)
    closed: list = field(default_factory=list)  # (item id, what happened) -- ended by the session itself
    stopped: str | None = None  # why the runner stopped before the step was complete
    step_done: bool = False
    interrupted: bool = False
    interrupted_item: str | None = None  # the item whose session was running when the runner was interrupted

    @property
    def ok(self):
        return self.stopped is None and self.step_done


def find_claude(env=None):
    env = os.environ if env is None else env
    override = env.get(CLAUDE_BIN_ENV)
    found = override if override else shutil.which("claude")
    if not found or not os.access(found, os.X_OK):
        raise RunnerRefusedError(
            f"the `claude` binary was not found ({'$' + CLAUDE_BIN_ENV + '=' + override if override else 'not on PATH'}) "
            "-- install Claude Code or fix PATH"
        )
    return found


def check_main_checkout(project_root, expected_branch=None):
    """The same conditions `src/ccpr/data/phases/p5-sprint/build.md` demands before each item:
    on a branch (the integration branch), not an `item/*` one, clean, no git
    operation in progress; with `expected_branch`, also that very branch (a
    session must leave the checkout on the branch the runner started on).
    Raises `RunnerRefusedError` (or the git error); returns the branch name.
    """
    gitops.ensure_git_idle(project_root)
    gitops.ensure_not_on_item_branch(project_root)
    branch = gitops.current_branch(project_root)
    if branch is None:
        raise RunnerRefusedError("the main checkout is on a detached HEAD, not on its integration branch")
    if expected_branch is not None and branch != expected_branch:
        raise RunnerRefusedError(f"the main checkout is on {branch!r}, the runner started on {expected_branch!r}")
    if gitops.has_uncommitted_changes(project_root):
        raise RunnerRefusedError("the main checkout has uncommitted changes -- commit or stash them first")
    return branch


@dataclass(frozen=True)
class SprintWorktree:
    """A sprint that lives in its own worktree: where it is checked out and the branch it must stay on."""

    path: str
    branch: str


def check_sprint_worktree(sprint_worktree):
    """The sprint worktree is where a session leaves it: present, no git operation in progress, on the sprint
    branch, clean (the agents' memory aside). Raises `RunnerRefusedError`, each message naming the sprint worktree.
    """
    path, branch = sprint_worktree.path, sprint_worktree.branch
    if not os.path.isdir(path):
        raise RunnerRefusedError(f"the sprint worktree {path} does not exist -- a human must restore it")
    try:
        gitops.ensure_git_idle(path)
    except EngineError as exc:
        raise RunnerRefusedError(f"the sprint worktree {path}: {exc}") from exc
    current = gitops.current_branch(path)
    if current is None:
        raise RunnerRefusedError(
            f"the sprint worktree {path} is on a detached HEAD, not on the sprint branch {branch!r}"
        )
    if current != branch:
        raise RunnerRefusedError(f"the sprint worktree {path} is on {current!r}, not on the sprint branch {branch!r}")
    if gitops.has_uncommitted_changes(path):
        raise RunnerRefusedError(f"the sprint worktree {path} has uncommitted changes -- commit or stash them first")


def check_checkouts(project_root, main_branch, sprint_worktree=None):
    """The main checkout as `check_main_checkout` wants it (on `main_branch`) and, for a sprint in its own
    worktree, the sprint worktree as `check_sprint_worktree` wants it. Returns the main checkout's branch.
    """
    branch = check_main_checkout(project_root, main_branch)
    if sprint_worktree is not None:
        check_sprint_worktree(sprint_worktree)
    return branch


# What only a human changes (ADR 0001): a commit that is not the engine's own must not touch it.
_PROTECTED_PREFIXES = (".ccpr-state/", ".claude/", ".ccpr-local/")
_PROTECTED_FILES = ("ccpr.config.yml",)
_ENGINE_COMMIT_PREFIX = "chore(ccpr):"


def is_protected_path(path):
    """Whether only a human changes `path` (see `protected_path_changes`)."""
    return (path in _PROTECTED_FILES or path.startswith(_PROTECTED_PREFIXES)) and not path.startswith(
        f"{gitops.AGENT_MEMORY_DIR}/"
    )


def protected_path_changes(project_root, base, head="HEAD", *, skip_engine_commits=True):
    """`[(sha, path)]` of protected paths (`.ccpr-state/`, `.claude/`, `.ccpr-local/`,
    `ccpr.config.yml`; not the agents' memory under
    `.claude/agent-memory/`) changed in `base..head` by any commit, merged-in ones included. An engine
    commit (`chore(ccpr): ...`) is skipped unless `skip_engine_commits` is false, which is for a range
    the engine never commits in.
    """
    found = []
    for sha, subject, paths in gitops.commit_paths_in_range(project_root, base, head):
        if skip_engine_commits and subject.startswith(_ENGINE_COMMIT_PREFIX):
            continue
        found.extend((sha, path) for path in paths if is_protected_path(path))
    return found


def merged_with_own_commits(project_root, item_id, base=None):
    """Whether the work of `item/<id>` landed in the checkout at `project_root` (the sprint worktree for a
    sprint in its own worktree): its merge commit (named `(<id>)`, as build.md writes it) is in the history
    (`base..HEAD` with `base`, else all of it) and, if the branch still exists, it is merged into HEAD. A
    branch that merely points at an integration commit (a fresh one, no commits of its own) is an
    ancestor of HEAD too, so ancestry alone proves nothing.
    """
    branch = f"{gitops.ITEM_BRANCH_PREFIX}{item_id}"
    if gitops.branch_exists(project_root, branch) and not gitops.is_ancestor(
        project_root, f"refs/heads/{branch}", "HEAD"
    ):
        return False
    return any(f"({item_id})" in subject for subject in gitops.merge_subjects(project_root, base, "HEAD"))


def done_is_merged(project_root, item_id, base):
    """Whether an item that reads `done` went through the build flow: its merge
    commit is in `base..HEAD` (and the branch, if it still exists, is merged).
    """
    return merged_with_own_commits(project_root, item_id, base)


def unattended_step(resolution, project_root, run_id):
    """`(run_state, StepInfo)` of the run's current unattended step; refuses when
    the run is not open or its current step does not declare `unattended: true`.
    """
    run_state = runs.load_run(project_root, run_id)
    if run_state.status != "open":
        raise runs.RunNotOpenError(f"run {run_id!r} is {run_state.status!r}, not open")
    resolved = resolution.recipe(run_state.recipe)
    if resolved is None:
        raise runs.RecipeNotFoundError(f"unknown recipe {run_state.recipe!r} for run {run_id!r}")
    action = flow.next_action(resolved, run_state)
    infos = stepdocs.current_steps(resolved, action, project_root)
    unattended = [info for info in infos if info.unattended]
    if not unattended:
        names = ", ".join(info.id for info in infos) or f"none (next action: {type(action).__name__})"
        raise RunnerRefusedError(
            f"run {run_id!r} is not at a step that declares `unattended: true` (current step: {names}) -- "
            "`ccpr sprint run` only runs such a step"
        )
    return run_state, unattended[0]


# Exactly the command forms `src/ccpr/data/phases/p5-sprint/build.md` uses, no wider (a test derives the
# commands from build.md and checks every one is covered, that every rule is used by one, and that push,
# reset, clean, config, `branch -D` and `worktree prune` are not allowed). Every git rule names an exact
# directory, `git -C <path> <subcommand>`, never a `*` before the subcommand: Claude Code's `*` spans several
# words, so `git -C * status` would also match `git -C <dir> -c <option> status` and `git -C <dir> push
# status ...`. A bare `git ...` follows the session's working directory, which `cd <worktree> && <tests>`
# moves, so no bare git rule exists.
_WORKTREE_GIT = ("status", "add", "commit", "diff", "log")
# The sprint worktree (`sprint/<name>`) takes what merges an item into the sprint and cleans up after it.
_SPRINT_WORKTREE_GIT = (
    "status",
    "diff",
    "log",
    "merge",
    "branch --merged",
    "branch --show-current",
    "branch -d",
)
# The main checkout stays on the base branch: the sprint document is committed there and an item's worktree
# is removed from there.
_PROJECT_GIT = ("status", "add", "commit", "branch --show-current", "worktree remove")
_CLOSING_PROJECT_GIT = ("status", "log", "diff")


def item_worktree(project_root, item_id):
    """The path of an item's worktree, the one `ccpr sprint worktree` creates (see `worktrees_dir`)."""
    return str(worktrees_dir(project_root) / item_id)


def _path_forms(path):
    """The path as given (made absolute) and, when it differs, its `os.path.realpath`."""
    plain = os.path.abspath(path)
    return list(dict.fromkeys((plain, os.path.realpath(plain))))


def _spellings(path):
    """How a session may write `path` after `git -C`: as is and, when the shell would quote it, also in
    double quotes (unless it holds `"`, `$`, a backtick or a backslash) and in single quotes (unless it
    holds `'`).
    """
    spellings = [path]
    if shlex.quote(path) != path:
        if not any(char in path for char in '"$`\\'):
            spellings.append(f'"{path}"')
        if "'" not in path:
            spellings.append(f"'{path}'")
    return spellings


def _git_rules(path, subcommands):
    return [
        f"Bash(git -C {spelling} {sub}{suffix})"
        for form in _path_forms(path)
        for spelling in _spellings(form)
        for sub in subcommands
        for suffix in ("", " *")
    ]


def allowed_tools(project_root, worktree=None, test_command=None, sprint_worktree=None):
    """The `--allowedTools` rules of a runner session, and nothing the session
    could not do without: a headless `claude -p` cannot ask, so a Bash command no
    rule allows is denied (and becomes a question in the ticket). Scoped to the
    sessions the runner starts; no project setting changes. Each command is
    allowed bare and with arguments.

    An item session (`worktree` given) gets `ccpr`, `git -C <worktree>` for
    `status`, `add`, `commit`, `diff` and `log`, `git -C <sprint worktree>` for the merge of an item into the
    sprint branch and what follows (`merge`, `branch --merged|--show-current|-d`, `status`, `diff`, `log`),
    `git -C <project root>` for the rest of the main checkout steps of build.md, `cd` and the test command (run as
    `cd <worktree> && <commands.tests>`). A run without a sprint worktree (its sprint branch is checked out in
    the main checkout) has `sprint_worktree` left out, which is the project root. The closing session (no
    `worktree`) gets `ccpr` and `git -C <project root> status|log|diff` only.

    Each path gets a rule as given and, when it differs, for its realpath (a path
    may be reached through a symlink, as `/tmp` on macOS). A path the shell would quote (one with a space, for
    example) also gets its rules with the path in double and in single quotes; a
    path holding `"`, `$`, a backtick or a backslash gets no double-quoted form,
    one holding `'` no single-quoted form. Apart from those quoted forms the paths
    are put into the rules verbatim: a path with glob characters (`*`, `?`, `[`), a
    comma or a parenthesis is not escaped (Claude Code documents no escape
    syntax), so such a path may leave the rules not matching and the session parked.
    """
    rules = ["Bash(ccpr)", "Bash(ccpr *)"]
    if worktree is None:
        return rules + _git_rules(project_root, _CLOSING_PROJECT_GIT)
    rules += _git_rules(worktree, _WORKTREE_GIT)
    rules += _git_rules(sprint_worktree or project_root, _SPRINT_WORKTREE_GIT)
    rules += _git_rules(project_root, _PROJECT_GIT)
    commands = ["cd"]
    if test_command and test_command.strip():
        commands.append(test_command.strip())
    rules += [rule for command in commands for rule in (f"Bash({command})", f"Bash({command} *)")]
    return list(dict.fromkeys(rules))


def source_read_rules(resolution, project_root):
    """Read-only `--allowedTools` rules for the source directories outside the project.

    Step documents come from the ccpr data root and the recipe sources; outside the
    project a headless session may not read them unasked. A `Read` rule grants reading
    only, unlike `--add-dir`, which would make the directory editable under `acceptEdits`.
    The rule path starts with `/` after `Read(/`, which Claude Code reads as absolute.
    Reading through a symlink needs a rule for the link path and one for its target, so
    a source gets its resolved path (when it lies outside the project) and, when it
    differs, the path as written into the prompts (symlinks kept). That link path gets a
    rule when it lies outside the project or when its target does, so a link inside the
    project that points outside is covered too; a link that stays inside gets none.
    The paths are put into the rules verbatim: a path with glob
    characters (`*`, `?`, `[`), a comma or a parenthesis is not escaped (Claude Code
    documents no escape syntax), so such an install path may leave the rule not matching
    and the session parked.
    """
    real_root = os.path.realpath(project_root)
    plain_root = os.path.abspath(project_root)
    rules = []
    for source in resolution.sources:
        resolved = os.path.realpath(source.root)
        plain = os.path.abspath(source.root)
        target_outside = not _is_inside(resolved, real_root)
        candidates = []
        if target_outside:
            candidates.append(resolved)
        if plain != resolved and (target_outside or not _is_inside(plain, plain_root)):
            candidates.append(plain)
        for path in candidates:
            rule = f"Read(/{path}/**)"
            if rule not in rules:
                rules.append(rule)
    return rules


def _is_inside(path, root):
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _log_dir(project_root, run_id):
    return gitops.common_dir(project_root) / "ccpr" / "runner" / run_id


MARKER_NAME = "session.json"
FINAL_SESSION = "final"  # the marker's `item` for the closing session


def _marker_path(project_root, run_id):
    return _log_dir(project_root, run_id) / MARKER_NAME


def _write_marker(path, pid, item, head_before, start_branch, sprint_head_before=None):
    """Record the session that is about to run: its process group (the leader's
    pid, since the session starts its own), the item (or `FINAL_SESSION`), the
    head it started from, the branch the runner started on and, for a sprint in
    its own worktree, that worktree's head (`sprint_head_before`, left out
    otherwise). The runner removes it once the post-session checks ran; an
    interrupted or killed runner leaves it, and the next start re-checks. A
    marker without `start_branch` was written by an older version and stays valid.
    """
    marker = {"pid": pid, "pgid": pid, "item": item, "head_before": head_before, "start_branch": start_branch}
    if sprint_head_before is not None:
        marker["sprint_head_before"] = sprint_head_before
    write_atomic(path, json.dumps(marker, indent=2) + "\n")


_MARKER_MAX_BYTES = 4096


def _read_marker(path):
    """The marker's fields, `None` if there is no marker; a marker that cannot be
    read or does not have the shape `_write_marker` writes is refused, never ignored.
    """
    try:
        marker = json.loads(read_text(path, _MARKER_MAX_BYTES))
    except UnsafeFileReadError as exc:
        if exc.missing:
            return None
        problem = str(exc)
    except ValueError as exc:
        problem = f"not valid JSON: {exc}"
    else:
        problem = _marker_problem(marker)
        if problem is None:
            return marker
    raise RunnerRefusedError(
        f"the session marker {path} is unreadable or malformed ({problem}) -- look at it, remove it only if no "
        "session of this run is running, then start again"
    )


def _marker_problem(marker):
    if not isinstance(marker, dict):
        return "not an object"
    for name in ("pid", "pgid"):
        value = marker.get(name)
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            return f"{name} is not a positive integer"
    for name in ("item", "head_before"):
        if not isinstance(marker.get(name), str) or not marker[name]:
            return f"{name} is not a non-empty string"
    for name in ("start_branch", "sprint_head_before"):
        if name in marker and (not isinstance(marker[name], str) or not marker[name]):
            return f"{name} is not a non-empty string"
    return None


def _group_alive(pgid):
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def refuse_if_session_alive(marker_path):
    """Refuses a start while the session a previous runner recorded still runs.
    Returns the marker's fields when it exists and its group is gone, else `None`.
    """
    marker = _read_marker(marker_path)
    if marker is None:
        return None
    if _group_alive(marker["pgid"]):
        raise RunnerRefusedError(
            f"a session of this run is still running (pid {marker['pid']}, item {marker['item']}); "
            f"wait for it or stop it, then start again -- marker: {marker_path}"
        )
    return marker


def _protected_paths(changed):
    return ", ".join(sorted({path for _sha, path in changed}))


def unsafe_since(project_root, start_branch, head_before, sprint_worktree=None, sprint_head_before=None):
    """Why the commits since `head_before` or the checkout cannot be accepted
    (the checkout must be as the runner left it, no non-engine commit may have
    touched what only a human changes), or `None`. The same conditions after a
    session and when a start finds the marker of an unchecked one. For a sprint
    in its own worktree the same holds for that worktree and the commits since
    `sprint_head_before`; the engine commits only on the main checkout's branch, so
    no commit on the sprint branch is skipped as the engine's own.
    """
    try:
        check_checkouts(project_root, start_branch, sprint_worktree)
    except EngineError as exc:
        return str(exc)
    changed = protected_path_changes(project_root, head_before)
    if changed:
        return f"a session changed protected paths ({_protected_paths(changed)}); a human must look"
    if sprint_worktree is not None:
        changed = protected_path_changes(sprint_worktree.path, sprint_head_before, skip_engine_commits=False)
        if changed:
            return (
                f"a session changed protected paths in the sprint worktree ({_protected_paths(changed)}); "
                "a human must look"
            )
    return None


def unmerged_done_reason(item_id, merge_branch):
    return (
        f"{item_id} is done but item/{item_id} is not merged into {merge_branch!r} -- "
        "something set it done without the build flow; a human must look"
    )


def recheck_unclean_end(project_root, marker, marker_path, start_branch, sprint, provider, say, sprint_worktree=None):
    """A marker whose session is gone means the previous runner ended before its
    post-session checks: run them now over `head_before..HEAD`, with the checkout
    required to be on the marker's `start_branch` (the current branch for a marker
    of an older version, which has none). For a sprint in its own worktree
    (`sprint_worktree`) the marker must carry `sprint_head_before` -- no release wrote a marker of that layout
    without it -- and the sprint worktree is checked over `sprint_head_before..HEAD` too. Clean: remove the marker
    and go on. Not clean, or the marker's item cannot be read:
    `RunnerRefusedError`, the marker stays. As after a live session, an item that
    left `sprint` is not held to the done-means-merged check.
    """
    head_before, item = marker["head_before"], marker["item"]
    sprint_head_before = marker.get("sprint_head_before")
    if sprint_worktree is not None and sprint_head_before is None:
        raise RunnerRefusedError(
            f"a previous session ended uncleanly and its marker {marker_path} has no sprint_head_before, which a "
            "sprint in its own worktree needs for the re-check -- look at the sprint worktree, then remove the "
            "marker by hand"
        )
    # The branch the interrupted runner started on; an older marker has none, the current branch stands in.
    recorded_branch = marker.get("start_branch", start_branch)
    reason = unsafe_since(project_root, recorded_branch, head_before, sprint_worktree, sprint_head_before)
    if reason is None and item != FINAL_SESSION:
        try:
            current = provider.get_item(item)
        except EngineError as exc:
            raise RunnerRefusedError(
                f"a previous session ended uncleanly and item {item} could not be read for the re-check: {exc}; "
                f"marker: {marker_path}"
            ) from exc
        if current.fields.sprint == sprint and current.fields.state == "done":
            if sprint_worktree is None:
                merged = done_is_merged(project_root, item, head_before)
            else:
                merged = done_is_merged(sprint_worktree.path, item, sprint_head_before)
            if not merged:
                reason = unmerged_done_reason(item, start_branch if sprint_worktree is None else sprint_worktree.branch)
    if reason is not None:
        raise RunnerRefusedError(
            f"a previous session ended uncleanly and its re-check failed: {reason}; marker: {marker_path}"
        )
    marker_path.unlink(missing_ok=True)
    sprint_range = "" if sprint_worktree is None else f" (sprint worktree {sprint_head_before[:7]}..HEAD)"
    say(f"a previous session ended uncleanly; re-checked {head_before[:7]}..HEAD: clean{sprint_range}")


def _first_line(entry):
    return entry.split("\n", 1)[0]


LAST_OUTPUT_CHARS = 300


def _local_path_replacements(project_root):
    """(absolute path, placeholder) pairs, longest location first, each in its plain and its resolved form."""
    places = [
        (worktrees_dir(project_root), "<worktrees>"),
        (Path(project_root), "<project>"),
        (Path.home(), "~"),
    ]
    pairs = []
    for place, placeholder in places:
        for form in dict.fromkeys((str(place), os.path.realpath(place))):
            pairs.append((form, placeholder))
    return pairs


def _last_output_note(log_path, project_root):
    """`; last output: "<text>"` for the park text: the end of the session log (its final message) with the
    worktrees directory, the project root and the home directory replaced by `<worktrees>`, `<project>` and
    `~`, whitespace collapsed, made safe for a terminal and cut to the last `LAST_OUTPUT_CHARS` characters.
    Empty when the log is empty or unreadable.
    """
    try:
        raw = log_path.read_bytes()
    except OSError:
        return ""
    text = raw.decode("utf-8", errors="replace")
    for path, placeholder in _local_path_replacements(project_root):
        text = text.replace(path, placeholder)
    text = sanitize_for_terminal(" ".join(text.split()))
    if not text:
        return ""
    if len(text) > LAST_OUTPUT_CHARS:
        text = "…" + text[-LAST_OUTPUT_CHARS:]
    return f'; last output: "{text}"'


def _branch_note(project_root, item_id, start_branch):
    """Whether the item's branch landed in `start_branch` (the sprint branch for a sprint in its own worktree,
    where `project_root` is the sprint worktree: `item/<id>` is a shared ref, but the merge is looked up in the
    checkout it landed in), for the park text: a human reading a parked ticket needs to know if the work is
    already merged.
    """
    branch = f"{gitops.ITEM_BRANCH_PREFIX}{item_id}"
    if not gitops.branch_exists(project_root, branch):
        if merged_with_own_commits(project_root, item_id):
            return f"branch {branch} was merged into {start_branch} and deleted"
        return f"branch {branch} does not exist"
    if not gitops.is_ancestor(project_root, f"refs/heads/{branch}", "HEAD"):
        return f"branch {branch} is not merged"
    if merged_with_own_commits(project_root, item_id):
        return f"branch {branch} is merged into {start_branch}"
    return f"branch {branch} exists with no commits of its own"


def _item_prompt(run_id, info, item_id, project_root, sprint_worktree=None):
    prompt = (
        f"Sprint run {run_id}, step {info.id}. Follow the step file {info.document} for exactly one item: {item_id}. "
        "Do that item, record it as the step file says, and stop. Do not look for another item and do not mark the "
        f"step done. The project root is {os.path.abspath(project_root)} and the worktree of the item is "
        f"{item_worktree(project_root, item_id)}; every git command runs as `git -C <that path> ...`, "
        "the project root for the main checkout and the worktree for the item's code."
    )
    if sprint_worktree is not None:
        prompt += (
            f" The sprint worktree is {sprint_worktree.path}, the place where the item is merged into the sprint "
            f"branch {sprint_worktree.branch}; git there runs as `git -C {sprint_worktree.path} ...`."
        )
    return prompt


def _final_prompt(run_id, info, project_root):
    return (
        f"Sprint run {run_id}, step {info.id}. `ccpr sprint next-item` reports nothing pickable. Complete the step as "
        f'the step file {info.document} describes under "Done": record the sprint document sections if no item was '
        f"built and run `ccpr step done {info.id}`. Do not build any item. The project root is "
        f"{os.path.abspath(project_root)}; the only git commands allowed are `git -C {os.path.abspath(project_root)} "
        "status`, `log` and `diff`."
    )


def runner_bin_dir_has_ccpr():
    """Whether a `ccpr` sits beside the interpreter that runs this runner."""
    return (Path(sys.executable).parent / "ccpr").is_file()


def session_env(environ=None):
    """The environment for a session: the runner's own bin directory first on PATH, so hooks and agents
    run the same ccpr install as the runner. `None` (inherit) when no `ccpr` sits beside the interpreter.
    """
    if not runner_bin_dir_has_ccpr():
        return None
    env = dict(os.environ if environ is None else environ)
    bin_dir = str(Path(sys.executable).parent)
    old_path = env.get("PATH")
    env["PATH"] = bin_dir + os.pathsep + old_path if old_path else bin_dir
    return env


def run_session(argv, cwd, log_path, timeout, on_start=None):
    """Run one session to its end; returns its exit code, or `"timeout"` after
    killing it (its whole process group). Output goes to `log_path`, stdin is
    closed. `on_start(pid)` is called once the session runs, before this blocks.
    An interrupt kills the child too, then propagates.
    """
    with open(log_path, "wb") as log:
        process = subprocess.Popen(
            argv,
            cwd=cwd,
            env=session_env(),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            if on_start is not None:
                on_start(process.pid)
            return process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill_group(process)
            return "timeout"
        except BaseException:
            _kill_group(process)
            raise


def _kill_group(process):
    """SIGTERM the session's process group, wait for the leader, then SIGKILL the
    group once more whatever the leader did: a grandchild that ignored SIGTERM
    must not outlive the runner. A second interrupt during the cleanup is held
    back until the group is dead.
    """
    interrupted = False
    try:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(process.pid, sig)
            except ProcessLookupError:
                pass
            deadline = time.monotonic() + (_KILL_GRACE_SECONDS if sig == signal.SIGTERM else 1)
            while process.poll() is None and time.monotonic() < deadline:
                try:
                    time.sleep(0.05)
                except KeyboardInterrupt:
                    interrupted = True
        process.wait()
    finally:
        if interrupted:
            raise KeyboardInterrupt


def _sprint_checkout(project_root, run_state):
    """The sprint worktree of a run whose sprint lives in one, else `None`. Refuses a run that records no
    `sprint_base`: the main checkout has nothing to be checked against.
    """
    if not run_state.sprint_worktree:
        return None
    if not run_state.sprint_base:
        raise RunnerRefusedError(
            f"run {run_state.run!r} has its sprint in a worktree but records no sprint_base -- "
            "the main checkout cannot be checked against its base branch"
        )
    return SprintWorktree(str(run_worktree_path(project_root, run_state.run)), run_branch(run_state))


def run_sprint(
    resolution,
    project_root,
    run_id,
    make_provider,
    *,
    claude_bin,
    timeout,
    say=None,
    run_session=run_session,
    test_command=None,
):
    """Run the sprint's pickable items one by one, then the closing session.

    `make_provider()` returns a work-item provider; it is called afresh before every
    read of the sprint, because a session changes items behind the runner's back and
    a provider may cache its listing (the tracker one does, until its own next write).

    Raises `RunnerRefusedError` before anything starts; afterwards every problem
    ends the loop with `SprintRunResult.stopped` set, never an exception, so the
    caller can still print the summary.
    """
    say = say or (lambda line: print(line, flush=True))
    run_state, info = unattended_step(resolution, project_root, run_id)
    if run_state.sprint is None:
        raise RunnerRefusedError(f"run {run_id!r} has no sprint for this iteration -- run `ccpr sprint start` first")
    sprint = run_state.sprint
    sprint_checkout = _sprint_checkout(project_root, run_state)
    marker_path = _marker_path(project_root, run_id)
    unchecked = refuse_if_session_alive(marker_path)
    provider = make_provider()
    provider.check_states_settable(RUNNER_STATES)
    start_branch = check_main_checkout(project_root)
    if sprint_checkout is not None:
        if start_branch != run_state.sprint_base:
            raise RunnerRefusedError(
                f"the main checkout is on {start_branch!r}, not on the sprint's base branch {run_state.sprint_base!r}"
            )
        check_sprint_worktree(sprint_checkout)
    if unchecked is not None:
        recheck_unclean_end(project_root, unchecked, marker_path, start_branch, sprint, provider, say, sprint_checkout)
    common = gitops.common_dir(project_root)
    sprint_worktree = sprint_checkout.path if sprint_checkout is not None else None
    integration = sprint_worktree or project_root  # where an item is merged into the sprint
    merge_branch = sprint_checkout.branch if sprint_checkout is not None else start_branch
    logs = _log_dir(project_root, run_id)
    logs.mkdir(parents=True, exist_ok=True)
    worktrees = worktrees_dir(project_root)
    worktrees.mkdir(parents=True, exist_ok=True)

    result = SprintRunResult()
    started = set()
    current_item = None

    def start_session(label, prompt, item, head_before, sprint_head_before):
        session_id = str(uuid.uuid4())
        session.bind(project_root, session_id, run_id)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        log_path = logs / f"{stamp}-{label}.log"
        worktree = None if item == FINAL_SESSION else item_worktree(project_root, item)
        argv = [
            claude_bin,
            "-p",
            "--permission-mode",
            "acceptEdits",
            "--allowedTools",
            *allowed_tools(project_root, worktree, test_command, sprint_worktree),
            *source_read_rules(resolution, project_root),
            "--add-dir",
            str(worktrees),
            "--session-id",
            session_id,
            "--",
            prompt,
        ]

        def on_start(pid):
            _write_marker(marker_path, pid, item, head_before, start_branch, sprint_head_before)

        return run_session(argv, project_root, log_path, timeout, on_start=on_start), log_path

    def session_checked():
        marker_path.unlink(missing_ok=True)

    def sprint_head():
        return gitops.rev_parse_head(sprint_worktree) if sprint_worktree is not None else None

    def stop_if_unsafe(log_path, head_before, sprint_head_before):
        """After a session: the checkouts must be as the runner left them, and no
        non-engine commit may have touched what only a human changes. Returns the
        reason to stop, or `None`.
        """
        reason = unsafe_since(project_root, start_branch, head_before, sprint_checkout, sprint_head_before)
        return None if reason is None else f"{reason}; log: {log_path}"

    try:
        while True:
            check_checkouts(project_root, start_branch, sprint_checkout)
            current = runs.load_run(project_root, run_id)
            if current.status != "open":
                result.stopped = f"run {run_id!r} is {current.status!r}, not open"
                return result
            provider = make_provider()
            picked = sprintitems.next_item(provider, sprint)
            if info.id in current.steps_done:
                if picked.item is not None:
                    result.stopped = (
                        f"step {info.id!r} was marked done by a session while {picked.item.fields.id} is still pickable"
                    )
                    return result
                result.step_done = True
                return result
            if picked.item is None:
                break
            item_id = picked.item.fields.id
            if item_id in started:
                result.stopped = f"loop guard: {item_id} was already started in this run"
                return result
            started.add(item_id)
            current_item = item_id
            questions_before = len(itemflow.section_entries(picked.item.body, itemflow.QUESTIONS_HEADING))
            head_before = gitops.rev_parse_head(project_root)
            sprint_head_before = sprint_head()
            integration_head_before = sprint_head_before if sprint_checkout is not None else head_before
            say(f"{item_id}: starting a session")
            code, log_path = start_session(
                item_id,
                _item_prompt(run_id, info, item_id, project_root, sprint_checkout),
                item_id,
                head_before,
                sprint_head_before,
            )
            say(f"{item_id}: session ended (exit {code}); log: {log_path}")

            current_item = None
            unsafe = stop_if_unsafe(log_path, head_before, sprint_head_before)
            if unsafe is not None:
                session_checked()
                result.stopped = unsafe
                return result

            provider = make_provider()
            after = provider.get_item(item_id)
            state = after.fields.state
            done_unmerged = (
                after.fields.sprint == sprint
                and state == "done"
                and not done_is_merged(integration, item_id, integration_head_before)
            )
            session_checked()
            entries = itemflow.section_entries(after.body, itemflow.QUESTIONS_HEADING)
            if after.fields.sprint != sprint:
                result.closed.append((item_id, "left the sprint"))
                say(f"{item_id}: left the sprint")
            elif state == "done":
                if done_unmerged:
                    result.stopped = f"{unmerged_done_reason(item_id, merge_branch)}; log: {log_path}"
                    return result
                result.done.append(item_id)
                say(f"{item_id}: done")
            elif state in TERMINAL_STATES:
                result.closed.append((item_id, f"closed by session: {state}"))
                say(f"{item_id}: closed by session: {state}")
            elif state == "open" and len(entries) > questions_before:
                result.parked.append((item_id, _first_line(entries[-1])))
                say(f"{item_id}: parked with a question")
            else:
                reason = (
                    f"session ended without result (exit {code}, state {state}); "
                    f"{_branch_note(integration, item_id, merge_branch)}{_last_output_note(log_path, project_root)}; "
                    f"log: {log_path.relative_to(common)}"
                )
                try:
                    itemflow.ask(provider, item_id, reason)
                except EngineError as exc:
                    result.stopped = f"could not park {item_id}: {exc}"
                    return result
                result.parked.append((item_id, reason))
                say(f"{item_id}: parked, {reason}")

        say("nothing pickable: starting the closing session")
        head_before = gitops.rev_parse_head(project_root)
        sprint_head_before = sprint_head()
        code, log_path = start_session(
            "final", _final_prompt(run_id, info, project_root), FINAL_SESSION, head_before, sprint_head_before
        )
        say(f"closing session ended (exit {code}); log: {log_path}")
        unsafe = stop_if_unsafe(log_path, head_before, sprint_head_before)
        session_checked()
        if unsafe is not None:
            result.stopped = unsafe
            return result
        result.step_done = info.id in runs.load_run(project_root, run_id).steps_done
        if not result.step_done:
            result.stopped = f"step {info.id!r} is not done after the closing session; log: {log_path}"
    except KeyboardInterrupt:
        result.stopped = "interrupted"
        result.interrupted = True
        result.interrupted_item = current_item
    except Exception as exc:  # noqa: BLE001 -- the summary must always print
        result.stopped = f"{type(exc).__name__}: {exc}"
    return result
