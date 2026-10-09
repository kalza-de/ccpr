"""`ccpr roadmap` -- a computed, read-only view over every milestone (target
date, open/done/wont-do counts, overdue flag, open items) plus open items
without a milestone. Project-wide, no run selection, nothing stored; the
"open"/"overdue" rules are shared with `ccpr status` via `workitem_view`.
"""

import argparse
import json
from datetime import date

from ..engine import workitems
from . import context
from ..text_safety import sanitize_for_terminal
from .workitem_view import is_open, is_overdue


def _setup(args, ccpr_root):
    """Resolve the project context and its work-item provider. Duplicated from
    `ccpr.commands.workitem_cmd._setup()` on purpose (small per-command modules).
    """
    ctx = context.build_context(ccpr_root, project=args.project)
    if ctx.config is None:
        raise context.UsageError("no ccpr.config.yml found -- work_items.provider is not configured")
    provider = workitems.get_provider(ctx.project_root, ctx.config.work_items)
    return ctx, provider


def _item_summary(item):
    fields = item.fields
    return {"id": fields.id, "title": fields.title, "type": fields.type, "priority": fields.priority}


def _milestone_payload(milestone, items, *, today):
    open_items = [item for item in items if is_open(item.fields)]
    done_items = [item for item in items if item.fields.state == "done"]
    wont_do_items = [item for item in items if item.fields.state == "wont-do"]
    return {
        "name": milestone.name,
        "target": milestone.target,
        "description": milestone.description,
        "overdue": is_overdue(milestone, open_item_count=len(open_items), today=today),
        "counts": {
            "open": len(open_items),
            "done": len(done_items),
            "wont_do": len(wont_do_items),
            "total": len(items),
        },
        "open_items": [_item_summary(item) for item in open_items],
    }


def _build_payload(provider, *, today):
    milestones = provider.list_milestones()
    all_items = provider.list_items()

    by_milestone = {}
    for item in all_items:
        by_milestone.setdefault(item.fields.milestone, []).append(item)

    milestone_payloads = [
        _milestone_payload(milestone, by_milestone.get(milestone.name, []), today=today) for milestone in milestones
    ]
    unassigned_open_items = [
        _item_summary(item) for item in by_milestone.get(None, []) if is_open(item.fields)
    ]

    return {"milestones": milestone_payloads, "unassigned_open_items": unassigned_open_items}


def _item_line(item):
    # id/title are tracker text, sanitized; type/priority are closed Literals.
    item_id = sanitize_for_terminal(item["id"])
    title = sanitize_for_terminal(item["title"])
    return f"  - {item_id} [{item['type']}/{item['priority']}] {title}"


def _print_text(payload):
    milestones = payload["milestones"]
    print(f"{len(milestones)} milestone(s)")
    for entry in milestones:
        target = f" (target: {entry['target']})" if entry["target"] else ""
        overdue = " -- OVERDUE" if entry["overdue"] else ""
        counts = entry["counts"]
        name = sanitize_for_terminal(entry["name"])
        print(f"\n{name}{target}{overdue}")
        if entry["description"]:
            print(f"  {sanitize_for_terminal(entry['description'])}")
        print(f"  open={counts['open']} done={counts['done']} wont-do={counts['wont_do']}")
        for item in entry["open_items"]:
            print(_item_line(item))

    unassigned = payload["unassigned_open_items"]
    print(f"\n{len(unassigned)} open item(s) without a milestone")
    for item in unassigned:
        print(_item_line(item))


@context.guarded("ccpr roadmap")
def run(argv, ccpr_root, *, today=None):
    parser = argparse.ArgumentParser(prog="ccpr roadmap")
    context.add_global_flags(parser)
    args = parser.parse_args(argv)

    ctx, provider = _setup(args, ccpr_root)
    payload = _build_payload(provider, today=today if today is not None else date.today())
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        _print_text(payload)
    return context.EXIT_OK
