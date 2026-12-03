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
import uuid
from pathlib import Path

import yaml

from ..schema.run import ReadOnlyBaseline
from . import gitops

# Directories outside the check: the engine's own state, and the agents' own
# memory (an agent may write it during a read-only phase). Matched as whole path
# components from the project root, so `.claude/agent-memory-evil/` and
# `.claude/agents/` stay inside the check.
_EXCLUDED_DIRS = (".ccpr-state", ".claude/agent-memory")


def _throwaway_index_path(project_root):
    """A unique, not yet existing index path inside the git dir, so the throwaway
    index never leaves the project (a linked worktree gets its own git dir).
    """
    relative = gitops.run(project_root, ["rev-parse", "--git-path", f"ccpr-index-{uuid.uuid4().hex}"]).strip()
    return (Path(project_root) / relative).resolve()


def _stage_working_tree(project_root, paths, env):
    """Stage into the throwaway index what `paths` (git pathspecs) cover in the
    working tree, for the whole project and a narrower scope alike: list the
    files first (`ls-files`, which also applies the excluded directories and
    `.gitignore`), then add exactly those. The list goes to git on stdin, so it
    has no argument limit, and is taken literally (`[`, `*`, a leading `:` in a
    file name). Listing also keeps `git add` from seeing an exclude pathspec,
    which it refuses when it names an ignored directory that exists.

    The files `HEAD` holds that `.gitignore` matches are left out of that list:
    `add -A` refuses one under an ignored directory, and
    `_stage_ignored_files_the_real_index_tracks` owns them, deletions included.
    """
    exclusions = [":(exclude)" + d for d in _EXCLUDED_DIRS]
    scope = ["--", *paths, *exclusions]
    names = gitops.run_nul(
        project_root, ["ls-files", "-z", "--cached", "--others", "--exclude-standard", *scope], env=env
    )
    tracked_but_ignored = set(
        gitops.run_nul(project_root, ["ls-files", "-z", "--cached", "--ignored", "--exclude-standard", *scope], env=env)
    )
    names = [name for name in names if name not in tracked_but_ignored]
    if names:
        gitops.run_nul(
            project_root,
            ["add", "-A", "--pathspec-from-file=-", "--pathspec-file-nul"],
            names=names,
            literal=True,
            env=env,
        )


def _is_file_or_link(path):
    """A regular file or a symlink; a directory at the name is not a file, and
    force-adding it would take in the ignored files inside.
    """
    return os.path.islink(path) or os.path.isfile(path)


def _stage_ignored_files_the_real_index_tracks(project_root, paths, env):
    """Stage the files the real index lists although `.gitignore` matches them
    (force-added, maybe never committed): `HEAD` does not hold them and
    `add -A` skips them. Only the names are taken from the real index, never
    its stat data. One that is not a file or link in the working tree (missing, or a
    directory now) is dropped from the throwaway index, so `HEAD`'s copy does not
    stay in the tree: its deletion is seen, and a directory at its name counts as
    that deletion without taking in the ignored files inside.
    """
    exclusions = [":(exclude)" + d for d in _EXCLUDED_DIRS]
    listing = gitops.run_nul(
        project_root,
        ["ls-files", "-z", "--cached", "--ignored", "--exclude-standard", "--", *paths, *exclusions],
    )
    files = [name for name in listing if _is_file_or_link(Path(project_root) / name)]
    present = set(files)
    gone = [name for name in listing if name not in present]
    if gone:
        gitops.run(project_root, ["update-index", "--force-remove", "--", *gone], env=env)
    if files:
        gitops.run(project_root, ["add", "-f", "--", *files], literal=True, env=env)


def _head_is_unborn(project_root):
    """Whether `HEAD` names a branch that has no commit yet: it is a symbolic
    ref and that ref does not exist. A detached `HEAD`, and a ref that exists
    but cannot be read (garbage, a missing object), are not unborn.
    """
    try:
        ref = gitops.run(project_root, ["symbolic-ref", "-q", "HEAD"])
    except gitops.GitError:
        return False
    listed = gitops.run(project_root, ["for-each-ref", "--format=%(refname)", "--", ref]).splitlines()
    loose_path = Path(project_root) / gitops.run(project_root, ["rev-parse", "--git-path", ref])
    return ref not in listed and not os.path.lexists(loose_path)


def _seed_from_head(project_root, env):
    """Fill the throwaway index with `HEAD`'s tree; leave it empty before the
    first commit (an unborn branch). `read-tree` records no stat data, so git
    re-hashes every entry instead of trusting a stat match. Any other failure
    to read `HEAD`'s tree raises `GitError`: an empty seed would give a
    different baseline without a word.
    """
    try:
        gitops.run(project_root, ["read-tree", "HEAD"], env=env)
    except gitops.GitError:
        if not _head_is_unborn(project_root):
            raise


def _content_tree_hash(project_root, paths=(".",)):
    """A git tree hash of the current working tree, `.ccpr-state/` and
    `.claude/agent-memory/` excluded (tracked and untracked files; untracked
    files that `.gitignore` matches are left out). With `paths` narrower than
    the whole project only those are taken from the working tree; the rest of
    the tree is `HEAD`'s, so the hash is meaningful only where `paths` is
    looked at.

    Uses a throwaway index (`GIT_INDEX_FILE`, a file in the git dir, removed
    on every path) so the caller's staged state is untouched. It starts from
    `HEAD`'s tree, so tracked files that `.gitignore` matches stay in and an
    edit to one is seen; `read-tree` leaves the stat data zeroed, so nothing
    rests on mtimes, which a guard must not. It is never seeded from the real
    index: its stat cache can take a same-size edit made within the same
    second for unchanged; only the names of the ignored files it tracks (force-added,
    maybe uncommitted) are staged on top. Entries of the excluded directories that come from
    `HEAD` are dropped again. Submodules are recorded as gitlinks by
    `git add -A`; no special case.
    """
    temp_index = _throwaway_index_path(project_root)
    env = {"GIT_INDEX_FILE": str(temp_index)}
    try:
        _seed_from_head(project_root, env)
        _stage_working_tree(project_root, paths, env)
        _stage_ignored_files_the_real_index_tracks(project_root, paths, env)
        gitops.run(
            project_root,
            ["rm", "-r", "--cached", "--ignore-unmatch", "-q", "--", *_EXCLUDED_DIRS],
            literal=True,
            env=env,
        )
        return gitops.run(project_root, ["write-tree"], env=env).strip()
    finally:
        temp_index.unlink(missing_ok=True)
        temp_index.with_name(temp_index.name + ".lock").unlink(missing_ok=True)


# What a protected path's content id is when the file is gone.
DELETED = "deleted"
CONFIG_PATH = "ccpr.config.yml"

_NO_BLOB = "0" * 40

# What sets the measure of a run, the one list every protection starts from: the project-local
# recipes and phases, the project config and the constitution. A phase with subagents must leave
# it alone unless its manifest's `may_change` says otherwise (a read-only phase leaves the whole
# project alone and needs no extra check); landing and the sprint runner refuse it, plus more
# (`sprintrun.is_protected_path`).
DEFAULT_UNCHANGED_PATHS = (".ccpr-custom/", "ccpr.config.yml", ".claude/rules/constitution.md")


def exclude_pathspec(pathspec):
    """The git exclude form of `pathspec`: a `:(glob)` pathspec keeps its glob matching."""
    if pathspec.startswith(":(glob)"):
        return ":(exclude,glob)" + pathspec[len(":(glob)") :]
    return f":(exclude){pathspec}"


def changed_path_ids(project_root, base, paths, *, excluding=(), merged_from=None):
    """`{path: content id}` for the paths under the pathspecs `paths` whose content in the working
    tree differs from `base` (a commit or tree hash): modified, deleted, and new untracked files,
    whether or not committed since. The id is the working tree's blob id, `DELETED` for a file that
    is gone. The excluded directories never count, even under `"."`; `excluding` adds pathspecs
    that never count either.

    With `merged_from` (a commit or tree hash) a path counts only if it differs from
    `merged_from` as well: what a merge brought in from there is not a change.

    Compares against the same content tree `compute_baseline()` records, so
    ignored files stay invisible.
    """
    working_tree = _content_tree_hash(project_root, paths)
    exclusions = [exclude_pathspec(d) for d in (*_EXCLUDED_DIRS, *excluding)]

    def differing_from(tree):
        fields = gitops.run_nul(
            project_root,
            ["diff-tree", "-r", "-z", "--raw", "--no-renames", tree, working_tree, "--", *paths, *exclusions],
        )
        ids = {}
        for meta, path in zip(fields[0::2], fields[1::2], strict=True):
            new_blob = meta.split()[3]
            ids[path] = DELETED if new_blob == _NO_BLOB else new_blob
        return ids

    changed = differing_from(base)
    if merged_from is not None:
        brought_in = differing_from(merged_from)
        changed = {path: id_ for path, id_ in changed.items() if path in brought_in}
    return changed


def _blob_in_tree(project_root, tree, path):
    """The blob id of `path` in `tree`, `None` when the tree has no such file."""
    entries = gitops.run_nul(project_root, ["ls-tree", "-z", tree, "--", path], literal=True)
    return entries[0].split()[2] if entries else None


def _config_mapping(text):
    """`text` loaded as a YAML mapping without its top-level `ccpr_version`, or `None` when it is not a mapping."""
    loaded = yaml.safe_load(text)
    return loaded if isinstance(loaded, dict) else None


def config_pin_only_ids(project_root, base, changed):
    """The part of `changed` (`changed_path_ids()`'s result) that is `ccpr.config.yml` differing from `base`
    only in its top-level `ccpr_version` (what `ccpr config pin-version` writes). Both versions are read as
    YAML mappings, so comments and formatting do not count; the key added or given a new value passes, the
    key removed does not. A file that cannot be read or parsed, or is not a mapping, is not in the result.
    """
    blob = changed.get(CONFIG_PATH)
    if blob is None or blob == DELETED:
        return {}
    try:
        base_blob = _blob_in_tree(project_root, base, CONFIG_PATH)
        if base_blob is None:
            return {}
        current = _config_mapping(gitops.run(project_root, ["cat-file", "blob", blob]))
        before = _config_mapping(gitops.run(project_root, ["cat-file", "blob", base_blob]))
        if current is None or before is None or "ccpr_version" not in current:
            return {}
        current.pop("ccpr_version")
        before.pop("ccpr_version", None)
        return {CONFIG_PATH: blob} if current == before else {}
    except (gitops.GitError, yaml.YAMLError, UnicodeError):
        return {}


def changed_paths(project_root, base, paths, *, excluding=(), merged_from=None):
    """The sorted paths of `changed_path_ids()`."""
    return sorted(changed_path_ids(project_root, base, paths, excluding=excluding, merged_from=merged_from))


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
