"""`ccpr cleanup` -- list, or with `--remove` remove, the files of closed runs and closed inbox
entries in one commit of their own. Git history keeps every file; see `ccpr.engine.cleanup` for
what goes and what stays.
"""

import argparse
import json
import shlex

from ..engine import cleanup, gitops
from ..text_safety import sanitize_for_terminal
from . import context

_SHA_LENGTH = 12
_EXPECTED_STAYS = "open runs, open entries, release notes"
_OPEN_RUNS_NOTICE = (
    "a run in a worktree may need `ccpr runs land` after the removal, "
    "and a review of a run without a worktree may have to be done again"
)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="ccpr cleanup",
        description=(
            "List the files of closed runs and closed inbox entries that can go; with --remove delete them in "
            "one commit (git keeps them). Files of open runs, open entries, project documents and release notes "
            "stay."
        ),
    )
    context.add_global_flags(parser)
    parser.add_argument("--remove", action="store_true", help="remove the listed files in one commit")
    return parser


@context.guarded("ccpr cleanup")
def run(argv):
    args = build_parser().parse_args(argv)
    project_root = gitops.project_root(args.project)
    found = cleanup.plan(project_root)
    commit = cleanup.remove(project_root, found) if args.remove and found.removable else None

    if args.json:
        print(json.dumps(_payload(found, commit), indent=2))
    else:
        _print(found, commit)
    return context.EXIT_OK


def _payload(found, commit):
    return {
        "removed": commit is not None,
        "commit": commit,
        "counts": {"runs": len(found.runs), "reports": len(found.reports), "entries": len(found.entries)},
        "files": found.removable,
        "kept": [{"path": k.path, "reason": k.reason, "expected": k.expected} for k in found.kept],
        "open_runs": found.open_runs,
        "rejected_files": found.rejected_count,
    }


def _counts_text(found):
    return f"{len(found.runs)} run files, {len(found.reports)} report files, {len(found.entries)} inbox entries"


def _print(found, commit):
    if not found.removable:
        print("nothing to remove")
    elif commit is not None:
        print(f"removed {_counts_text(found)} in commit {commit[:_SHA_LENGTH]}")
    else:
        print(f"would remove {_counts_text(found)}")
    _print_stays(found)
    if found.open_runs:
        print(f"open runs: {', '.join(found.open_runs)}")
        print(_OPEN_RUNS_NOTICE)
    if commit is not None:
        print(f"undo it with: git revert {commit[:_SHA_LENGTH]}")
        print(f"read a removed file, for example: {read_command(found.removable[0])}")
    elif found.removable:
        print("run `ccpr cleanup --remove` to remove them in one commit; git keeps the files")


def _print_stays(found):
    named = [kept for kept in found.kept if not kept.expected]
    if named:
        print("stays, for a reason:")
        for kept in named:
            print(sanitize_for_terminal(f"  {kept.path}: {kept.reason}"))
    expected = len(found.kept) - len(named)
    if expected:
        print(f"{expected} more files stay as expected ({_EXPECTED_STAYS})")
    if found.rejected_count:
        print(
            f"{found.rejected_count} files in {cleanup.REJECTED_DIR}/ stay: "
            "findings ccpr could not accept, so nobody decided them"
        )


def read_command(path):
    """The shell command that prints a removed file as it was last committed: found through the commit
    that deleted it."""
    escaped = "".join("\\" + char if char in '\\"$`' else char for char in path)
    return f'git show "$(git log -1 --format=%H --diff-filter=D -- {shlex.quote(path)})^:{escaped}"'
