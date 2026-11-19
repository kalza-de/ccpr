"""Output documents of the old layout: ccpr's own step outputs lay under `docs/`
before they moved to `.ccpr-docs/`. A project's own files under `docs/` are not
ccpr's and stay: only the fixed project documents and the files named after a
run of this project (`<run-id>-...`) count.
"""

import os
import re
import shlex
from pathlib import Path

from ..errors import EngineError
from . import gitops
from .runs import RUNS_SUBDIR

NEW_DOCS_DIR = ".ccpr-docs"
PROJECT_DOCUMENTS = frozenset(
    f"{name}.md"
    for name in (
        "discovery",
        "concept",
        "validation",
        "architecture",
        "security",
        "ux",
        "stack",
        "plan",
        "sprint",
        "qa",
    )
)
RUN_OUTPUT_DIRS = ("reviews", "retros", "bugfix", "releases")
_LEGACY_PATH = re.compile(r"^docs/(project|" + "|".join(RUN_OUTPUT_DIRS) + r")/")


class LegacyOutputsError(EngineError):
    """The project still holds ccpr output files under the old `docs/` directories."""


def is_legacy_path(path):
    """Whether `path` (project-relative, `/`-separated) lies in one of the old output directories."""
    return _LEGACY_PATH.match(path) is not None


def _file_names(directory):
    try:
        with os.scandir(directory) as entries:
            return sorted(entry.name for entry in entries if not entry.is_dir(follow_symlinks=False))
    except OSError:
        return []


def _run_ids(project_root):
    return {name[: -len(".md")] for name in _file_names(Path(project_root) / RUNS_SUBDIR) if name.endswith(".md")}


def find_legacy_outputs(project_root):
    """The project-relative paths of ccpr's own files of the old layout that exist, sorted."""
    root = Path(project_root)
    found = [f"docs/project/{name}" for name in _file_names(root / "docs" / "project") if name in PROJECT_DOCUMENTS]
    run_prefixes = tuple(f"{run_id}-" for run_id in _run_ids(root))
    if run_prefixes:
        for directory in RUN_OUTPUT_DIRS:
            found += [
                f"docs/{directory}/{name}"
                for name in _file_names(root / "docs" / directory)
                if name.startswith(run_prefixes)
            ]
    return sorted(found)


def _move_commands(project_root, legacy):
    """One command per old directory and tracking state, each moving its files to `.ccpr-docs/`."""
    groups = {}
    for path in legacy:
        directory, _, _ = path.rpartition("/")
        mover = "git mv" if gitops.is_tracked(project_root, path) else "mv"
        groups.setdefault((directory, mover), []).append(path)
    commands = []
    for (directory, mover), paths in groups.items():
        target = f"{NEW_DOCS_DIR}/{directory.removeprefix('docs/')}"
        sources = " ".join(shlex.quote(path) for path in paths)
        commands.append(f"`mkdir -p {target} && {mover} {sources} {target}/`")
    return commands


def legacy_outputs_message(project_root, declared_paths):
    """What to move when ccpr's files of the old layout exist, else `None`.

    A phase, step or criterion that itself declares a path of the old layout (a project's own
    recipe) is not checked: its documents are where it says.
    """
    if any(is_legacy_path(path) for path in declared_paths):
        return None
    legacy = find_legacy_outputs(project_root)
    if not legacy:
        return None
    return (
        f"ccpr's documents of the old layout are still under docs/ ({', '.join(legacy)}); ccpr keeps them under "
        f"{NEW_DOCS_DIR}/ now -- move them: " + " ; ".join(_move_commands(project_root, legacy))
    )


def refuse_legacy_outputs(project_root, declared_paths):
    """Raise `LegacyOutputsError` with `legacy_outputs_message()` when there is one."""
    message = legacy_outputs_message(project_root, declared_paths)
    if message is not None:
        raise LegacyOutputsError(message)
