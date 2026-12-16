"""The check every reader and writer of `.claude/` runs first.

`.claude` and `.claude/agents` are directories ccpr writes into and reads
from. A symlink at either (outside the project, into it, or dangling) would
send those reads, writes and stale-copy removals elsewhere, and a leaf-only
check of the file itself does not see it. Every link is refused, also one that
points into the project, like `.ccpr-state` and `.ccpr-custom`.
"""

from ccpr.paths import verify_dir_chain

CLAUDE_DIRNAME = ".claude"


def verify_claude_dir(project_root, *parts):
    """`project_root/.claude/<parts...>`, checked component by component. Raises
    `UnsafeStatePathError` (naming the path) on a symlink or on a non-directory
    at `.claude` or at any of `parts`; a missing component is fine.
    """
    return verify_dir_chain(project_root, CLAUDE_DIRNAME, *parts)
