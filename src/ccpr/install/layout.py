"""State directory scaffolding for `ccpr init`.

Creates the directories a project needs so the run-file engine and the
inbox have somewhere to write from the very first run, without
requiring a first write to also create the directory. Each gets a
`.gitkeep` so the (otherwise empty) directory survives a fresh clone.
"""

import os
import stat
from dataclasses import dataclass
from pathlib import Path

from .. import paths as ccpr_paths

# The work-item lock sentinel and atomic-write temp files are transient: never state.
STATE_GITIGNORE = "*.lock\n*.tmp\n"

# Findings agents file in `incoming/` are transient until `ccpr inbox ingest`
# turns them into tracked entries; they must not make the checkout look dirty.
INCOMING_GITIGNORE = "*\n!.gitkeep\n!.gitignore\n"

DIRECTORIES = (
    ".ccpr-custom/recipes",
    ".ccpr-state/runs",
    ".ccpr-state/inbox/incoming",
)


@dataclass
class LayoutResult:
    """Which directories were created/completed vs already present."""

    created: list  # directories that were missing, or missing their .gitkeep
    unchanged: list  # directories that already existed with a .gitkeep
    files: list  # repo-relative paths of the files created (.gitkeep placeholders, the state .gitignore)


def _target_dir(project_root, rel):
    """The directory `rel` resolves to. Every entry is repo content a hostile
    clone or merge can symlink, so all go through
    `ccpr_paths.verify_dir_chain(create=False)` (the symlink-refusing ancestor
    walk) before the plain `mkdir()` in `ensure_layout()`.
    """
    return ccpr_paths.verify_dir_chain(project_root, *Path(rel).parts)


def _ensure_no_follow(path, content):
    """Create `path` with `content` unless a real regular file is already there.
    Returns `True` if created, `False` if it existed.

    Reserved with `O_CREAT | O_EXCL | O_NOFOLLOW`: a plain `touch()` would follow a
    hostile symlink and create or touch a file outside the project. A losing
    race against a concurrent `ccpr init` is not distinguished from a
    pre-existing file; both are re-verified with `os.lstat()`.
    """
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags, 0o666)
    except FileExistsError:
        pass  # something is already there -- verified below, never assumed safe
    else:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        return True

    st = os.lstat(path)
    if stat.S_ISLNK(st.st_mode):
        raise ccpr_paths.UnsafeStatePathError(path, f"refusing a symlinked {path.name}")
    if not stat.S_ISREG(st.st_mode):
        raise ccpr_paths.UnsafeStatePathError(path, "expected a regular file, found something else")
    return False


def ensure_layout(project_root):
    """Create `DIRECTORIES` (with `.gitkeep`) under `project_root`. Idempotent.

    Raises `ccpr_paths.UnsafeStatePathError` if an entry or its `.gitkeep` is,
    or sits behind, a symlink or other unexpected file type.
    """
    created = []
    unchanged = []
    files = []

    for rel in DIRECTORIES:
        dir_path = _target_dir(project_root, rel)
        dir_path.mkdir(parents=True, exist_ok=True)

        if _ensure_no_follow(dir_path / ".gitkeep", ""):
            created.append(rel)
            files.append(f"{rel}/.gitkeep")
        else:
            unchanged.append(rel)

    if _ensure_no_follow(_target_dir(project_root, ".ccpr-state") / ".gitignore", STATE_GITIGNORE):
        files.append(".ccpr-state/.gitignore")

    incoming_gitignore = _target_dir(project_root, ".ccpr-state/inbox/incoming") / ".gitignore"
    if _ensure_no_follow(incoming_gitignore, INCOMING_GITIGNORE):
        files.append(".ccpr-state/inbox/incoming/.gitignore")

    return LayoutResult(created=created, unchanged=unchanged, files=files)
