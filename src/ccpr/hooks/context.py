"""Context-building logic for the SessionStart/UserPromptSubmit/SubagentStart hooks.

Not guards: nothing here blocks. The entry points
(`build_session_start_context()`, `build_prompt_status_line()`,
`build_subagent_start_context()`) run inside
`ccpr.hooks.context_harness.run_context_hook()`, which degrades any exception
to a warning line and exit 0; sections also degrade locally so one bad run
does not blank the rest. See docs/adr/0005-team-mcp-guards-and-context-hooks.md.

Prompt-injection surface: a run file is trusted only as read, not as verified
(any agent with file-write access can hand-edit `.ccpr-state/runs/**`), and
shared recipe sources are less trusted than ccpr's own files. So all text
reaching hook output -- run/recipe/phase ids, phase `steps`/`outcomes`,
decision questions, and error messages that can echo file content -- goes
through `_sanitize()`/`_sanitize_id()` (strip control characters, collapse
whitespace, cap length), even where a schema check constrains the field today.
The inbox line shows only the counts from `ccpr.engine.inbox.counts()`,
never an entry's `summary`/`location`. The `UserPromptSubmit` prompt text is
never read, so a prompt is not echoed back into the next turn's context.
"""

import json
import re
from pathlib import Path

from .. import saferead, versioning
from ..engine import bindings, flow, gitops, inbox, runs, session, stepdocs
from ..engine.workitems import provider_class
from ..install.self_test import self_test
from ..resolver import load_config, resolve_project
from ..schema.check import CONFIG_FILENAME
from ..teamdisplay import format_team
from ..text_safety import INVISIBLE_CODEPOINTS
from .context_harness import ContextResult
from ..sessionid import UnsafeSessionId, sanitize_session_id
from .payload import get_agent_type, get_session_id, project_root_from_payload

# Caps on the SessionStart lists; the rest collapses into an "N more" line so
# the injected context cannot grow without bound.
MAX_OPEN_RUNS_SHOWN = 10

# Same cap for the resolvable-recipes list.
MAX_RECIPES_SHOWN = 10
MAX_SELF_TEST_LINES = 5
MAX_INVALID_INBOX_ENTRIES_SHOWN = 5

_SANITIZE_MAX_LENGTH = 80
# `text_safety`'s invisible/control set, minus the whitespace left to the
# collapse below (tab, LF, CR, and the line/paragraph separators).
_LEFT_TO_WHITESPACE_COLLAPSE = frozenset({0x09, 0x0A, 0x0D, 0x2028, 0x2029})
_CONTROL_CHARS_RE = re.compile(
    "[" + "".join(re.escape(chr(cp)) for cp in sorted(INVISIBLE_CODEPOINTS - _LEFT_TO_WHITESPACE_COLLAPSE)) + "]"
)


def _sanitize(text, max_length=_SANITIZE_MAX_LENGTH):
    """Strip control characters, collapse whitespace (newlines included) and
    cap the length (`max_length=None`: no cap). Applied to all free text
    before it reaches hook output.
    """
    if not text:
        return ""
    cleaned = _CONTROL_CHARS_RE.sub("", str(text))
    cleaned = " ".join(cleaned.split())
    if max_length is not None and len(cleaned) > max_length:
        cleaned = cleaned[: max_length - 1].rstrip() + "…"
    return cleaned


# cap for one id-shaped token (a phase/step id, also qualified <phase-id>/<step-id>; an outcome name)
_ID_MAX_LENGTH = 64


def _sanitize_id(text):
    """`_sanitize()` at a tighter cap for one id-shaped token. Phase ids and
    `steps`/`outcomes` entries have no strict schema pattern check
    (schema/phase.py only shapes `<phase-id>/<step-id>` references), so they
    are treated as free text.
    """
    return _sanitize(text, max_length=_ID_MAX_LENGTH)


def _project_root_or_none(payload, env):
    """The project root, or `None` when none can be determined: context hooks
    stay silent about the project then and never block.
    """
    try:
        return project_root_from_payload(payload, env)
    except gitops.ProjectRootError:
        return None


def _degrade(section, exc):
    """One `<section> unavailable: <reason>` line; the message is sanitized
    because it can echo file content.
    """
    return f"{section} unavailable: {_sanitize(str(exc), max_length=120)}"


def summarize_action(action):
    """A short description of what `ccpr.engine.flow` says is due next."""
    if isinstance(action, flow.RunSteps):
        steps = ", ".join(_sanitize_id(step_id) for step_id in action.steps)
        return f"run step(s) {steps} in phase {_sanitize_id(action.phase)}"
    if isinstance(action, flow.RecordOutcome):
        options = "/".join(_sanitize_id(option) for option in action.options)
        return f"record an outcome for phase {_sanitize_id(action.phase)} ({options})"
    if isinstance(action, flow.GateDue):
        return f"gate check due for phase {_sanitize_id(action.phase)}"
    if isinstance(action, flow.DecisionPending):
        return f"decision due: {_sanitize(action.decision.question)}"
    if isinstance(action, flow.DodDue):
        return "definition of done due"
    raise TypeError(f"unknown action type: {type(action).__name__}")


def _next_action_summary(resolution, run_state):
    """`summarize_action()` for `run_state`, or an honest degraded message if it
    cannot be computed (unresolvable recipe, phase or outcome the recipe no
    longer has). Never raises; `flow.next_action()` can raise a plain
    `KeyError`, hence the broad `Exception`.
    """
    resolved = resolution.recipe(run_state.recipe)
    if resolved is None:
        return f"recipe {_sanitize_id(run_state.recipe)!r} is not resolvable"
    try:
        return summarize_action(flow.next_action(resolved, run_state))
    except Exception as exc:
        # str(exc) can embed a hand-edited run file's unbounded field values
        # (IllegalStateError embeds run_state.phase verbatim).
        return f"could not compute the next action: {_sanitize(str(exc), max_length=200)}"


def _run_summary_core(resolution, run_state):
    """`<run id> (<recipe>, <phase> iter <n>): <next action>`, shared by the
    open-runs list and the bound-run line so neither slices the other's output.
    """
    return (
        f"{_sanitize_id(run_state.run)} ({_sanitize_id(run_state.recipe)}, {_sanitize_id(run_state.phase)} "
        f"iter {run_state.iteration}): {_next_action_summary(resolution, run_state)}"
    )


def open_runs_overview(resolution, project_root, *, limit=MAX_OPEN_RUNS_SHOWN):
    """One line per open run, sorted by run id, capped at `limit` with an
    "N more" line.

    A run file that does not load is an issue of the scan and is left out here.
    """
    result = runs.list_open(project_root)
    open_runs = sorted(result.runs, key=lambda r: r.run)

    lines = [f"- {_run_summary_core(resolution, run_state)}" for run_state in open_runs[:limit]]
    overflow = len(open_runs) - limit
    if overflow > 0:
        lines.append(f"- ... {overflow} more open run(s) not shown")
    return lines


def version_warning_line(project_root):
    """One line naming how the installed ccpr relates to the project's `ccpr_version`
    (newer, older, or no pin), or `None` when they are the same. Names versions only,
    never a source or an install command.
    """
    config = load_config(project_root).config
    if config is None:
        return None
    installed = versioning.installed_version()
    expected = config.ccpr_version
    if expected is None:
        return f"ccpr {installed} is installed; {CONFIG_FILENAME} pins no ccpr_version"
    verdict = versioning.classify(installed, expected)
    if verdict == versioning.NEWER:
        return versioning.newer_warning(expected, installed)
    if verdict == versioning.OLDER:
        return versioning.older_refusal(expected, installed)
    return None


def _guarded_version_warning(project_root):
    """`version_warning_line()`, degraded to a line of its own when it raises."""
    try:
        return version_warning_line(project_root)
    except Exception as exc:
        return _degrade("ccpr version", exc)


def available_recipes_overview(resolution, *, limit=MAX_RECIPES_SHOWN):
    """One `<id> -- <summary>` line per resolvable recipe, sorted by id,
    capped at `limit` with an "N more" line. Recipes that failed to resolve
    are not in `resolution.recipes` and simply do not appear.
    """
    recipe_ids = sorted(resolution.recipes)
    lines = [
        f"- {_sanitize_id(recipe_id)} -- {_sanitize(resolution.recipes[recipe_id].recipe.summary)}"
        for recipe_id in recipe_ids[:limit]
    ]
    overflow = len(recipe_ids) - limit
    if overflow > 0:
        lines.append(f"- ... {overflow} more recipe(s) not shown")
    return lines


def _run_load_error_line(run_id, exc):
    """One sanitized line saying why a run file could not be loaded. `run_id` comes from a local session-binding
    file and `exc` can echo file content, so both are sanitized.
    """
    return f"{_sanitize_id(run_id)} could not be loaded ({_sanitize(str(exc), max_length=200)})"


def bound_run_line(resolution, project_root, session_id):
    """The session's bound run rendered like an open-runs entry, or `None` if the
    session is unbound (see `session.bound_open_run()`). Degrades to an
    explanatory line, never raises.
    """
    try:
        run_state = session.bound_open_run(project_root, session_id)
    except runs.RunFileError as exc:
        return f"Current run: {_run_load_error_line(bindings.bound_run(project_root, session_id), exc)}"
    if run_state is None:
        return None
    return f"Current run: {_run_summary_core(resolution, run_state)}"


def inbox_summary_line(project_root):
    """`Inbox: <open> open (<high> high), <new> new since last time`, followed by
    the pending-incoming notice if any, or `None` when there is neither. Counts
    only (see module docstring).
    """
    counts = inbox.counts(project_root)
    parts = []
    if counts["open"]:
        parts.append(f"Inbox: {counts['open']} open ({counts['high']} high), {counts['new']} new since last time")
    if notice := inbox.incoming_notice(counts, limit=MAX_INVALID_INBOX_ENTRIES_SHOWN):
        parts.append(f"Inbox: {notice}")
    if counts.get("unreadable"):
        parts.append(f"inbox unavailable: cannot read {', '.join(counts['unreadable'])} -- repair it")
    if counts.get("invalid"):
        invalid = counts["invalid"]
        listed = inbox.shown_paths(invalid[:MAX_INVALID_INBOX_ENTRIES_SHOWN])
        if len(invalid) > MAX_INVALID_INBOX_ENTRIES_SHOWN:
            listed += f" and {len(invalid) - MAX_INVALID_INBOX_ENTRIES_SHOWN} more"
        parts.append(f"inbox invalid entry: {listed} -- see why with {inbox.CHECK_ENTRIES_COMMAND}")
    return " | ".join(parts) or None


def config_status_line(project_root):
    """`None` if `ccpr.config.yml` exists (a broken one is `ccpr check`'s job),
    else a line offering the project-setup recipe.
    """
    if load_config(project_root).path is not None:
        return None
    return f"No {CONFIG_FILENAME} found -- run the project-setup recipe to configure this project."


def insecure_http_warning_line(project_root):
    """The configured provider's `insecure_http_warning()`, or `None` if it has
    none. Never raises: an unreadable credentials file means no warning. The hard
    gate is `ccpr.credentials.resolve_token()`, not this line.
    """
    config = load_config(project_root).config
    if config is None:
        return None
    return provider_class(config.work_items).insecure_http_warning(project_root, config.work_items)


def self_test_warning_lines(project_root, data_root):
    """One line per failed `quick=True` self-test check; other statuses are not
    surfaced unprompted. The message can interpolate a filename, so it is
    sanitized.
    """
    results = self_test(project_root, data_root, quick=True)
    return [f"self-test: {r.id}: {_sanitize(r.message, max_length=200)}" for r in results if r.status == "fail"]


def capped_self_test_lines(lines):
    """At most `MAX_SELF_TEST_LINES` of the failed-check `lines`, then one line with
    the number of failed checks and the command that reruns the full self-test.
    The count line is there whenever at least one check failed; no lines, no
    count line.
    """
    if not lines:
        return []
    shown = lines[:MAX_SELF_TEST_LINES]
    noun = "check" if len(lines) == 1 else "checks"
    count_line = (
        f"self-test: {len(lines)} {noun} failed, {len(shown)} shown -- run `ccpr init`, which reruns the full self-test"
    )
    return [*shown, count_line]


def _brief_path(data_root):
    return Path(data_root) / "orchestrator" / "BRIEF.md"


def load_brief(data_root):
    """The orchestrator brief verbatim; empty if the file is missing. Any other
    read error propagates, so the caller can say the brief is unreadable.
    """
    try:
        return _brief_path(data_root).read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return ""


def build_session_start_context(payload, *, data_root, env):
    """Everything injected at session start: brief, open runs, bound run,
    inbox summary, config/self-test hints. Its `user_lines` are the brief
    problem and the self-test failures, which the hook also shows the user.
    Never raises; each section is guarded
    on its own so one failure costs one explanatory line, not the whole context
    (least of all the brief).
    """
    sections = []
    user_lines = []
    env_updates = {}

    session_id = get_session_id(payload)
    try:
        safe_session_id = sanitize_session_id(session_id)
        env_updates["CCPR_SESSION_ID"] = safe_session_id
    except UnsafeSessionId:
        safe_session_id = None

    project_root = _project_root_or_none(payload, env)
    if project_root is not None and project_root.is_dir():
        resolution = None
        try:
            _, resolution = resolve_project(data_root, project_root)
        except Exception as exc:
            sections.append(_degrade("project resolution (open runs, current run)", exc))

        if resolution is not None:
            if safe_session_id is not None:
                try:
                    bound = bound_run_line(resolution, project_root, safe_session_id)
                except Exception as exc:
                    bound = _degrade("current run", exc)
                if bound:
                    sections.append(bound)

            try:
                open_lines = open_runs_overview(resolution, project_root)
            except Exception as exc:
                open_lines = [f"- {_degrade('open runs', exc)}"]
            if open_lines:
                sections.append("Open runs:\n" + "\n".join(open_lines))

            try:
                recipe_lines = available_recipes_overview(resolution)
            except Exception as exc:
                recipe_lines = [f"- {_degrade('available recipes', exc)}"]
            if recipe_lines:
                sections.append("Available recipes:\n" + "\n".join(recipe_lines))

        if version_line := _guarded_version_warning(project_root):
            sections.append(version_line)

        try:
            inbox_line = inbox_summary_line(project_root)
        except Exception as exc:
            inbox_line = _degrade("inbox", exc)
        if inbox_line:
            sections.append(inbox_line)

        try:
            config_line = config_status_line(project_root)
        except Exception as exc:
            config_line = _degrade("config status", exc)
        if config_line:
            sections.append(config_line)

        try:
            insecure_http_line = insecure_http_warning_line(project_root)
        except Exception as exc:
            insecure_http_line = _degrade("insecure-http warning", exc)
        if insecure_http_line:
            sections.append(insecure_http_line)

        try:
            warnings = capped_self_test_lines(self_test_warning_lines(project_root, data_root))
        except Exception as exc:
            warnings = [_degrade("self-test", exc)]
        sections.extend(warnings)
        user_lines.extend(warnings)

        # Last on purpose: marking the inbox seen must come after every section
        # that can still fail, else a later failure would drop a "new since last
        # time" line the model never saw. Best-effort.
        try:
            inbox.mark_seen(project_root)
        except Exception:
            pass

    try:
        brief = load_brief(data_root)
        if not brief:
            brief = (
                f"orchestrator brief unavailable: {_sanitize(_brief_path(data_root), max_length=None)} is missing or empty "
                "-- the ccpr installation is incomplete; reinstall ccpr"
            )
            user_lines.append(brief)
    except Exception as exc:
        brief = _degrade("orchestrator brief", exc)
        user_lines.append(brief)
    sections.append(brief)

    return ContextResult(text="\n\n".join(sections), user_lines=tuple(user_lines), env_updates=env_updates)


def _team_names(resolution, run_state):
    resolved = resolution.recipe(run_state.recipe)
    if resolved is None:
        return []
    entry = resolved.entry(run_state.phase)
    return sorted(entry.team) if entry is not None else []


def build_prompt_status_line(payload, *, data_root, env):
    """One compact status line for the bound run:

        [ccpr] <recipe> · <phase> iter <n> · next: <action> · team: <agents>

    The status line is empty when no run is bound and none are open; a short
    hint when runs are open but none is bound. A version warning
    (`version_warning_line()`) is appended after ` · ` as `[ccpr] <warning>`,
    or stands alone when the status line is empty; it never raises. Reads only
    local files plus one local `git` subprocess (session binding lives under
    the git common dir).
    """
    status = _run_status_line(payload, data_root=data_root, env=env)
    project_root = _project_root_or_none(payload, env)
    if project_root is None or not project_root.is_dir():
        return status
    warning = _guarded_version_warning(project_root)
    if not warning:
        return status
    return f"{status} · [ccpr] {warning}" if status else f"[ccpr] {warning}"


def _run_status_line(payload, *, data_root, env):
    session_id = get_session_id(payload)
    try:
        safe_session_id = sanitize_session_id(session_id)
    except UnsafeSessionId:
        return ""

    project_root = _project_root_or_none(payload, env)
    if project_root is None or not project_root.is_dir():
        return ""

    _, resolution = resolve_project(data_root, project_root)

    try:
        run_state = session.bound_open_run(project_root, safe_session_id)
    except runs.RunFileError as exc:
        return f"[ccpr] bound run {_run_load_error_line(bindings.bound_run(project_root, safe_session_id), exc)}"
    if run_state is None:
        open_count = len(runs.list_open(project_root).runs)
        if open_count == 0:
            return ""
        if open_count == 1:
            return "[ccpr] 1 run open, none bound to this session -- the next ccpr command (e.g. `ccpr status`) picks it up"
        return f"[ccpr] {open_count} runs open, none bound to this session -- ask the orchestrator to select one"

    action_summary = _next_action_summary(resolution, run_state)
    team = format_team(_team_names(resolution, run_state))
    return (
        f"[ccpr] {_sanitize_id(run_state.recipe)} · {_sanitize_id(run_state.phase)} "
        f"iter {run_state.iteration} · next: {action_summary} · team: {team}"
    )


_STEP_TEXT_MAX_LENGTH = 240  # a constraint is one sentence or two; the step document has the full text
_MAX_LISTED_ITEMS = 6
SUBAGENT_START_BUDGET = 9000  # Claude Code keeps hook output above 10000 characters out of the context

_READ_FIRST_INSTRUCTION = (
    "Read the step document before anything else; its constraints take precedence over "
    "the orchestrator's briefing where they conflict."
)


def _steps_for_agent(step_infos, agent_type):
    """Only the current steps assigned to `agent_type`. A subagent no step names
    (a helper such as Explore, or a payload without `agent_type`) gets none, so
    it is never told to read a step document that is not its own.
    """
    if not agent_type:
        return []
    return [info for info in step_infos if info.agent == agent_type]


def _capped_list(items, separator):
    """Up to `_MAX_LISTED_ITEMS` sanitized items joined by `separator`, plus a
    count of those left out.
    """
    shown = [_sanitize(item, _STEP_TEXT_MAX_LENGTH) for item in items[:_MAX_LISTED_ITEMS]]
    text = separator.join(shown)
    hidden = len(items) - len(shown)
    if hidden > 0:
        text += f" ({hidden} more -- see the step document)"
    return text


def _step_lines(info):
    """The document path is never truncated: a cut path would point nowhere.
    It is sanitized like all text from a project's recipe files.
    """
    lines = [
        f"Project recipe step {_sanitize_id(info.id)} ({_sanitize_id(info.agent)}), "
        f"from {_sanitize(info.document, None)}:"
    ]
    if info.outputs:
        lines.append("Outputs: " + _capped_list(info.outputs, "; "))
    if info.constraints:
        lines.append("Constraints: " + _capped_list(info.constraints, " | "))
    return lines


# The project constitution: written by the human into the project, read here at
# run time (never copied), so an edit reaches the next spawned subagent.
CONSTITUTION_PATH = ".claude/rules/constitution.md"
_CONSTITUTION_MAX_BYTES = 64 * 1024  # a larger file is not a rule list; nothing is injected from it
_MAX_SHOULD_RULES = 10  # a Must rule is cut only to fit the budget, and then with a pointer
_CONSTITUTION_SECTIONS = ("Must", "Should")
_CONSTITUTION_RULE_RE = re.compile(r"^- (C\d+): (.+)$")

# The baseline rules ccpr ships: read from the package at run time, same format
# as the constitution, with `B<n>` ids.
BASELINE_RULES_PATH = Path("baseline") / "rules.md"
FINDINGS_PATH = Path("baseline") / "findings.md"
_BASELINE_RULE_RE = re.compile(r"^- (B\d+): (.+)$")
_BASELINE_HEADER = (
    "ccpr baseline rules (shipped with ccpr, cannot be weakened by the project), "
    "binding for your work; a Must rule is never broken:"
)


def _is_malformed_rule_line(line, rule_re):
    """A non-empty line that starts with a list marker but is not a `- <id>: <sentence>` rule."""
    stripped = line.lstrip()
    return bool(stripped) and stripped[0] in "-*+" and stripped[1:2].isspace() and not rule_re.match(line)


def _scan_rules(text, rule_re):
    """`(rules, malformed)` of a rule file's text: `rules` is `{"Must": [...], "Should": [...]}`
    of `<id>: <sentence>` strings matched by `rule_re`; `malformed` the 1-based numbers of the
    lines under a `## Must`/`## Should` heading that look like a rule but are not.
    """
    rules = {section: [] for section in _CONSTITUTION_SECTIONS}
    malformed = []
    section = None
    for number, line in enumerate(text.split("\n"), start=1):
        line = line.rstrip()
        if line.startswith("## "):
            heading = line[3:].strip()
            section = heading if heading in rules else None
        elif section and (match := rule_re.match(line)):
            rules[section].append(f"{match.group(1)}: {match.group(2)}")
        elif section and _is_malformed_rule_line(line, rule_re):
            malformed.append(number)
    return rules, malformed


def _scan_constitution(project_root):
    """`(rules, malformed)`: `rules` is `{"Must": [...], "Should": [...]}` of
    `C<n>: <sentence>` strings read from the project's constitution file;
    `malformed` the 1-based numbers of the lines under a `## Must`/`## Should`
    heading that look like a rule but are not (see `_is_malformed_rule_line`).
    Both are empty when the file is missing or unreadable (symlink, too large,
    not UTF-8). Never raises.
    """
    try:
        text = saferead.read_text(Path(project_root) / CONSTITUTION_PATH, max_size=_CONSTITUTION_MAX_BYTES)
    except saferead.UnsafeFileReadError:
        return {section: [] for section in _CONSTITUTION_SECTIONS}, []
    return _scan_rules(text, _CONSTITUTION_RULE_RE)


def malformed_constitution_lines(project_root):
    """Numbers of the constitution lines that are not rules; `[]` when there are none."""
    return _scan_constitution(project_root)[1]


def _constitution_body(rules, must_shown, should_shown):
    """The `Must:`/`Should:` lines with the first `must_shown` Must and `should_shown`
    Should rules; what is left out becomes a pointer to the constitution file.
    """
    body = []
    for section, count in (("Must", must_shown), ("Should", should_shown)):
        if not rules[section]:
            continue
        shown = [_sanitize(rule, _STEP_TEXT_MAX_LENGTH) for rule in rules[section][:count]]
        text = f"{section}: " + " | ".join(shown)
        hidden = len(rules[section]) - len(shown)
        if hidden > 0:
            if section == "Must":
                pointer = f"({hidden} more Must rules, read {CONSTITUTION_PATH} before you act)"
            else:
                pointer = f"({hidden} more -- see {CONSTITUTION_PATH})"
            text = f"{text} {pointer}" if shown else f"{section}: {pointer}"
        body.append(text)
    return body


def _joined_length(lines):
    """Characters `lines` add to an output that already has lines: each one plus its separator."""
    return sum(len(line) + 1 for line in lines)


def _fit_constitution_body(rules, header, room):
    """The longest `Must:`/`Should:` lines that fit `room` with the header: the
    Should rules are cut first (to the cap, then one by one from the end), then
    the Must rules from the end of file order. With no rule left the pointer
    lines are returned even if they do not fit.
    """
    should_cap = min(len(rules["Should"]), _MAX_SHOULD_RULES)
    candidates = [(len(rules["Must"]), count) for count in range(should_cap, -1, -1)]
    candidates += [(count, 0) for count in range(len(rules["Must"]) - 1, -1, -1)]
    for must_shown, should_shown in candidates:
        body = _constitution_body(rules, must_shown, should_shown)
        if _joined_length([header, *body]) <= room:
            break
    return body


def _constitution_lines(project_root, room):
    """The constitution as injected context, `[]` when there is nothing to say.
    All Must rules that fit `room` characters are listed, the rest as a pointer
    to the file; Should rules are capped and cut first. Lines that look like
    rules but were skipped are named in a closing note, so the subagent knows
    rules may be missing.
    """
    rules, malformed = _scan_constitution(project_root)
    note = []
    if malformed:
        numbers = ", ".join(str(number) for number in malformed)
        subject, verb = ("line", "is") if len(malformed) == 1 else ("lines", "are")
        was = "was" if len(malformed) == 1 else "were"
        note = [
            f"Note: {CONSTITUTION_PATH} {subject} {numbers} {verb} not of the form `- C<n>: <sentence>` and {was} skipped."
        ]
    lines = []
    if rules["Must"] or rules["Should"]:
        header = f"Project constitution ({CONSTITUTION_PATH}), binding for your work; a Must rule is never broken:"
        lines = [header, *_fit_constitution_body(rules, header, room - _joined_length(note))]
    return lines + note


def _baseline_lines(data_root):
    """The baseline rules as injected context: the Must rules of the packaged
    file. A file that cannot be read or holds no rule becomes one degrade line,
    never an exception and never silence.
    """
    try:
        text = saferead.read_text(Path(data_root) / BASELINE_RULES_PATH, max_size=_CONSTITUTION_MAX_BYTES)
    except saferead.UnsafeFileReadError as exc:
        return [_degrade("baseline rules", exc)]
    rules, _ = _scan_rules(text, _BASELINE_RULE_RE)
    if not rules["Must"]:
        return [_degrade("baseline rules", "no rule found")]
    shown = [_sanitize(rule, _STEP_TEXT_MAX_LENGTH) for rule in rules["Must"]]
    return [_BASELINE_HEADER, "Must: " + " | ".join(shown)]


def _findings_lines(data_root):
    """The out-of-scope findings duty and entry format every subagent gets: the
    lines of the packaged file, control characters removed, indentation kept
    (the example is YAML). A file that cannot be read or holds no text becomes
    one degrade line, never an exception and never silence.
    """
    try:
        text = saferead.read_text(Path(data_root) / FINDINGS_PATH, max_size=_CONSTITUTION_MAX_BYTES)
    except saferead.UnsafeFileReadError as exc:
        return [_degrade("out-of-scope findings", exc)]
    lines = [_CONTROL_CHARS_RE.sub("", line).rstrip() for line in text.split("\n")]
    lines = [line for line in lines if line]
    if not lines:
        return [_degrade("out-of-scope findings", "no text found")]
    return lines


_MAX_NOTICE_RUN_IDS = 10


def _several_runs_notice(open_runs):
    """The one line that replaces the step pointer when several runs are open: the
    SubagentStart payload names no run, so ccpr cannot tell which one the subagent is for.
    """
    ids = ", ".join(_sanitize_id(run.run) for run in open_runs[:_MAX_NOTICE_RUN_IDS])
    hidden = len(open_runs) - _MAX_NOTICE_RUN_IDS
    more = f" ({hidden} more)" if hidden > 0 else ""
    return (
        f"[ccpr] several runs are open ({ids}){more}; ccpr cannot tell which one this subagent is for, "
        "so the briefing must name the run and its step document."
    )


def _step_context_lines(payload, project_root, *, data_root):
    """The run/step part of the subagent context: the notice when several runs are
    open, else the pointer of the bound run, `[]` when nothing applies (no
    bound run, run closed, no step current for this agent, unsafe session id).
    """
    try:
        safe_session_id = sanitize_session_id(get_session_id(payload))
    except UnsafeSessionId:
        return []

    open_runs = runs.list_open(project_root).runs
    if len(open_runs) > 1:
        return [_several_runs_notice(open_runs)]

    run_state = session.bound_open_run(project_root, safe_session_id)
    if run_state is None:
        return []

    _, resolution = resolve_project(data_root, project_root)
    resolved = resolution.recipe(run_state.recipe)
    if resolved is None:
        return []
    action = flow.next_action(resolved, run_state)
    step_infos = _steps_for_agent(stepdocs.current_steps(resolved, action, project_root), get_agent_type(payload))
    if not step_infos:
        return []

    lines = [f"[ccpr] run {_sanitize_id(run_state.run)}, phase {_sanitize_id(run_state.phase)}."]
    for info in step_infos:
        lines.extend(_step_lines(info))
    lines.append(_READ_FIRST_INSTRUCTION)
    return lines


def build_subagent_start_context(payload, *, data_root, env):
    """The `SubagentStart` hook output: an `additionalContext` envelope with
    (1) the baseline rules ccpr ships and the out-of-scope findings duty,
    (2) the project constitution's rules, for every spawned subagent -- all
    bind work in the project, whether or not a run is open or a step names
    the agent -- and (3) a pointer to the step
    document of the run bound to the spawning session, for an agent a current
    step names. With several runs open the pointer is replaced by a
    notice, since the payload names no run. The baseline is read from `data_root` and never merged with the
    constitution, so a project cannot weaken it. `""` only without a project.

    The output stays within `SUBAGENT_START_BUDGET` characters where it can: the
    constitution gets what the other parts leave, Should rules are cut before
    Must rules, and rules left out become a pointer to the constitution file.

    `session_id` is the main session's id (verified against the Claude Code
    hooks documentation), so the binding is found the same way as for the
    orchestrator's own hooks. A prose instruction to consult the step
    document is easy to skip; context added here reaches the subagent before its
    first prompt. It cannot block, and the subagent may still ignore it.
    Exceptions propagate to `run_context_hook()`, which degrades them.
    """
    project_root = _project_root_or_none(payload, env)
    if project_root is None or not project_root.is_dir():
        return ""

    always = _baseline_lines(data_root) + _findings_lines(data_root)
    try:
        step_lines = _step_context_lines(payload, project_root, data_root=data_root)
    except Exception as exc:
        # A broken run/recipe must not cost the baseline or the constitution,
        # but must not vanish either.
        step_lines = [_degrade("step document", exc)]
    room = SUBAGENT_START_BUDGET - len("\n".join(always + step_lines))
    lines = always + _constitution_lines(project_root, room) + step_lines
    if not lines:
        return ""
    envelope = {"hookSpecificOutput": {"hookEventName": "SubagentStart", "additionalContext": "\n".join(lines)}}
    return json.dumps(envelope)
