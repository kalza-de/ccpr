"""User-local credentials file schema (`credentials.yml`, see
`ccpr.credentials` for its on-disk location and how it's resolved).

Never part of a project's own repo, and therefore never scanned by
`ccpr check` or listed in `ccpr.schema.jsonschema_gen.SCHEMA_REGISTRY`
-- it lives outside any project, keyed by the instance name that
`work_items.youtrack.instance` names.
"""

import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

# The longest login a tracker provider reads back as an assignee, so a longer
# one could never be recognised as the person's own.
MAX_LOGIN_LENGTH = 100

_ENV_VAR_NAME_RE = re.compile(r"\A[A-Za-z_][A-Za-z0-9_]*\Z")

# A symbolic tracker name (`work_items.youtrack.instance`) and the only valid
# key of an entry below. Never contains ':' or '/', so a URL is never one.
INSTANCE_NAME_RE = re.compile(r"\A[A-Za-z0-9_-]+\Z")


@dataclass
class CredentialEntry:
    """One tracker's token source. Never carries a raw token value: the
    loader rejects undeclared fields and this class declares only
    `token_file`/`token_env` (plus the non-secret `login`). See docs/adr/0003-credentials-outside-the-repository.md.
    """

    token_file: str | None = None  # path to a file holding the API token (~ expanded)
    token_env: str | None = None  # env var name holding the API token
    # Opt-in for sending the token to a non-loopback plain-http base_url.
    # Lives only in this user-local file, never in the versioned config;
    # a no-op for https or loopback base_urls.
    allow_insecure_http: bool = False
    # The person's own tracker login, used to assign work items to them
    # (the token belongs to a shared account, not to a person). Not checked
    # against the tracker when stored.
    login: str | None = None
    # The tracker's address: the one place the host lives. Optional on the
    # dataclass because `ccpr config write` answers (`youtrack_credentials`)
    # reuse it before the key is known; `CredentialsFile.validate` requires it.
    base_url: str | None = None

    def validate(self):
        sources_set = [self.token_env is not None, self.token_file is not None]
        if sum(sources_set) != 1:
            return ["exactly one of 'token_env' or 'token_file' is required"]
        if self.token_env is not None and not _ENV_VAR_NAME_RE.match(self.token_env):
            return [
                f"'token_env' must be an environment variable name (letters, digits, underscore), got {self.token_env!r}"
            ]
        if self.login is not None and (not self.login or self.login != self.login.strip()):
            return ["'login' must not be empty or have leading/trailing whitespace"]
        if self.login is not None and len(self.login) > MAX_LOGIN_LENGTH:
            return [f"'login' must not be longer than {MAX_LOGIN_LENGTH} characters"]
        return []


_URL_KEY_HINT = (
    "its key is not an instance name -- delete that entry, then run `ccpr config write` with `instance` "
    "in the answers and the tracker's `base_url` under `youtrack_credentials` to file it under that name"
)


_UNSHOWN_KEY = "<a key that is not an instance name>"


def _shown_key(key):
    """A key that is not an instance name, reduced to scheme, host and port.
    Anything else of it (userinfo, path, query) may be a secret.
    """
    if not isinstance(key, str):
        return _UNSHOWN_KEY
    try:
        parts = urlsplit(key)
        host, port = parts.hostname, parts.port
    except ValueError:
        return _UNSHOWN_KEY
    if not host or not parts.scheme:
        return _UNSHOWN_KEY
    return f"{parts.scheme}://{host}" + (f":{port}" if port is not None else "")


def _is_instance_name(key):
    return isinstance(key, str) and INSTANCE_NAME_RE.match(key) is not None


def _url_key_issue(key):
    return f"credentials.{_shown_key(key)}", _URL_KEY_HINT


def url_key_issues(data):
    """`(field_path, reason)` for each key of a raw `credentials` mapping that
    is a string but not an instance name; empty when `data` has no such mapping.
    A non-string key is left to the loader's own key check.
    """
    entries = data.get("credentials") if isinstance(data, dict) else None
    if not isinstance(entries, dict):
        return []
    return [_url_key_issue(key) for key in entries if isinstance(key, str) and not _is_instance_name(key)]


@dataclass
class CredentialsFile:
    """Top-level `credentials.yml`: instance name -> `CredentialEntry`.
    Defaults to empty so a new or missing file needs no special-casing.
    """

    # Key: an instance name (`INSTANCE_NAME_RE`); its entry carries the base_url.
    credentials: dict[str, CredentialEntry] = field(default_factory=dict)

    def validate(self):
        issues = []
        for key, entry in self.credentials.items():
            if not _is_instance_name(key):
                issues.append("{}: {}".format(*_url_key_issue(key)))
            elif entry.base_url is None:
                issues.append(f"credentials.{key}: an entry keyed by an instance name needs a 'base_url'")
        return issues
