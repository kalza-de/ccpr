"""The session id from a hook payload or `CCPR_SESSION_ID`: untrusted text that
ends up as a file name (the session -> run binding), so it is checked against an
allowlist, which cannot miss a character class the way a blocklist can.

A neutral top-level module: `engine/`, `commands/` and `hooks/` all need it and
none may import another's package for it.
"""

import re

from .errors import EngineError

MAX_SESSION_ID_LENGTH = 128
_SAFE_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


class UnsafeSessionId(EngineError, ValueError):
    """Raised by `sanitize_session_id()` for anything but a safe token."""


def sanitize_session_id(session_id):
    """`session_id` if it is a safe path-component token (letters, digits, `_`,
    `-`; 1..MAX_SESSION_ID_LENGTH), else `UnsafeSessionId`; callers turn that
    into a block.
    """
    if not isinstance(session_id, str):
        raise UnsafeSessionId(
            f"session_id must be a string, got {type(session_id).__name__}"
        )
    if not 1 <= len(session_id) <= MAX_SESSION_ID_LENGTH:
        raise UnsafeSessionId("session_id is empty or exceeds the maximum length")
    if not _SAFE_SESSION_ID_RE.fullmatch(session_id):
        raise UnsafeSessionId(
            f"session_id contains characters outside [A-Za-z0-9_-]: {session_id!r}"
        )
    return session_id
