"""Whether a command criterion already passed in this run on the tree it would run on again.

A passed phase gate records, per command name, the command line and the content tree it ran on
(`RunState.command_passes`). `earlier_pass` answers whether the working tree of `root` still equals that tree
apart from what the engine itself writes: other runs' own outputs, `.ccpr-state/` and the agents' memory.
Any doubt, including a git failure, is no earlier pass, so the command runs.
"""

from ..schema.run import CommandPass
from . import gitops, landing, readonly


def tree_before(root):
    """The content tree of `root` now: what a command about to run there sees."""
    return readonly.compute_baseline(root).tree


def pass_record(root, command_line, tree, phase, attempt):
    """The `CommandPass` of `command_line` having passed on `tree`, at the current commit of `root`."""
    commit = gitops.run(root, ["rev-parse", "HEAD"]).strip()
    return CommandPass(command=command_line, tree=tree, commit=commit, phase=phase, attempt=attempt)


def earlier_pass(run_state, name, command_line, root):
    """The recorded pass of command `name` when it ran `command_line` on a tree equal to the one of `root`
    now, else `None`.
    """
    recorded = run_state.command_passes.get(name)
    if recorded is None or recorded.command != command_line:
        return None
    try:
        changed = readonly.changed_path_ids(root, recorded.tree, ["."], excluding=landing.OUTPUTS_OF_OTHER_RUNS)
    except Exception:  # noqa: BLE001 -- any failure to compare means the command runs
        return None
    return None if changed else recorded
