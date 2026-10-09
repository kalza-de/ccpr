"""Resolves a work-item tracker's bearer token from the user-local
credentials file (`ccpr.schema.credentials.CredentialsFile`), keyed by the
tracker's `base_url` after `normalize_base_url()` -- never from
`ccpr.config.yml`. The repo config only names a host; the token source lives
outside the repo, so a tampered config cannot pick which secret is read.

`resolve_token()` is the one lookup every work-item provider goes through.
`CredentialEntry` is re-exported so callers need not reach into
`ccpr.schema.credentials`.

See docs/adr/0003-credentials-outside-the-repository.md.
"""

from .errors import EngineError
import dataclasses
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from ._vendor import yaml
from .atomic import write_atomic
from .schema.config import base_url_shape_problem, classify_plain_http_host, validate_base_url_scheme
from .schema.credentials import INSTANCE_NAME_RE, CredentialEntry, CredentialsFile  # noqa: F401 -- re-exported, see module docstring
from .schema.document import load_yaml_document

CREDENTIALS_FILENAME = "credentials.yml"
CCPR_CONFIG_DIR_ENV = "CCPR_CONFIG_DIR"

# A token is always short; the cap keeps a pathological token_file from
# turning a read into an unbounded one.
MAX_TOKEN_FILE_BYTES = 8192

_DEFAULT_PORTS = {"http": 80, "https": 443}


@dataclass(frozen=True)
class ResolvedToken:
    """A successfully resolved token plus a description of where it
    came from -- safe to print or log (an env var name or a file
    path), never the token value itself.
    """

    value: str
    source_description: str  # e.g. "token file ~/.yt-token" or "$YOUTRACK_TOKEN"
    base_url: str | None = None  # the tracker address the token is cleared for (from the entry for an instance)


class CredentialsError(EngineError):
    """Raised by `upsert_credential()`, `has_credential()` and `resolve_token()`."""


def credentials_dir():
    """Where the user-local credentials file lives.

    `CCPR_CONFIG_DIR` always wins (tests must set it rather than touch the real
    home). Otherwise `%APPDATA%\\ccpr` on Windows, `~/.config/ccpr` elsewhere.
    """
    override = os.environ.get(CCPR_CONFIG_DIR_ENV)
    if override:
        return Path(override)
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
        return base / "ccpr"
    return Path.home() / ".config" / "ccpr"


def credentials_path():
    return credentials_dir() / CREDENTIALS_FILENAME


def normalize_base_url(base_url):
    """scheme + lowercased host + explicit/default port + path without a
    trailing slash.

    Config `base_url`s and credentials keys are compared only in this form, so
    equivalent spellings match and distinct entries never collide.

    An IPv6 host keeps its brackets (`parts.hostname` strips them; without them
    `host:port` would be ambiguous).

    Raises `ValueError` for a `base_url` `urlsplit()` cannot parse or that
    `base_url_shape_problem()` refuses (userinfo, query, backslash, ...);
    callers fail closed in their own idiom.
    """
    problem = base_url_shape_problem(base_url)
    if problem is not None:
        raise ValueError(problem)
    parts = urlsplit(base_url)
    scheme = (parts.scheme or "").lower()
    host = (parts.hostname or "").lower()
    if ":" in host:
        host = f"[{host}]"
    port = parts.port if parts.port is not None else _DEFAULT_PORTS.get(scheme)
    netloc = host if port is None else f"{host}:{port}"
    path = parts.path.rstrip("/")
    return f"{scheme}://{netloc}{path}"


# Write bits for "group" and "other" (0o020 | 0o002) -- st_mode & this
# is non-zero exactly when someone other than the owner can write.
_GROUP_OR_OTHER_WRITABLE = 0o022


def _verify_credentials_location(target, project_root):
    """Returns an error message, or `None` if `target` and its directory are
    safe to read from / write to. Never raises.

    Refuses: a directory inside `project_root` (when given; a project `.envrc`
    could otherwise point `CCPR_CONFIG_DIR` back into the repo), a symlinked
    directory or file, and -- POSIX only, existing paths only -- anything not
    owned by the current user or group/world-writable. A location about to be
    created has nothing to verify yet.
    """
    directory = target.parent

    if project_root is not None:
        resolved_dir = directory.resolve()
        resolved_root = Path(project_root).resolve()
        if resolved_dir == resolved_root or resolved_root in resolved_dir.parents:
            return (
                f"{directory}: credentials must live outside the project; unset {CCPR_CONFIG_DIR_ENV} "
                f"or point it outside {resolved_root}"
            )

    if directory.is_symlink():
        return f"{directory}: refusing a symlinked credentials directory"
    if target.is_symlink():
        return f"{target}: refusing a symlinked credentials file"

    if sys.platform == "win32":
        return None

    for candidate, what in ((directory, "credentials directory"), (target, "credentials file")):
        if not candidate.exists():
            continue
        st = candidate.stat()
        if st.st_uid != os.getuid():
            return f"{candidate}: not owned by the current user -- refusing to use this {what}"
        if st.st_mode & _GROUP_OR_OTHER_WRITABLE:
            return f"{candidate}: group- or world-writable -- refusing to use this {what}"

    return None


def _require_exactly_one(base_url, instance):
    if (base_url is None) == (instance is None):
        raise CredentialsError("exactly one of base_url or instance is required")


def _label(base_url, instance):
    """What messages call the tracker: its base_url, or the instance name -- never
    the host a local entry holds.
    """
    return base_url if base_url is not None else f"instance {instance!r}"


def _locate(credentials_file, base_url, instance):
    """`(effective_base_url, entry)`, `entry` being `None` when nothing is filed.

    An instance finds only the entry keyed by exactly that name (the base_url comes
    from the entry); a base_url finds only the entry keyed by its normalized form.
    A key is never both: an instance name cannot contain ':' or '/'.

    Raises `ValueError` for a base_url that `normalize_base_url()` refuses.
    """
    if instance is not None:
        # Only name-shaped keys are instance entries; a url-shaped "instance" must not reach a url-keyed one.
        entry = credentials_file.credentials.get(instance) if INSTANCE_NAME_RE.match(instance) else None
        return (entry.base_url if entry is not None else None), entry
    return base_url, credentials_file.credentials.get(normalize_base_url(base_url))


def load_credentials_file(path=None, *, project_root=None):
    """Returns `(CredentialsFile, None)` or `(None, error_message)`.

    A missing file is an empty `CredentialsFile()`. `project_root` is forwarded
    to `_verify_credentials_location()`.
    """
    target = Path(path) if path is not None else credentials_path()
    location_error = _verify_credentials_location(target, project_root)
    if location_error is not None:
        return None, location_error

    if not target.is_file():
        return CredentialsFile(), None

    result = load_yaml_document(target, CredentialsFile)
    if not result.ok:
        details = "; ".join(issue.format() for issue in result.issues)
        return None, f"{target}: invalid credentials file: {details}"
    return result.document, None


def resolve_token(base_url=None, *, instance=None, path=None, project_root=None):
    """Returns `(ResolvedToken, None)` or `(None, error_message)`. The message
    never contains a secret value. Exactly one of `base_url` (the entry keyed by
    its normalized form) or `instance` (the entry keyed by that name, which then
    holds the base_url) names the tracker.

    Raises `CredentialsError` (not the tuple) when the token would not be sent
    to the host the credentials entry names (`base_url_shape_problem()`) or over
    a safe transport, so no caller can log-and-ignore it: deny-by-default
    for every scheme except `https`; plain `http` only to a loopback host, or a
    literal private IP whose entry sets `allow_insecure_http: true`.

    This is the actual security boundary -- it applies even when `base_url` did
    not come from a schema-validated config, and to the base_url stored in an
    instance's entry. Messages about an instance name the instance, not its host.
    """
    _require_exactly_one(base_url, instance)
    label = _label(base_url, instance)
    # Not a duplicate of the check inside normalize_base_url(): that one raises
    # ValueError (callers there fail closed in their own idiom, here it would
    # become an error tuple), this one must raise CredentialsError so no caller
    # can log-and-ignore a misleading address.
    problem = base_url_shape_problem(base_url) if base_url is not None else None
    if problem is not None:
        raise CredentialsError(f"refusing to send a token to {base_url!r}: base_url {problem}")

    credentials_file, error = load_credentials_file(path, project_root=project_root)
    if error is not None:
        return None, error

    try:
        effective_base_url, entry = _locate(credentials_file, base_url, instance)
    except ValueError as exc:
        return None, f"malformed base_url {base_url!r}: {exc}"

    target = Path(path) if path is not None else credentials_path()
    if entry is None:
        return None, f"no credentials for {label}; run `ccpr config write --answers <file>` to add them (checked {target})"

    problem = base_url_shape_problem(effective_base_url)
    if problem is not None:
        raise CredentialsError(f"refusing to send a token to {label}: base_url {problem} (checked {target})")

    scheme = urlsplit(effective_base_url).scheme
    if scheme != "https":
        if scheme != "http":
            raise CredentialsError(
                f"{label}: refusing to send a token over an unrecognized or missing scheme -- "
                f"base_url must be https, or plain http to a loopback host or a literal private IP "
                f"(checked {target})"
            )
        kind = classify_plain_http_host(effective_base_url)
        if kind is None:
            raise CredentialsError(
                f"{label}: refusing to send a token over plain http -- base_url must be https, a "
                f"loopback host, or a literal private IP (checked {target})"
            )
        if kind == "private-ip" and not entry.allow_insecure_http:
            raise CredentialsError(
                f"{label}: refusing to send a token over plain http to a private IP -- "
                f"add `allow_insecure_http: true` to this entry in {target} if you understand the risk"
            )

    resolved, error = _resolve_entry(entry)
    if resolved is not None:
        resolved = dataclasses.replace(resolved, base_url=effective_base_url)
    return resolved, error


def insecure_http_warning(base_url=None, *, instance=None, path=None, project_root=None):
    """A warning line if the tracker's base_url is plain http to a literal private
    IP *and* its entry sets `allow_insecure_http: true`, else `None`.

    Display only (`ccpr config show`, session-start brief): never raises, and a
    broken credentials file degrades to `None`. The gate is `resolve_token()`.
    An instance is named in the line, its host is not.
    """
    if (base_url is None) == (instance is None):
        return None
    credentials_file, error = load_credentials_file(path, project_root=project_root)
    if error is not None:
        return None
    try:
        effective_base_url, entry = _locate(credentials_file, base_url, instance)
    except ValueError:
        return None
    if entry is None or not entry.allow_insecure_http:
        return None
    if classify_plain_http_host(effective_base_url) != "private-ip":
        return None
    target = Path(path) if path is not None else credentials_path()
    return f"token is sent unencrypted to {_label(base_url, instance)} (allow_insecure_http in {target})"


def describe_credential_source(entry):
    """A safe-to-print description of an entry's token source (env var name or
    file path), never the token value.
    """
    if entry.token_env is not None:
        return f"${entry.token_env}"
    return f"token file {entry.token_file}"


def _resolve_entry(entry):
    if entry.token_env is not None:
        value = os.environ.get(entry.token_env)
        value = value.strip() if value else value
        if not value:
            return None, f"environment variable '{entry.token_env}' (token_env) is not set or empty"
        return ResolvedToken(value, describe_credential_source(entry)), None

    token_path = Path(entry.token_file).expanduser()
    try:
        if token_path.stat().st_size > MAX_TOKEN_FILE_BYTES:
            return None, (
                f"token_file '{entry.token_file}' is larger than {MAX_TOKEN_FILE_BYTES} bytes -- refusing to read"
            )
        value = token_path.read_text(encoding="utf-8").strip()
    except OSError as exc:
        return None, f"could not read token_file '{entry.token_file}': {exc}"
    if not value:
        return None, f"token_file '{entry.token_file}' is empty"
    return ResolvedToken(value, describe_credential_source(entry)), None


def has_credential(base_url=None, *, instance=None, path=None, project_root=None):
    """`(True, source_description)` or `(False, None)`: whether an entry exists
    for the `base_url` or `instance`, without resolving the token.

    Raises `CredentialsError` if the credentials file exists but fails to load
    (a broken setup must not read as "not configured"). An unparseable
    `base_url` yields `(False, None)`: it can never match an entry.
    """
    _require_exactly_one(base_url, instance)
    credentials_file, error = load_credentials_file(path, project_root=project_root)
    if error is not None:
        raise CredentialsError(error)
    try:
        _effective_base_url, entry = _locate(credentials_file, base_url, instance)
    except ValueError:
        return False, None
    if entry is None:
        return False, None
    return True, describe_credential_source(entry)


def resolve_login(base_url=None, *, instance=None, path=None, project_root=None):
    """The person's tracker login from the `base_url`'s or `instance`'s entry, or
    `None` when the entry has none or there is no entry (an unparseable `base_url`
    can never match one).

    Raises `CredentialsError` if the credentials file exists but fails to load,
    like `has_credential()`.
    """
    _require_exactly_one(base_url, instance)
    credentials_file, error = load_credentials_file(path, project_root=project_root)
    if error is not None:
        raise CredentialsError(error)
    try:
        _effective_base_url, entry = _locate(credentials_file, base_url, instance)
    except ValueError:
        return None
    return entry.login if entry is not None else None


def filed_instance_base_url(instance, *, path=None, project_root=None):
    """The `base_url` already filed under `instance`, or `None` if there is no entry.

    Lets `ccpr config write` tell the human that a write rebinds an instance to
    another host. Raises `CredentialsError` if the file fails to load.
    """
    credentials_file, error = load_credentials_file(path, project_root=project_root)
    if error is not None:
        raise CredentialsError(error)
    return _locate(credentials_file, None, instance)[0]


def upsert_credential(base_url, entry, *, instance=None, path=None, project_root=None):
    """Add or replace the entry for `base_url`'s normalized key -- or, for an
    `instance`, the entry keyed by that name, which must carry the `base_url` (a
    base_url-keyed entry must not) -- keeping all other entries. Returns the path
    written.

    An `entry` without a `login` keeps the one already filed under the same key.

    Raises `CredentialsError` for an invalid `entry`, an unparseable `base_url`,
    an existing file that fails to load, or a location
    `_verify_credentials_location()` refuses; nothing is written in these cases.
    File and directory get `0600`/`0700` (POSIX): the file holds a token
    *source*, which deserves the same handling as a secret.
    """
    _require_exactly_one(base_url, instance)
    issues = entry.validate()
    if issues:
        raise CredentialsError("; ".join(issues))

    if instance is not None:
        key = _instance_key(instance, entry)
    else:
        if entry.base_url is not None:
            raise CredentialsError("an entry keyed by a base_url must not carry a 'base_url' of its own")
        try:
            key = normalize_base_url(base_url)
        except ValueError as exc:
            raise CredentialsError(f"malformed base_url {base_url!r}: {exc}") from exc

    target = Path(path) if path is not None else credentials_path()
    credentials_file, error = load_credentials_file(target, project_root=project_root)
    if error is not None:
        raise CredentialsError(error)

    updated_entries = dict(credentials_file.credentials)
    existing = updated_entries.get(key)
    if entry.login is None and existing is not None and existing.login is not None:
        # Re-running setup with a new token source must not drop the person.
        entry = dataclasses.replace(entry, login=existing.login)
    updated_entries[key] = entry

    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if sys.platform != "win32":
        # mkdir() ignores `mode` for an already-existing dir; chmod before
        # the file write so the dir is never briefly more permissive.
        os.chmod(target.parent, 0o700)
    write_atomic(
        target,
        _render_credentials_yaml(updated_entries),
        mode=None if sys.platform == "win32" else 0o600,
    )
    return target


def _instance_key(instance, entry):
    if not INSTANCE_NAME_RE.match(instance):
        raise CredentialsError(
            f"instance: must match {INSTANCE_NAME_RE.pattern} (letters, digits, underscore, hyphen only), got {instance!r}"
        )
    if entry.base_url is None:
        raise CredentialsError(f"instance {instance!r}: the entry needs a 'base_url'")
    problem = validate_base_url_scheme(entry.base_url)
    if problem is not None:
        raise CredentialsError(f"instance {instance!r}: {problem}")
    return instance


def _render_credentials_yaml(entries):
    data = {
        "credentials": {
            key: {
                field_name: value
                for field_name, value in (
                    ("base_url", entry.base_url),
                    ("token_file", entry.token_file),
                    ("token_env", entry.token_env),
                    # Omitted when False: no noisy `allow_insecure_http: false`.
                    ("allow_insecure_http", entry.allow_insecure_http or None),
                    ("login", entry.login),
                )
                if value is not None
            }
            for key, entry in entries.items()
        }
    }
    return yaml.safe_dump(data, sort_keys=False, default_flow_style=False)
