"""`ccpr status` -- a snapshot of the current (or `--run`-selected) run:
recipe@version, phase, iteration, next action, effective team, open
decisions, deferred work items, gate attempts and the last gate verdict (with the
phase it was reached in), how the run was selected, inbox counts, and the
run's epic (its open items and any overdue milestone among them).
"""

import argparse
import dataclasses
import json
from datetime import date

from .. import versioning
from ..engine import flow, inbox
from ..engine.gate import FAILURE_STREAK_FOR_DECISION
from ..engine import runs as runs_mod
from ..engine import workitems, worktrees
from . import context, render, workitem_view
from ..teamdisplay import format_team
from ..text_safety import sanitize_for_terminal
from ..schema.workitem import UNSTARTED_STATES


def _work_item_summary(item):
    fields = item.fields
    return {
        "id": fields.id,
        "title": fields.title,
        "type": fields.type,
        "state": fields.state,
        "priority": fields.priority,
    }


def _overdue_milestones(provider, open_items, *, today):
    """Every milestone referenced by `open_items` that is overdue now.

    Overdue depends on the milestone's project-wide open count (an open item
    *anywhere*), so counts are tallied from one unfiltered `list_items()`
    call, not from this epic's items.
    """
    milestones = {m.name: m for m in provider.list_milestones()}
    seen = set()
    names = []
    for item in open_items:
        name = item.fields.milestone
        if name is None or name in seen:
            continue
        seen.add(name)
        names.append(name)
    if not names:
        return []

    open_counts = {}
    for item in provider.list_items():
        name = item.fields.milestone
        if name is not None and workitem_view.is_open(item.fields):
            open_counts[name] = open_counts.get(name, 0) + 1

    overdue = []
    for name in names:
        milestone = milestones.get(name)
        if milestone is None:
            continue
        if workitem_view.is_overdue(milestone, open_item_count=open_counts.get(name, 0), today=today):
            overdue.append({"name": milestone.name, "target": milestone.target})
    return overdue


def _acting_login(provider):
    """The acting login of `provider`, `None` when the tracker does not know it or cannot read it."""
    try:
        return provider.acting_login()
    except workitems.WorkItemError:
        return None


def _mirror_notice(run_state, item, login):
    """A hint when an open run's work item is still `open` (or `ready`) in the tracker: the
    start is committed before the tracker is updated, so a kill in between
    leaves exactly that. An item in any other state, or held by someone else,
    was moved on purpose and gets no hint. `login` is the acting login, `None` when unknown:
    the assignee check is then skipped.
    """
    if run_state.status != "open" or item.fields.state not in UNSTARTED_STATES:
        return None
    if login is not None and item.assignee is not None and not workitems.same_login(item.assignee, login):
        return None
    return (
        f"work item {item.fields.id} is {item.fields.state}, not in-progress -- the start may have been interrupted before the "
        f"tracker was updated; fix it with `ccpr item set {item.fields.id} --state in-progress`"
    )


def _ownership_warning(run_state, item, login):
    """A warning when the work item of an open run is assigned to someone other than the acting login: the run may
    be in use in another clone. `None` for a closed run, an unassigned item and an unknown login (the files provider
    has none); the way out is `ccpr runs take-over`.
    """
    if run_state.status != "open" or item.assignee is None or login is None:
        return None
    if workitems.same_login(item.assignee, login):
        return None
    return (
        f"work item {item.fields.id} is assigned to {item.assignee}, not to you -- if run {run_state.run} is "
        f"meant to continue in this clone, take it over with `ccpr runs take-over {run_state.run}`"
    )


def _work_item_view(ctx, run_state, *, today):
    """The `"work_item"` status payload section, or `None` if the run has no
    work item to report on (no `work_item`, no config). For an item that is not
    an epic it is `{id, title, type, state}` plus `mirror_notice` and `ownership_warning` when there is
    one. A `WorkItemError` becomes a one-line notice, never a crash:
    `ccpr status` is a read-only view of the run.
    """
    if run_state.work_item is None or ctx.config is None:
        return None

    try:
        provider = workitems.get_provider(ctx.project_root, ctx.config.work_items)
        epic = provider.get_item(run_state.work_item)
    except workitems.WorkItemNotFoundError:
        # The tracker is reachable; the run's work_item was deleted from it,
        # so "unavailable" would mislead.
        return {"not_found": run_state.work_item}
    except workitems.WorkItemError as exc:
        return {"error": str(exc)}

    login = _acting_login(provider) if run_state.status == "open" else None
    notices = {
        "mirror_notice": _mirror_notice(run_state, epic, login),
        "ownership_warning": _ownership_warning(run_state, epic, login),
    }
    notices = {key: text for key, text in notices.items() if text is not None}
    if epic.fields.type != "epic":
        item_view = {
            "id": epic.fields.id,
            "title": epic.fields.title,
            "type": epic.fields.type,
            "state": epic.fields.state,
        }
        item_view.update(notices)
        return item_view

    try:
        children = provider.list_items(epic=epic.fields.id)
        open_items = [item for item in children if workitem_view.is_open(item.fields)]
        overdue_milestones = _overdue_milestones(provider, open_items, today=today)
    except workitems.WorkItemError as exc:
        return {"error": str(exc)}

    view = {
        "epic": epic.fields.id,
        "epic_title": epic.fields.title,
        "open_items": [_work_item_summary(item) for item in open_items],
        "overdue_milestones": overdue_milestones,
    }
    view.update(notices)
    return view


def _status_payload(ctx, run_id, selected_by, *, today=None):
    run_state = runs_mod.load_run(ctx.project_root, run_id)
    unavailable = runs_mod.recipe_or_phase_gone(ctx.resolution, run_state)
    resolved = ctx.resolution.recipe(run_state.recipe)
    action = flow.next_action(resolved, run_state) if run_state.status == "open" and unavailable is None else None
    entry = resolved.entry(run_state.phase) if resolved is not None else None
    team = entry.team if entry is not None else []
    step_agents = {step.id: step.agent for step in entry.steps} if entry is not None else {}
    effective_today = today if today is not None else date.today()
    versions = {
        "installed": versioning.installed_version(),
        "expected": ctx.config.ccpr_version if ctx.config is not None else None,
        "run": run_state.ccpr_version,
    }

    run_range, range_error = worktrees.review_range_or_reason(ctx.project_root, run_state)

    payload = {
        "run": run_state.run,
        "recipe": run_state.recipe,
        "recipe_version": run_state.recipe_version,
        "ccpr_versions": versions,
        "phase": run_state.phase,
        "iteration": run_state.iteration,
        "iteration_base": run_state.iteration_base,
        "run_base": run_state.run_base,
        "review_range": None if run_range is None else dataclasses.asdict(run_range),
        "team": list(team),
        "status": run_state.status,
        "unavailable": unavailable,
        "next_action": None if action is None else render.action_to_dict(action, step_agents),
        "decisions_open": [d.id for d in run_state.decisions if d.state == "open"],
        "deferred_items": list(run_state.deferred_items),
        "gate_attempts": run_state.gate_attempts,
        "gate_attempts_left": _gate_attempts_left(run_state),
        "selected_by": selected_by,
        "last_gate": None
        if run_state.last_gate is None
        else {
            "verdict": run_state.last_gate.verdict,
            "attempt": run_state.last_gate.attempt,
            "phase": run_state.last_gate.phase,
            "iteration": run_state.last_gate.iteration,
            "failed": list(run_state.last_gate.failed),
            "at": run_state.last_gate.at,
        },
        "inbox": inbox.counts(ctx.project_root),
        "work_item": _work_item_view(ctx, run_state, today=effective_today),
    }
    if range_error is not None:
        payload["review_range_error"] = range_error
    range_warning = worktrees.review_range_warning(ctx.project_root, run_state, run_range)
    if range_warning is not None:
        payload["review_range_warning"] = range_warning
    if run_state.worktree:
        payload["worktree"] = str(worktrees.run_worktree_path(ctx.project_root, run_state.run))
    if run_state.sprint_worktree:
        payload["sprint_worktree"] = str(worktrees.run_worktree_path(ctx.project_root, run_state.run))
    return payload, action


@context.guarded("ccpr status")
def run(argv, *, today=None):
    parser = argparse.ArgumentParser(prog="ccpr status")
    context.add_global_flags(parser)
    args = parser.parse_args(argv)

    ctx = context.build_context(project=args.project)
    run_id, selected_by = context.resolve_run(ctx, args.run)
    payload, action = _status_payload(ctx, run_id, selected_by, today=today)

    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"run: {payload['run']}")
        print(f"recipe: {payload['recipe']}@{payload['recipe_version']}")
        print(_versions_line(payload["ccpr_versions"]))
        print(f"phase: {payload['phase']} (iteration {payload['iteration']})")
        print(f"iteration base: {payload['iteration_base'] or '(none)'}")
        print(f"run base: {payload['run_base'] or '(none)'}")
        if "worktree" in payload:
            print(f"worktree: {sanitize_for_terminal(payload['worktree'])}")
        if "sprint_worktree" in payload:
            print(f"sprint worktree: {sanitize_for_terminal(payload['sprint_worktree'])}")
        if payload["review_range"] is None:
            print(f"review range: cannot be determined -- {sanitize_for_terminal(payload['review_range_error'])}")
        else:
            review_range = payload["review_range"]
            print(f"review range: {review_range['base'] or '(none)'}..{review_range['head']}")
            if "review_range_warning" in payload:
                print(f"review range warning: {sanitize_for_terminal(payload['review_range_warning'])}")
        print(f"team: {format_team(payload['team'])}")
        print(f"status: {payload['status']}")
        if payload["unavailable"] is not None:
            print(f"next: unavailable ({sanitize_for_terminal(payload['unavailable'])})")
        elif action is None:
            print("next: none (the run is closed)")
        else:
            step_agents = payload["next_action"].get("agents")
            print(f"next: {render.action_summary(action, step_agents)}")
        print(f"open decisions: {', '.join(payload['decisions_open']) or 'none'}")
        print(f"deferred items: {', '.join(payload['deferred_items']) or 'none'}")
        print(_gate_attempts_line(payload))
        print(f"last gate: {_last_gate_text(payload['last_gate'])}")
        print(f"run selected by: {payload['selected_by']}")
        counts = payload["inbox"]
        print(f"inbox: open={counts['open']} high={counts['high']} new={counts['new']}")
        if warning := inbox.unreadable_notice(counts):
            print(warning)
        if warning := inbox.invalid_notice(counts):
            print(warning)
        if notice := inbox.incoming_notice(counts):
            print(notice)
        _print_work_item(payload["work_item"])

    return context.EXIT_OK


def _versions_line(versions):
    expected = versions["expected"] or "none pinned"
    run = versions["run"] or "not recorded"
    return f"ccpr versions: installed {versions['installed']}, expected {expected}, run started under {run}"


def _gate_attempts_left(run_state):
    # None once the gate passed or the run closed: the engine leaves the count of a
    # passed per-sprint gate and of a closed run as it was, so "left" would be stale.
    if run_state.status != "open" or run_state.gate_passed:
        return None
    return max(0, FAILURE_STREAK_FOR_DECISION - run_state.gate_attempts)


def _gate_attempts_line(payload):
    attempts, left = payload["gate_attempts"], payload["gate_attempts_left"]
    if left is not None:
        return f"gate attempts: {attempts} ({left} left before a decision opens)"
    if payload["status"] == "open":
        return f"gate attempts: {attempts} (gate passed)"
    return f"gate attempts: {attempts}"


def _last_gate_text(last_gate):
    # A verdict from a run file written before the phase was recorded has no phase to name.
    if last_gate is None:
        return "none"
    where = "" if last_gate["phase"] is None else f" in {last_gate['phase']} (iteration {last_gate['iteration']})"
    return f"{last_gate['verdict']}{where}, attempt {last_gate['attempt']}"


def _print_work_item(work_item):
    # Titles/names are tracker text and are sanitized. `not_found` is the
    # run's own local work_item id, left as-is. `error` is sanitized as
    # defense in depth: it could echo transport text from a hostile tracker.
    if work_item is None:
        return
    if "not_found" in work_item:
        print(f"work item: {work_item['not_found']} not found")
        return
    if "error" in work_item:
        print(f"work item: unavailable ({sanitize_for_terminal(work_item['error'])})")
        return
    for key in ("mirror_notice", "ownership_warning"):
        if key in work_item:
            print(sanitize_for_terminal(work_item[key]))
    if "epic" not in work_item:
        item_id = sanitize_for_terminal(work_item["id"])
        title = sanitize_for_terminal(work_item["title"])
        print(f"work item: {item_id} {title} ({sanitize_for_terminal(work_item['state'])})")
        return
    epic_id = sanitize_for_terminal(work_item["epic"])
    print(f"epic: {epic_id} ({sanitize_for_terminal(work_item['epic_title'])})")
    if work_item["open_items"]:
        print("epic open items:")
        for item in work_item["open_items"]:
            item_id = sanitize_for_terminal(item["id"])
            title = sanitize_for_terminal(item["title"])
            print(f"  - {item_id} [{item['type']}/{item['state']}] {title}")
    else:
        print("epic open items: none")
    if work_item["overdue_milestones"]:
        names = ", ".join(
            f"{sanitize_for_terminal(m['name'])} (target: {m['target']})" for m in work_item["overdue_milestones"]
        )
        print(f"overdue milestones: {names}")
