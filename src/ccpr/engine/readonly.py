"""Git baseline for a `read_only` phase manifest field (see
`ccpr.schema.phase.PhaseManifest.read_only`).

Free of dependencies on `ccpr.engine.runs`/`flow` so both can import it:
they record a baseline when a read-only phase begins, `ccpr.engine.gate`
compares against it.

Compares content, not commit identity: the baseline is a git tree hash of the
working tree outside `.ccpr-state/` and `.claude/agent-memory/`. `HEAD` would break
because a failed gate verdict commits the run file, moving `HEAD` without the tree changing; and
hashing `git status` porcelain only records that a path changed, missing
further edits to an already-dirty file.
"""

import os
import shutil
import uuid
from pathlib import Path

from ..schema.run import ReadOnlyBaseline
from . import gitops

# Directories outside the check: the engine's own state, and the agents' own
# memory (an agent may write it during a read-only phase). Matched as whole path
# components from the project root, so `.claude/agent-memory-evil/` and
# `.claude/agents/` stay inside the check.
_EXCLUDED_DIRS = (".ccpr-state", ".claude/agent-memory")


def _real_index_path(project_root):
    """The absolute path to `project_root`'s own index file.

    `--git-path index`, not the common dir: each linked worktree has its own
    index.
    """
    relative = gitops.run(project_root, ["rev-parse", "--git-path", "index"]).strip()
    return (Path(project_root) / relative).resolve()


def _throwaway_index_path(project_root):
    """A unique, not yet existing index path inside the git dir, so the throwaway
    index never leaves the project (a linked worktree gets its own git dir).
    """
    relative = gitops.run(project_root, ["rev-parse", "--git-path", f"ccpr-index-{uuid.uuid4().hex}"]).strip()
    return (Path(project_root) / relative).resolve()


def _stage_working_tree(project_root, paths, env):
    """Stage into the throwaway index what `paths` (git pathspecs) cover in the
    working tree. The whole project (`.`) goes in with one `git add -A`; a
    narrower scope is listed first and added file by file, because `git add`
    refuses a pathspec that matches nothing.
    """
    exclusions = [":(exclude)" + d for d in _EXCLUDED_DIRS]
    if list(paths) == ["."]:
        gitops.run(project_root, ["add", "-A", "--", ".", *exclusions], env=env)
        return
    listing = gitops.run(
        project_root, ["ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *paths, *exclusions], env=env
    )
    files = [name for name in listing.split("\0") if name]
    if files:
        gitops.run(project_root, ["add", "-A", "--", *files], literal=True, env=env)


def _content_tree_hash(project_root, paths=(".",)):
    """A git tree hash of the current working tree, `.ccpr-state/` and
    `.claude/agent-memory/` excluded (tracked and untracked files, `.gitignore`d
    ones excluded). With `paths` narrower than the whole project only those are
    taken from the working tree; the rest of the tree is the staged or `HEAD`
    state, meaningful only where `paths` is not looked at.

    Uses a throwaway index (`GIT_INDEX_FILE`, a file in the git dir, removed
    on every path) so the caller's staged state is untouched; it is seeded
    from a copy of the real index (else `HEAD`'s tree) only to reuse git's
    stat cache. `git add -A` adds nothing under
    `.ccpr-state/` but does not remove entries the seed already carries, so
    those are stripped with `git rm --cached`. Submodules are recorded as
    gitlinks by `git add -A`; no special case.
    """
    real_index = _real_index_path(project_root)
    temp_index = _throwaway_index_path(project_root)
    env = {**os.environ, "GIT_INDEX_FILE": str(temp_index)}
    try:
        if real_index.is_file():
            shutil.copyfile(real_index, temp_index)
        else:
            try:
                gitops.run(project_root, ["read-tree", "HEAD"], env=env)
            except gitops.GitError:
                # Swallowed for any failure: the seed only affects speed
                # (stat cache), never the `write-tree` hash, so an empty
                # index is always a correct fallback.
                pass
        _stage_working_tree(project_root, paths, env)
        gitops.run(
            project_root,
            ["rm", "--cached", "-r", "-q", "--ignore-unmatch", "--", *_EXCLUDED_DIRS],
            env=env,
        )
        return gitops.run(project_root, ["write-tree"], env=env).strip()
    finally:
        temp_index.unlink(missing_ok=True)
        temp_index.with_name(temp_index.name + ".lock").unlink(missing_ok=True)


def changed_paths(project_root, base, paths, *, excluding=()):
    """The sorted paths under the pathspecs `paths` whose content in the working
    tree differs from `base` (a commit or tree hash): modified, deleted, and
    new untracked files, whether or not committed since. The excluded
    directories never count, even under `"."`; `excluding` adds pathspecs that
    never count either.

    Compares against the same content tree `compute_baseline()` records, so
    ignored files stay invisible.
    """
    working_tree = _content_tree_hash(project_root, paths)
    exclusions = [":(exclude)" + d for d in (*_EXCLUDED_DIRS, *excluding)]
    output = gitops.run(
        project_root, ["diff-tree", "-r", "-z", "--name-only", "--no-renames", base, working_tree, "--", *paths, *exclusions]
    )
    return sorted(path for path in output.split("\0") if path)


# A tree from `write-tree` is a loose, unreachable object that `git gc --prune`
# removes. Each run keeps its baseline trees reachable through refs in this
# namespace (inside the git dir) until the run ends.
_PIN_NAMESPACE = "refs/ccpr/baselines"


def pin(project_root, run_id, tree):
    """Keep `tree` reachable for `run_id`, so garbage collection cannot remove it."""
    gitops.run(project_root, ["update-ref", f"{_PIN_NAMESPACE}/{run_id}/{tree}", tree])


def release(project_root, run_id):
    """Drop every tree `pin()` kept reachable for `run_id`; nothing pinned is fine."""
    prefix = f"{_PIN_NAMESPACE}/{run_id}/"
    refs = gitops.run(project_root, ["for-each-ref", "--format=%(refname)", prefix]).splitlines()
    for ref in refs:
        gitops.run(project_root, ["update-ref", "-d", ref])


def compute_content_base(project_root):
    """The current content tree hash of `project_root`: what an `unchanged`
    check later compares the working tree against.
    """
    return _content_tree_hash(project_root)


def compute_baseline(project_root, phase=""):
    """The current content baseline of `project_root`; `phase` is attached as-is."""
    return ReadOnlyBaseline(phase=phase, tree=_content_tree_hash(project_root))
