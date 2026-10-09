"""Shared stdlib-urllib plumbing for talking to a self-hosted work-item
tracker over HTTP. Guarantees for every caller: a redirect is never
followed with the token attached, and the token never leaks into an error
message. Stdlib only, by design (see `ccpr.engine.workitems.youtrack`).
"""

from ...errors import EngineError
import json
import urllib.error
import urllib.request

from ...text_safety import sanitize_for_terminal

DEFAULT_TIMEOUT_SECONDS = 10

# Caps memory use before json.loads() sees a hostile body; far above any
# legitimate single-issue/bundle response.
MAX_RESPONSE_BYTES = 16 * 1024 * 1024

# An error body is tracker-controlled text (see ccpr.text_safety); a
# human-readable failure reason is never legitimately large.
_MAX_ERROR_DESCRIPTION_LENGTH = 300


def _error_description(exc, *, token):
    """The tracker's `error_description` from a JSON error body (YouTrack's
    error shape), length-capped and passed through `sanitize_for_terminal()`;
    `None` if there is none.

    Never raises (best-effort context for an already failing request). Drops a
    description containing `token` verbatim: the tracker controls this text.
    """
    try:
        raw = exc.read(MAX_RESPONSE_BYTES + 1)
    except Exception:
        return None
    if not raw or len(raw) > MAX_RESPONSE_BYTES:
        return None
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, RecursionError, UnicodeDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    description = payload.get("error_description")
    if not isinstance(description, str) or not description:
        return None
    if token and token in description:
        return None
    return sanitize_for_terminal(description[:_MAX_ERROR_DESCRIPTION_LENGTH])


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuses every redirect. The default opener would re-send the
    `Authorization: Bearer` header to whatever host `Location` names, letting a
    malicious or MITM'd tracker harvest the token. A refused redirect surfaces
    as an HTTP-code failure in `request_json()`.
    """

    def redirect_request(self, *args, **kwargs):
        return None


class TransportError(EngineError):
    """A call to the tracker failed (network, unexpected status, malformed
    token): treat as "not reachable/usable right now". Never carries the token.
    """


class NotFoundError(TransportError):
    """The tracker responded 404 Not Found."""


class AuthError(TransportError):
    """The tracker responded 401 Unauthorized or 403 Forbidden."""


def request_json(url, *, token, method="GET", body=None, timeout=DEFAULT_TIMEOUT_SECONDS):
    """One HTTP request with a bearer token; returns the parsed JSON body, or
    `None` for an empty body. A given `body` is JSON-encoded.

    Raises `NotFoundError` (404), `AuthError` (401/403) and `TransportError`
    for everything else: other statuses, network errors, a malformed token
    (http.client's header guard raises a `ValueError` embedding the raw value;
    never surfaced), a body over `MAX_RESPONSE_BYTES`, or a non-JSON body
    (including `RecursionError` from deeply nested JSON). The JSON parse has
    its own `try` so a decode `ValueError` is not misreported as a token error.

    HTTP-status errors append the tracker's `error_description` when present
    (see `_error_description()`).
    """
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"

    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    opener = urllib.request.build_opener(NoRedirectHandler)

    try:
        with opener.open(request, timeout=timeout) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        description = _error_description(exc, token=token)
        suffix = f" -- {description}" if description else ""
        if exc.code == 404:
            raise NotFoundError(f"{method} {url}: HTTP 404{suffix}") from exc
        if exc.code in (401, 403):
            raise AuthError(f"{method} {url}: authentication failed (HTTP {exc.code}){suffix}") from exc
        raise TransportError(f"{method} {url}: HTTP {exc.code}{suffix}") from exc
    except urllib.error.URLError as exc:
        raise TransportError(f"{method} {url}: unreachable -- {exc.reason}") from exc
    except OSError as exc:
        raise TransportError(f"{method} {url}: unreachable -- {exc}") from exc
    except ValueError as exc:
        raise TransportError(
            f"{method} {url}: the resolved token contains a character that isn't valid in an HTTP header"
        ) from exc

    if len(raw) > MAX_RESPONSE_BYTES:
        raise TransportError(f"{method} {url}: response exceeded {MAX_RESPONSE_BYTES} bytes -- refusing to read it")

    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, RecursionError) as exc:
        raise TransportError(f"{method} {url}: response body is not valid JSON ({exc})") from exc
