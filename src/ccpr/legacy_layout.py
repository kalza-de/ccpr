"""The project directory a former ccpr version used and the refusal that moves it.

Neutral module (imports only the standard library and `ccpr.errors`) so the resolver, the
engine commands, `init` and the hooks can share one check and one message.
"""

import os
from pathlib import Path

from .errors import EngineError

LEGACY_LOCAL_DIR = ".ccpr-local"
CUSTOM_DIR = ".ccpr-custom"
EMPTY_PLACEHOLDER = f"{CUSTOM_DIR}/recipes/.gitkeep"


def legacy_counterpart(path):
    """The `.ccpr-local/` path a `.ccpr-custom/` path was moved from, or `None` for any other path."""
    prefix = CUSTOM_DIR + "/"
    if not path.startswith(prefix):
        return None
    return f"{LEGACY_LOCAL_DIR}/{path[len(prefix) :]}"


class LegacyLayoutError(EngineError):
    """The project still has the old `.ccpr-local/` directory."""


def legacy_local_dir_message(project_root):
    """What to do about a leftover `.ccpr-local`, or `None` when the project has none."""
    root = Path(project_root)
    if not os.path.lexists(root / LEGACY_LOCAL_DIR):
        return None
    if os.path.lexists(root / CUSTOM_DIR):
        return (
            f"{LEGACY_LOCAL_DIR} still exists next to {CUSTOM_DIR}: ccpr reads only {CUSTOM_DIR} now -- "
            f"both exist, so move the files of {LEGACY_LOCAL_DIR} into {CUSTOM_DIR} (git mv) and remove {LEGACY_LOCAL_DIR}"
        )
    return (
        f"{LEGACY_LOCAL_DIR} is the old name of the project's own recipes and phases, ccpr reads {CUSTOM_DIR} now "
        f"-- run `git mv {LEGACY_LOCAL_DIR} {CUSTOM_DIR}`, or `mv {LEGACY_LOCAL_DIR} {CUSTOM_DIR}` if git does not track it"
    )


def refuse_legacy_local_dir(project_root):
    """Raise `LegacyLayoutError` when the project has a `.ccpr-local`."""
    message = legacy_local_dir_message(project_root)
    if message is not None:
        raise LegacyLayoutError(message)
