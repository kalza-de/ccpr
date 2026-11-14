"""`ccpr inbox` (read-only), `ccpr inbox ingest`, `ccpr inbox mark-seen`,
`ccpr inbox note` and `ccpr inbox resolve` -- the drop zone for findings an agent
makes outside its own assignment (see `ccpr.engine.inbox`). Only `ingest`,
`mark-seen`, `note` and `resolve` write. The inbox is
project-wide, so no run selection is needed.
"""

import dataclasses
import json

from ..engine import inbox as inbox_mod
from ..text_safety import sanitize_for_terminal
from . import context


def build_parser():
    return context.build_group_parser(
        "ccpr inbox",
        "Without a subcommand: list the inbox entries. Findings an agent made outside its assignment "
        "arrive as files and are closed with `resolve`.",
        SUBCOMMANDS,
        default=context.Subcommand(None, None, _configure_show, _run_show),
    )


@context.guarded("ccpr inbox")
def run(argv):
    return context.run_group(build_parser(), argv)


def _configure_show(parser):
    context.add_global_flags(parser)
    parser.add_argument("--all", action="store_true", help="show entries of every status, not just open")


def _run_show(args):
    ctx = context.build_context(project=args.project)

    counts = inbox_mod.counts(ctx.project_root)
    status_filter = None if args.all else "open"
    entries = inbox_mod.list_entries(ctx.project_root, status=status_filter)

    notes = {e.fingerprint: inbox_mod.entry_notes(ctx.project_root, e.fingerprint) for e in entries}

    if args.json:
        payload = []
        for entry in entries:
            item = dataclasses.asdict(entry)
            if notes[entry.fingerprint]:
                item["notes"] = notes[entry.fingerprint]
            payload.append(item)
        print(json.dumps({"counts": counts, "entries": payload}, indent=2))
    else:
        print(f"inbox: open={counts['open']} high={counts['high']} new={counts['new']}")
        if warning := inbox_mod.unreadable_notice(counts):
            print(warning)
        if warning := inbox_mod.invalid_notice(counts):
            print(warning)
        if notice := inbox_mod.incoming_notice(counts):
            print(notice)
        for entry in entries:
            line = f"  [{entry.severity}] {entry.kind} {entry.location}: {entry.summary} ({entry.status})"
            print(sanitize_for_terminal(line))
            for note in notes[entry.fingerprint]:
                print(sanitize_for_terminal(f"    {note}"))

    return context.EXIT_OK


def _configure_note(parser):
    context.add_global_flags(parser)
    parser.add_argument("entry_id", help="the entry id, as listed by `ccpr inbox --json` (`fingerprint`)")
    parser.add_argument("text", help="the note, folded to one line")


def _run_note(args):
    if not args.text.strip():
        raise context.UsageError("the note must not be empty")

    ctx = context.build_context(project=args.project)

    inbox_mod.add_note(ctx.project_root, args.entry_id, args.text)

    if args.json:
        print(
            json.dumps(
                {"entry": args.entry_id, "notes": inbox_mod.entry_notes(ctx.project_root, args.entry_id)}, indent=2
            )
        )
    else:
        print(sanitize_for_terminal(f"inbox: {args.entry_id} note added"))

    return context.EXIT_OK


def _run_ingest(args):
    ctx = context.build_context(project=args.project)

    result = inbox_mod.ingest(ctx.project_root)

    if args.json:
        payload = {
            "created": [o.entry_id for o in result.created],
            "duplicates": [o.entry_id for o in result.duplicates],
            "rejected": [{"name": o.name, "reason": o.reason} for o in result.rejected],
            "skipped": [{"name": o.name, "reason": o.reason} for o in result.skipped],
        }
        print(json.dumps(payload, indent=2))
    elif not result.outcomes:
        print("ingest: nothing incoming")
    else:
        for outcome in result.outcomes:
            print(f"ingest: {outcome.name}: {outcome.status}" + (f" ({outcome.reason})" if outcome.reason else ""))

    # Loud on purpose: a rejected file moved out of incoming/ and nobody sees it unless the caller notices.
    return context.EXIT_ENGINE_ERROR if result.rejected else context.EXIT_OK


def _run_mark_seen(args):
    ctx = context.build_context(project=args.project)

    inbox_mod.mark_seen(ctx.project_root)

    if args.json:
        print(json.dumps({"marked_seen": True}, indent=2))
    else:
        print("inbox marked as seen")

    return context.EXIT_OK


def _configure_resolve(parser):
    context.add_global_flags(parser)
    parser.add_argument("entry_id", help="the entry id, as listed by `ccpr inbox --json` (`fingerprint`)")
    outcome = parser.add_mutually_exclusive_group(required=True)
    outcome.add_argument("--ref", help="convert: the work-item id or commit hash the finding became")
    outcome.add_argument("--reject", metavar="REASON", help="reject: why the finding needs no action")


def _run_resolve(args):
    text = args.ref if args.ref is not None else args.reject
    if not text.strip():
        raise context.UsageError("--ref/--reject need a non-empty value")

    ctx = context.build_context(project=args.project)

    if args.ref is not None:
        entry = inbox_mod.set_status(ctx.project_root, args.entry_id, "converted", reference=args.ref.strip())
    else:
        entry = inbox_mod.set_status(ctx.project_root, args.entry_id, "rejected", reason=args.reject.strip())

    if args.json:
        print(
            json.dumps(
                {
                    "entry": entry.fingerprint,
                    "status": entry.status,
                    "reference": entry.reference,
                    "reason": entry.reason,
                },
                indent=2,
            )
        )
    else:
        print(sanitize_for_terminal(f"inbox: {entry.fingerprint} {entry.status} ({entry.reference or entry.reason})"))

    return context.EXIT_OK


SUBCOMMANDS = (
    context.Subcommand(
        "ingest",
        "turn the files in the incoming folder into inbox entries and commit them",
        context.add_global_flags,
        _run_ingest,
    ),
    context.Subcommand(
        "mark-seen",
        "record that the inbox was looked at (a local marker, not committed)",
        context.add_global_flags,
        _run_mark_seen,
    ),
    context.Subcommand(
        "note",
        "append a dated note to an open entry; the engine commits it",
        _configure_note,
        _run_note,
    ),
    context.Subcommand(
        "resolve",
        "close an entry as converted (--ref) or rejected (--reject); the decision is recorded and committed by the engine",
        _configure_resolve,
        _run_resolve,
    ),
)
