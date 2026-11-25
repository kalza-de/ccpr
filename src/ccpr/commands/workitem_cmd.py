"""`ccpr item` / `ccpr milestone` -- CRUD over the configured work-item
provider (`ccpr.engine.workitems`). Project-wide, like `ccpr inbox`:
no run selection, a work item isn't tied to a single recipe run.
"""

import dataclasses
import json
import sys

from .. import saferead
from ..engine import itemflow, workitems
from ..schema.workitem import OPEN_STATES, TERMINAL_STATES
from . import context
from ..text_safety import sanitize_for_terminal

# Mirrors ccpr.schema.workitem.WorkItem's Literal fields (argparse can't
# introspect a Literal) so a bad value is a usage error at the flag.
# STATE_CHOICES derives from OPEN_STATES/TERMINAL_STATES so it can't drift
# from the states gate and workitem_view key off.
TYPE_CHOICES = ("epic", "story", "bug", "task")
STATE_CHOICES = OPEN_STATES + TERMINAL_STATES
PRIORITY_CHOICES = ("critical", "high", "medium", "low")

# Mirrors ccpr.engine.gate._MAX_ARTIFACT_READ_SIZE -- both cap an
# operator/agent-given path read into memory in one go.
_MAX_BODY_FILE_SIZE = 1024 * 1024  # 1 MiB


def build_item_parser():
    return context.build_group_parser("ccpr item", None, ITEM_SUBCOMMANDS)


def build_milestone_parser():
    return context.build_group_parser("ccpr milestone", None, MILESTONE_SUBCOMMANDS)


@context.guarded("ccpr item")
def run_item(argv):
    return context.run_group(build_item_parser(), argv)


@context.guarded("ccpr milestone")
def run_milestone(argv):
    return context.run_group(build_milestone_parser(), argv)


def _setup(args):
    """Resolve the project context and its work-item provider.

    Raises `context.UsageError` (no project root, or no `ccpr.config.yml`; exit
    2) or `workitems.WorkItemError` (unknown, unconfigured or misconfigured
    provider; exit 1). Every `_run_*` catches both the same way.
    """
    ctx = context.build_context(project=args.project)
    context.require_config(ctx)
    provider = workitems.get_provider(ctx.project_root, ctx.config.work_items)
    return ctx, provider


def _item_to_dict(item):
    return {"fields": dataclasses.asdict(item.fields), "body": item.body, "assignee": item.assignee}


def _print_item(item):
    # id/title/parent/milestone/source are tracker text: sanitized so an
    # escape sequence can't reach the terminal. type/state/priority are
    # ccpr's closed Literals and printed as-is.
    fields = item.fields
    print(f"{sanitize_for_terminal(fields.id)} [{fields.type}] {sanitize_for_terminal(fields.title)}")
    print(f"  state: {fields.state}  priority: {fields.priority}")
    if fields.parent:
        print(f"  parent: {sanitize_for_terminal(fields.parent)}")
    if fields.milestone:
        print(f"  milestone: {sanitize_for_terminal(fields.milestone)}")
    if fields.sprint:
        print(f"  sprint: {sanitize_for_terminal(fields.sprint)}")
    if item.assignee:
        print(f"  assignee: {sanitize_for_terminal(item.assignee)}")
    if fields.depends_on:
        print(f"  depends on: {', '.join(sanitize_for_terminal(dep) for dep in fields.depends_on)}")
    if fields.source:
        print(f"  source: {sanitize_for_terminal(fields.source)}")
    if item.body.strip():
        print("")
        print(sanitize_for_terminal(item.body.rstrip("\n"), multiline=True))


def _print_item_summary_line(item):
    # Sanitizing rules: see _print_item().
    fields = item.fields
    extra = []
    if fields.parent:
        extra.append(f"parent={sanitize_for_terminal(fields.parent)}")
    if fields.milestone:
        extra.append(f"milestone={sanitize_for_terminal(fields.milestone)}")
    if fields.sprint:
        extra.append(f"sprint={sanitize_for_terminal(fields.sprint)}")
    if fields.depends_on:
        extra.append(f"depends-on={','.join(sanitize_for_terminal(dep) for dep in fields.depends_on)}")
    if item.assignee:
        extra.append(f"assignee={sanitize_for_terminal(item.assignee)}")
    suffix = f" ({', '.join(extra)})" if extra else ""
    title = sanitize_for_terminal(fields.title)
    print(f"{sanitize_for_terminal(fields.id)} [{fields.type}/{fields.state}/{fields.priority}] {title}{suffix}")


# ---------------------------------------------------------------- item add


def _configure_item_add(parser):
    context.add_global_flags(parser)
    parser.add_argument("--title", required=True, metavar="<title>")
    parser.add_argument("--type", required=True, choices=TYPE_CHOICES)
    parser.add_argument("--priority", required=True, choices=PRIORITY_CHOICES)
    parser.add_argument("--state", default="open", choices=STATE_CHOICES)
    parser.add_argument("--parent", metavar="<id>", help="the epic this item belongs to")
    parser.add_argument("--milestone", metavar="<name>")
    parser.add_argument("--sprint", metavar="<name>", help="an existing sprint (see `ccpr sprint list`)")
    parser.add_argument("--source", metavar="<text>", help="free text provenance")
    parser.add_argument(
        "--depends-on", action="append", metavar="<id>", help="build only after this item is done; repeat for several"
    )
    parser.add_argument("--body-file", metavar="<path>", help="Markdown body (description, acceptance criteria)")


def _run_item_add(args):
    ctx, provider = _setup(args)

    body = _read_body_file(args.body_file, empty_leaves="nothing created")
    if isinstance(body, int):
        return body

    item = provider.create_item(
        title=args.title,
        type=args.type,
        priority=args.priority,
        state=args.state,
        parent=args.parent,
        milestone=args.milestone,
        sprint=args.sprint,
        source=args.source,
        depends_on=args.depends_on,
        body=body,
    )
    if args.json:
        print(json.dumps(_item_to_dict(item), indent=2))
    else:
        _print_item(item)
    hint = _missing_field_hint(provider, item, args)
    if hint:
        _print_hint(hint)
    return context.EXIT_OK


def _print_hint(hint):
    """The item exists, so a stderr that is broken (`OSError`, including
    `BrokenPipeError`) or closed (`ValueError`) must not fail the command."""
    try:
        print(hint, file=sys.stderr)
    except (OSError, ValueError):
        pass


def _missing_field_hint(provider, item, args):
    """One stderr line naming the epic and/or milestone a new non-epic item
    lacks, but only where a choice exists (an open epic, an unreleased
    milestone). `None` when nothing is worth naming.

    The item already exists, so a failing read must not fail the command: a
    caller would retry and create a duplicate. Any error means no hint.
    """
    if item.fields.type == "epic":
        return None
    try:
        names_epic = args.parent is None and any(
            found.fields.type == "epic" and found.fields.state not in TERMINAL_STATES for found in provider.list_items()
        )
        names_milestone = args.milestone is None and any(
            not milestone.released for milestone in provider.list_milestones()
        )
    except Exception:  # noqa: BLE001 -- the item exists; a hint is never worth a failed create
        return None
    item_id = sanitize_for_terminal(item.fields.id)
    if names_epic and names_milestone:
        return (
            f"ccpr item add: hint: {item_id} has no epic and no milestone; "
            f"set them with `ccpr item set {item_id} --parent <epic-id> --milestone <name>`"
        )
    if names_epic:
        return f"ccpr item add: hint: {item_id} has no epic; set one with `ccpr item set {item_id} --parent <epic-id>`"
    if names_milestone:
        return (
            f"ccpr item add: hint: {item_id} has no milestone; "
            f"set one with `ccpr item set {item_id} --milestone <name>`"
        )
    return None


# --------------------------------------------------------------- item show


def _configure_item_show(parser):
    context.add_global_flags(parser)
    parser.add_argument("item_id", metavar="<id>")


def _run_item_show(args):
    ctx, provider = _setup(args)

    item = provider.get_item(args.item_id)
    if args.json:
        print(json.dumps(_item_to_dict(item), indent=2))
    else:
        _print_item(item)
    return context.EXIT_OK


# --------------------------------------------------------------- item list


def _configure_item_list(parser):
    context.add_global_flags(parser)
    parser.add_argument("--epic", metavar="<id>", help="only items whose parent is this epic")
    parser.add_argument("--milestone", metavar="<name>")
    parser.add_argument("--sprint", metavar="<name>")
    parser.add_argument("--state", choices=STATE_CHOICES)


def _run_item_list(args):
    ctx, provider = _setup(args)

    items = provider.list_items(epic=args.epic, milestone=args.milestone, state=args.state, sprint=args.sprint)
    if args.json:
        print(json.dumps([_item_to_dict(item) for item in items], indent=2))
    else:
        print(f"{len(items)} item(s)")
        for item in items:
            _print_item_summary_line(item)
    return context.EXIT_OK


# ---------------------------------------------------------------- item set


def _configure_item_set(parser):
    context.add_global_flags(parser)
    parser.add_argument("item_id", metavar="<id>")
    parser.add_argument("--title", metavar="<title>")
    parser.add_argument("--type", choices=TYPE_CHOICES)
    parser.add_argument("--state", choices=STATE_CHOICES)
    parser.add_argument("--priority", choices=PRIORITY_CHOICES)
    parser.add_argument("--parent", metavar="<id>")
    parser.add_argument("--clear-parent", action="store_true")
    parser.add_argument("--milestone", metavar="<name>")
    parser.add_argument("--clear-milestone", action="store_true")
    parser.add_argument("--sprint", metavar="<name>", help="an existing sprint (see `ccpr sprint list`)")
    parser.add_argument("--clear-sprint", action="store_true")
    parser.add_argument("--source", metavar="<text>")
    parser.add_argument("--clear-source", action="store_true")
    parser.add_argument(
        "--depends-on",
        action="append",
        metavar="<id>",
        help="replace the item's dependencies with these ids (repeat for several)",
    )
    parser.add_argument("--clear-depends-on", action="store_true")
    parser.add_argument("--body-file", metavar="<path>")


def _run_item_set(args):
    ctx, provider = _setup(args)

    if args.clear_parent and args.parent is not None:
        print("ccpr item set: error: --parent and --clear-parent are mutually exclusive", file=sys.stderr)
        return context.EXIT_USAGE_ERROR
    if args.clear_milestone and args.milestone is not None:
        print("ccpr item set: error: --milestone and --clear-milestone are mutually exclusive", file=sys.stderr)
        return context.EXIT_USAGE_ERROR
    if args.clear_sprint and args.sprint is not None:
        print("ccpr item set: error: --sprint and --clear-sprint are mutually exclusive", file=sys.stderr)
        return context.EXIT_USAGE_ERROR
    if args.clear_source and args.source is not None:
        print("ccpr item set: error: --source and --clear-source are mutually exclusive", file=sys.stderr)
        return context.EXIT_USAGE_ERROR

    if args.clear_depends_on and args.depends_on is not None:
        print("ccpr item set: error: --depends-on and --clear-depends-on are mutually exclusive", file=sys.stderr)
        return context.EXIT_USAGE_ERROR

    fields = {}
    if args.title is not None:
        fields["title"] = args.title
    if args.type is not None:
        fields["type"] = args.type
    if args.state is not None:
        fields["state"] = args.state
    if args.priority is not None:
        fields["priority"] = args.priority
    if args.clear_parent:
        fields["parent"] = None
    elif args.parent is not None:
        fields["parent"] = args.parent
    if args.clear_milestone:
        fields["milestone"] = None
    elif args.milestone is not None:
        fields["milestone"] = args.milestone
    if args.clear_sprint:
        fields["sprint"] = None
    elif args.sprint is not None:
        fields["sprint"] = args.sprint
    if args.clear_source:
        fields["source"] = None
    elif args.source is not None:
        fields["source"] = args.source

    if args.clear_depends_on:
        fields["depends_on"] = []
    elif args.depends_on is not None:
        fields["depends_on"] = args.depends_on

    body = _read_body_file(args.body_file, default=None, empty_leaves="nothing written")
    if isinstance(body, int):
        return body
    if body is not None:
        fields["body"] = body

    if not fields:
        print("ccpr item set: error: nothing to update -- pass at least one field flag", file=sys.stderr)
        return context.EXIT_USAGE_ERROR

    claiming = args.state == "in-progress"
    login = provider.acting_login() if claiming else None
    item = provider.update_item(args.item_id, **fields)
    if claiming and login is not None:
        try:
            provider.set_assignee(args.item_id, login)
        except workitems.WorkItemError as exc:
            context.print_error("ccpr item set", f"the item is in-progress but the assignee was not set: {exc}")
            return context.EXIT_ENGINE_ERROR
    if claiming:
        context.print_login_hint("ccpr item set", provider)
    if args.json:
        print(json.dumps(_item_to_dict(item), indent=2))
    else:
        _print_item(item)
    return context.EXIT_OK


# ------------------------------------------------------------ milestone add


def _configure_milestone_add(parser):
    context.add_global_flags(parser)
    parser.add_argument("name", metavar="<name>")
    parser.add_argument("--target", metavar="<YYYY-MM-DD>")
    parser.add_argument("--description", metavar="<text>")


def _run_milestone_add(args):
    ctx, provider = _setup(args)

    milestone = provider.create_milestone(args.name, target=args.target, description=args.description)
    if args.json:
        print(json.dumps(dataclasses.asdict(milestone), indent=2))
    else:
        print(f"{milestone.name}" + (f" (target: {milestone.target})" if milestone.target else ""))
    return context.EXIT_OK


# -------------------------------------------------------- milestone release


def _configure_milestone_release(parser):
    context.add_global_flags(parser)
    parser.add_argument("name", metavar="<name>")


def _run_milestone_release(args):
    ctx, provider = _setup(args)

    milestone = provider.release_milestone(args.name)
    if args.json:
        print(json.dumps(dataclasses.asdict(milestone), indent=2))
    else:
        print(f"{sanitize_for_terminal(milestone.name)} [released]")
    return context.EXIT_OK


# ----------------------------------------------------------- milestone list


def _run_milestone_list(args):
    ctx, provider = _setup(args)

    milestones = provider.list_milestones()
    if args.json:
        print(json.dumps([dataclasses.asdict(m) for m in milestones], indent=2))
    else:
        print(f"{len(milestones)} milestone(s)")
        for milestone in milestones:
            suffix = f" (target: {milestone.target})" if milestone.target else ""
            marker = " [released]" if milestone.released else ""
            print(f"  {milestone.name}{suffix}{marker}")
    return context.EXIT_OK


# --------------------------------------------------------------- shared


def _read_body_file(path_str, *, empty_leaves, default=""):
    """The Markdown body given via `--body-file`, or `default` if none. Returns
    an `int` (exit code) if the file can't be read or is empty or
    whitespace-only, so callers check `isinstance(result, int)` first.
    `empty_leaves` names what the refusal leaves undone ("nothing created").

    Deliberately not restricted to the project directory (an agent calling this
    CLI already has Bash, so a check would stop nothing). Enforced via
    `ccpr.saferead`: symlinks and FIFOs/devices refused, 1 MiB cap.
    """
    if path_str is None:
        return default
    try:
        text = saferead.read_text(path_str, _MAX_BODY_FILE_SIZE)
    except saferead.UnsafeFileReadError as exc:
        context.print_error("ccpr item", f"--body-file {path_str}: {exc}")
        return context.EXIT_USAGE_ERROR
    if text.strip() == "":
        context.print_error("ccpr item", f"--body-file {path_str}: file is empty -- {empty_leaves}")
        return context.EXIT_USAGE_ERROR
    return text


# ------------------------------------------- ask / resolve / accept / reject
# Narrow transitions (`ccpr.engine.itemflow`); who may run which is the hooks' job.


def _print_result(args, item):
    if args.json:
        print(json.dumps(_item_to_dict(item), indent=2))
    else:
        _print_item(item)
    return context.EXIT_OK


def _configure_item_ask(parser):
    context.add_global_flags(parser)
    parser.add_argument("item_id", metavar="<id>")
    parser.add_argument(
        "text", metavar="<question>", help=f"at most {itemflow.MAX_TEXT_LENGTH} characters, kept as one line"
    )


def _run_item_ask(args):
    ctx, provider = _setup(args)
    return _print_result(args, itemflow.ask(provider, args.item_id, args.text))


def _configure_item_note(parser):
    context.add_global_flags(parser)
    parser.add_argument("item_id", metavar="<id>")
    parser.add_argument(
        "text", metavar="<note>", help=f"at most {itemflow.MAX_TEXT_LENGTH} characters, kept as one line"
    )


def _run_item_note(args):
    ctx, provider = _setup(args)
    return _print_result(args, itemflow.note(provider, args.item_id, args.text))


def _configure_item_resolve(parser):
    context.add_global_flags(parser)
    parser.add_argument("item_id", metavar="<id>")


def _run_item_resolve(args):
    ctx, provider = _setup(args)
    return _print_result(args, itemflow.resolve(provider, args.item_id))


def _run_item_accept(args):
    ctx, provider = _setup(args)
    return _print_result(args, itemflow.accept(provider, args.item_id))


def _configure_item_reject(parser):
    context.add_global_flags(parser)
    parser.add_argument("item_id", metavar="<id>")
    parser.add_argument(
        "reason", metavar="<reason>", help=f"at most {itemflow.MAX_TEXT_LENGTH} characters, kept as one line"
    )


def _run_item_reject(args):
    ctx, provider = _setup(args)
    return _print_result(args, itemflow.reject(provider, args.item_id, args.reason))


ITEM_SUBCOMMANDS = (
    context.Subcommand("add", "create a work item", _configure_item_add, _run_item_add),
    context.Subcommand("show", "print one work item", _configure_item_show, _run_item_show),
    context.Subcommand("list", "list work items, optionally filtered", _configure_item_list, _run_item_list),
    context.Subcommand("set", "change fields of a work item", _configure_item_set, _run_item_set),
    context.Subcommand(
        "ask", "record a question on a sprint item and put it back to open", _configure_item_ask, _run_item_ask
    ),
    context.Subcommand(
        "note", "append a dated note at the end of a work item's text", _configure_item_note, _run_item_note
    ),
    context.Subcommand(
        "resolve",
        "in-progress -> resolved (built, waiting for acceptance)",
        _configure_item_resolve,
        _run_item_resolve,
    ),
    context.Subcommand("accept", "resolved -> done", _configure_item_resolve, _run_item_accept),
    context.Subcommand("reject", "resolved -> in-progress, with the reason", _configure_item_reject, _run_item_reject),
)

MILESTONE_SUBCOMMANDS = (
    context.Subcommand("add", "create a milestone", _configure_milestone_add, _run_milestone_add),
    context.Subcommand("list", "list the milestones", context.add_global_flags, _run_milestone_list),
    context.Subcommand("release", "mark a milestone released", _configure_milestone_release, _run_milestone_release),
)
