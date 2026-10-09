"""Shared project-root detection and `.ccpr-state` path safety.

Used both by `ccpr check` (to look up a project's `ccpr.config.yml`
and `.ccpr-local/` override, see `ccpr.resolver`) and by `ccpr init`
(to know where to write `.claude/`, `.ccpr-local/`, `.ccpr-state/`).
"""

from .errors import EngineError
import importlib.resources
import os
import stat
from pathlib import Path

DOT_CCPR_DIR_NAME = ".ccpr"
STATE_DIRNAME = ".ccpr-state"


def data_root():
    """The directory holding ccpr's shipped runtime data (`agents/`, `recipes/`,
    `phases/`, `orchestrator/`, `hooks/registry.yml`), packaged inside `ccpr`.

    Loaders read it with `pathlib`, so it must be a real filesystem directory;
    a zipped or otherwise virtual package is refused loudly instead of reading
    nothing.
    """
    root = importlib.resources.files("ccpr") / "data"
    if not isinstance(root, Path) or not root.is_dir():
        raise EngineError(f"ccpr's packaged data is not a directory on the filesystem: {root}")
    return root


def detect_project_root(ccpr_root):
    """The parent of `.ccpr/` when ccpr runs as a submodule, else None.

    Only the exact directory name `.ccpr` is recognised; callers fall
    back to `--project` or narrow what they do without a project root.
    """
    return ccpr_root.parent if ccpr_root.name == DOT_CCPR_DIR_NAME else None


class UnsafeStatePathError(EngineError):
    """A ccpr-managed directory (`.ccpr-state/...`, `.ccpr-local/...`) or
    a leaf entry in one is a symlink, or a plain file where a directory
    is expected. Also used outside `.ccpr-state`, despite the name.

    `path` and `reason` are kept separate from the message so callers
    can build a `ccpr.schema.document.Issue` without re-parsing it.
    """

    def __init__(self, path, reason):
        self.path = path
        self.reason = reason
        super().__init__(f"{path}: {reason}")


def verify_dir_chain(root, *parts, create=False):
    """Verify that `root/<parts...>` is reachable without crossing a
    symlink at any step. `root` itself is never checked (see
    `verify_state_dir()`, which documents the rationale and `create`
    semantics). Generic form for managed directories outside
    `.ccpr-state`, e.g. `ccpr.install.layout`'s `.ccpr-local/...`.
    """
    root = Path(root)
    target = root.joinpath(*parts)

    current = root
    for part in parts:
        current = current / part
        try:
            st = os.lstat(current)
        except FileNotFoundError:
            if not create:
                break
            try:
                current.mkdir()
            except FileExistsError:
                pass  # lost a creation race: re-verified by the lstat below
            st = os.lstat(current)
        if stat.S_ISLNK(st.st_mode):
            raise UnsafeStatePathError(current, "refusing a symlinked path")
        if not stat.S_ISDIR(st.st_mode):
            raise UnsafeStatePathError(current, "expected a directory, found something else")
    return target


def verify_state_dir(project_root, *parts, create=False):
    """Verify that `project_root/.ccpr-state/<parts...>` is reachable
    without crossing a symlink from `.ccpr-state` down (inclusive).
    Thin wrapper around `verify_dir_chain()`.

    A leaf-only check (`O_NOFOLLOW`, `is_symlink()`) lets an ancestor
    symlink be followed silently: git can deliver a symlinked
    `.ccpr-state` via a merge, and every read/write would then land
    outside the project. This walks component by component with
    `os.lstat()`, which never follows the link it inspects.

    `project_root` itself is never checked: a symlinked workspace
    directory is a legitimate setup.

    `create=False` (read path): stops at the first missing component;
    an absent `.ccpr-state/runs/` is the caller's "nothing here yet".

    `create=True` (write path): creates each missing component as a
    plain directory and re-verifies it before descending. Plain
    `mkdir(exist_ok=True)` cannot tell a real directory from a symlink
    to one; here nothing is ever created inside a symlinked ancestor,
    since the walk raises first. Losing a creation race is tolerated,
    because the following `lstat()` still verifies what is there.

    Raises `UnsafeStatePathError` on a symlink or on a non-directory
    where a directory is expected. Always returns the full target path,
    whether or not every component exists yet.

    Scope: defends against a *static* symlink delivered by git (clone,
    merge). It is not a TOCTOU guard against a local attacker swapping
    a directory for a symlink between this call and the caller's next
    filesystem operation; the threat model excludes that adversary
    (see docs/adr/0001-write-protection-layers.md, TOCTOU).
    """
    return verify_dir_chain(project_root, STATE_DIRNAME, *parts, create=create)
