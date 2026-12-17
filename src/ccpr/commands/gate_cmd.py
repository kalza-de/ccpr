"""`ccpr gate` -- evaluate the current gate (a phase's exit criteria, or the
recipe's definition of done) and, once every criterion has a definite
pass/fail, record the verdict.

`--judge <criterion-id>=pass|fail[:note]` judges a `pending` criterion, but
not a `manual` one: those are the human's, so `ccpr gate-manual` (the same
handler with `allow_manual_judge`, behind its own ask rule) takes them. With
a TTY and no `--non-interactive`, a pending `manual` criterion is also
offered as a y/n prompt in both commands; `review` criteria never are (they
need an agent's judgement).

`--full` runs every command criterion even where `skip_unchanged_commands` would skip it.

`--list` prints the id and type of each criterion of the due gate and runs
nothing; a `--judge` for an id the gate does not have, and a manual
`--judge`, are refused from the same list, before any criterion runs.

Without any `--judge`, pending criteria just print the report (a status
query, exit 0). With at least one `--judge`, every pending criterion must end
up judged in that one call and every judged id must be pending; otherwise
nothing is recorded and the call fails with a usage error.
"""

import argparse
import json
import sys

from ..engine import gate as gate_mod
from ..engine import landing
from . import context, render

_JUDGE_RE_STATUSES = ("pass", "fail")


class _JudgeSyntaxError(ValueError):
    pass


def _parse_judge(value):
    """`"<criterion-id>=pass|fail[:note]"` -> `(criterion_id, passed, note)`."""
    if "=" not in value:
        raise _JudgeSyntaxError(f"{value!r}: expected '<criterion-id>=pass|fail[:note]'")
    criterion_id, _, rest = value.partition("=")
    if not criterion_id:
        raise _JudgeSyntaxError(f"{value!r}: missing criterion id before '='")
    status, _, note = rest.partition(":")
    if status not in _JUDGE_RE_STATUSES:
        raise _JudgeSyntaxError(f"{value!r}: status must be 'pass' or 'fail', got {status!r}")
    return criterion_id, status == "pass", note


def _prompt_yes_no(prompt):
    answer = input(f"{prompt} [y/n]: ").strip().lower()
    return answer in ("y", "yes")


@context.guarded("ccpr gate")
def run(argv):
    return _run(argv, "ccpr gate")


@context.guarded("ccpr gate-manual")
def run_manual(argv):
    return _run(argv, "ccpr gate-manual")


def _run(argv, prog):
    allow_manual_judge = prog == "ccpr gate-manual"
    parser = argparse.ArgumentParser(prog=prog)
    context.add_global_flags(parser)
    parser.add_argument(
        "--judge",
        action="append",
        default=[],
        metavar="<criterion-id>=pass|fail[:note]",
        help="record a judgement for a pending criterion (repeatable)"
        + ("" if allow_manual_judge else "; manual criteria need `ccpr gate-manual`"),
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="print the id and type of each criterion of the due gate and run nothing",
    )
    parser.add_argument(
        "--non-interactive",
        action="store_true",
        help="never prompt for a pending manual criterion, even in a TTY",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="run every command criterion, even one `skip_unchanged_commands` would skip",
    )
    args = parser.parse_args(argv)

    if args.list and args.judge:
        context.print_error(prog, "--list cannot be combined with --judge; nothing recorded")
        return context.EXIT_USAGE_ERROR

    judgements = {}
    for raw in args.judge:
        try:
            criterion_id, passed, note = _parse_judge(raw)
        except _JudgeSyntaxError as exc:
            context.print_error(prog, exc)
            return context.EXIT_USAGE_ERROR
        judgements[criterion_id] = (passed, note)

    ctx = context.build_context(project=args.project)
    run_id = context.resolve_run_id_for_change(ctx, args.run)
    if args.list:
        _print_criterion_list(gate_mod.list_criteria(ctx.resolution, ctx.project_root, run_id, ctx.config), args.json)
        return context.EXIT_OK

    if judgements:
        listed = gate_mod.list_criteria(ctx.resolution, ctx.project_root, run_id, ctx.config)
        listed_ids = [c.id for c in listed]
        unknown = [criterion_id for criterion_id in judgements if criterion_id not in listed_ids]
        if unknown:
            context.print_error(
                prog,
                f"--judge for {', '.join(unknown)}: not a criterion of this gate "
                f"(criteria: {', '.join(listed_ids)}); nothing recorded",
            )
            return context.EXIT_USAGE_ERROR
        manual_judged = [c.id for c in listed if c.type == "manual" and c.id in judgements]
        if manual_judged and not allow_manual_judge:
            context.print_error(
                prog,
                f"--judge for {', '.join(manual_judged)}: a manual criterion is the human's to judge; "
                "use `ccpr gate-manual` with the full --judge set; nothing recorded",
            )
            return context.EXIT_USAGE_ERROR

    evaluation = gate_mod.evaluate(ctx.resolution, ctx.project_root, run_id, ctx.config, force_full=args.full)
    report = evaluation.report

    interactive = sys.stdin.isatty() and not args.non_interactive
    for criterion in report.criteria:
        if criterion.status != "pending" or criterion.id in judgements:
            continue
        if criterion.type == "manual" and interactive:
            passed = _prompt_yes_no(f"{criterion.id}: {criterion.detail}")
            judgements[criterion.id] = (passed, criterion.detail)

    pending_ids = {c.id for c in report.criteria if c.status == "pending"}
    still_pending = [c.id for c in report.criteria if c.status == "pending" and c.id not in judgements]
    if args.judge:
        not_pending = [criterion_id for criterion_id in judgements if criterion_id not in pending_ids]
        if not_pending:
            context.print_error(
                prog,
                f"--judge for {', '.join(not_pending)}: no such pending criterion in this gate; nothing recorded",
            )
            return context.EXIT_USAGE_ERROR
        if still_pending:
            _print_report(report, args.json)
            context.print_error(
                prog,
                f"still pending: {', '.join(still_pending)}. All pending criteria must be judged in one "
                "call (repeat --judge); nothing recorded",
            )
            return context.EXIT_USAGE_ERROR
    elif still_pending:
        _print_report(report, args.json)
        return context.EXIT_OK

    final_report = gate_mod.record(evaluation, ctx.config, judgements)
    _print_report(final_report, args.json)
    return context.EXIT_OK if final_report.verdict == "passed" else context.EXIT_ENGINE_ERROR


def _print_criterion_list(criteria, as_json):
    if as_json:
        print(json.dumps([{"id": c.id, "type": c.type} for c in criteria], indent=2))
        return
    for criterion in criteria:
        print(f"{criterion.id} {criterion.type}")


def _print_report(report, as_json):
    if as_json:
        print(json.dumps(render.gate_report_to_dict(report), indent=2))
        return

    print(f"gate: {report.recipe} / {report.scope} / {report.phase} (attempt {report.attempt})")
    for criterion in report.criteria:
        print(f"  {render.criterion_line(criterion)}")
    print(f"verdict: {report.verdict or 'pending'}")
    print(f"inbox: open={report.inbox['open']} high={report.inbox['high']} new={report.inbox['new']}")
    if report.closed:
        if report.handoff:
            print(f"run closed: {report.result} (handoff: {report.handoff})")
        else:
            print(f"run closed: {report.result}")
        if report.worktree_close is not None:
            print("\n".join(landing.closure_lines(report.worktree_close)))
