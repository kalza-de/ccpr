"""Read-only `Read(...)` permission rules for a directory outside the project."""

import os


def read_rules_for_root(root, project_root):
    """The `Read` allow rules that let a session read below `root`, none when it lies in the project.

    The rule path starts with `/` after `Read(/`, which Claude Code reads as absolute. Reading
    through a symlink needs a rule for the link path and one for its target, so `root` gets its
    resolved path (when it lies outside the project) and, when it differs, the absolute path
    with symlinks kept. That link path gets a rule when it lies outside the project or when its
    target does, so a link inside the project that points outside is covered too; a link that
    stays inside gets none. The paths are put into the rules verbatim: a path with glob
    characters (`*`, `?`, `[`), a comma or a parenthesis is not escaped (Claude Code documents
    no escape syntax), so such a path may leave the rule not matching.
    """
    resolved = os.path.realpath(root)
    plain = os.path.abspath(root)
    target_outside = not _is_inside(resolved, os.path.realpath(project_root))
    candidates = []
    if target_outside:
        candidates.append(resolved)
    if plain != resolved and (target_outside or not _is_inside(plain, os.path.abspath(project_root))):
        candidates.append(plain)
    return [f"Read(/{path}/**)" for path in candidates]


def _is_inside(path, root):
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)
