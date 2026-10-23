"""Project config schema (`ccpr.config.yml`, pure YAML, no frontmatter)."""

import ipaddress
import re
from dataclasses import dataclass
from typing import Annotated, Literal
from urllib.parse import urlsplit

from .credentials import INSTANCE_NAME_RE, CredentialEntry
from ..versioning import invalid_version_reason
from .jsonschema_annotations import MinItems

_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}

# Private ranges a plain-http base_url may name (literal IPs only, never
# hostnames: no DNS resolution, a name can resolve elsewhere at request
# time). Sending a token there still needs the `allow_insecure_http`
# opt-in (ccpr.credentials). Deliberately excludes 100.64.0.0/10 (CGNAT,
# RFC 6598): ISP-shared space, another customer could hold the address.
_PRIVATE_IPV4_NETWORKS = [
    ipaddress.ip_network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
]
_PRIVATE_IPV6_NETWORK = ipaddress.ip_network("fd00::/8")

# Pre-1.0 rename playbook -> recipe, plus the removed `default_recipe`: the
# old keys are refused with a pointer instead of being silently ignored (no
# alias). `default_playbook` was the old name of the removed field.
_DEFAULT_RECIPE_REMOVED_REASON = (
    "removed -- nothing read it; `ccpr runs start` always takes the recipe as an argument. "
    "Delete the line from ccpr.config.yml"
)

_RENAMED_RECIPE_CONFIG_KEYS = {
    "default_playbook": _DEFAULT_RECIPE_REMOVED_REASON,
    "playbook_sources": "renamed to 'recipe_sources'",
    "default_recipe": _DEFAULT_RECIPE_REMOVED_REASON,
}

_TOKEN_FIELD_REMOVED_REASON = (
    "no longer allowed in ccpr.config.yml -- a token source now lives in your "
    "user-local credentials file, outside the repo; run `ccpr config write --answers <file>` to set it"
)

# `YouTrackConfig.project` is interpolated into admin API URLs
# (ccpr.engine.workitems.youtrack); a safe identifier shape at load time
# keeps a tampered config from smuggling path-traversal or query
# injection into them. `\A`/`\Z` rather than `^`/`$`: `$` also matches
# before a trailing "\n", so "PROJ\n" would pass.
_PROJECT_ID_RE = re.compile(r"\A[A-Za-z0-9_-]+\Z")


@dataclass
class YouTrackConfig:
    """Connection details for the youtrack work-item provider.

    Deliberately carries no credential fields. `ccpr.config.yml` is
    versioned and reviewed like any other repo file, so a config that
    could name an environment variable or file path as a token source
    would let a tampered config send that content as a bearer token to
    whatever `base_url` it named. The token source lives in a
    user-local credentials file instead (see `ccpr.credentials`),
    bound to this exact `base_url` after normalisation;
    `token_env`/`token_file` are rejected hard here, with no
    compatibility shim, via `_removed_fields` below.

    Instead of a `base_url`, a config may name a symbolic `instance`: the
    host then lives only in the user-local credentials file, under that
    name, so the versioned config holds no tracker host and can only pick
    among the user's own local entries.
    """

    project: str  # project key/id within the tracker
    base_url: str | None = None  # base URL of the tracker instance; exactly one of base_url/instance
    instance: str | None = None  # name of an entry in the user-local credentials file that holds the base URL

    _removed_fields = {
        "token_env": _TOKEN_FIELD_REMOVED_REASON,
        "token_file": _TOKEN_FIELD_REMOVED_REASON,
    }

    def validate(self):
        issues = []
        if (self.base_url is None) == (self.instance is None):
            issues.append("exactly one of 'base_url' or 'instance' is required")
        if self.base_url is not None:
            scheme_issue = validate_base_url_scheme(self.base_url)
            if scheme_issue:
                issues.append(scheme_issue)
        if self.instance is not None and not INSTANCE_NAME_RE.match(self.instance):
            issues.append(
                f"instance: must match {INSTANCE_NAME_RE.pattern} (letters, digits, underscore, hyphen only), "
                f"got {self.instance!r}"
            )
        if not _PROJECT_ID_RE.match(self.project):
            issues.append(
                f"project: must match {_PROJECT_ID_RE.pattern} (letters, digits, underscore, hyphen only), "
                f"got {self.project!r}"
            )
        return issues

    @property
    def label(self):
        """What to call the tracker in messages: its `base_url`, or `instance
        '<name>'` -- never the host a local entry holds.
        """
        return self.base_url if self.base_url is not None else f"instance {self.instance!r}"

    # type_map/state_map/priority_map: ccpr value -> tracker value, e.g.
    # {"epic": "Epic"}. None means "not configured yet"; the provider
    # requires all three, but a mid-setup config is still a valid one.
    #
    # A ccpr value may map to a non-empty list of tracker values (YouTrack's
    # default Priority bundle has 5 values against ccpr's 4). Writing uses
    # the first listed value; every listed value maps back on read.
    # `MinItems(1)` only surfaces `minItems: 1` in the generated JSON
    # Schema; the real enforcement is in ccpr.engine.workitems.youtrack
    # (_validate_value_map/_tracker_values), independent of this loader.
    type_map: dict[str, str | Annotated[list[str], MinItems(1)]] | None = None
    state_map: dict[str, str | Annotated[list[str], MinItems(1)]] | None = None
    priority_map: dict[str, str | Annotated[list[str], MinItems(1)]] | None = None
    # Whether create_milestone() may create a new Fix-version value
    # itself ("engine", needs project-admin rights on the tracker) or
    # only ever reads existing ones ("human": the provider raises a
    # clear error telling the human to create it in the tracker instead).
    milestone_mode: Literal["engine", "human"] = "engine"
    # Name of the multi-version custom field holding an item's sprint
    # (its version bundle lists the sprints). ccpr reads and writes exactly
    # one value of it; the tracker's agile-board mode is not used.
    sprint_field: str = "Sprints"


_HTTPS_ONLY_REASON = (
    "base_url must use https (http is only allowed for a loopback host, or a literal private IP "
    "with an insecure-http opt-in in your local credentials file -- see `ccpr config write`), got {base_url!r}"
)


def classify_plain_http_host(base_url):
    """The single decision point for whether a plain-http `base_url` may
    be used at all; shared by the schema check and
    `ccpr.credentials.resolve_token()` so the two can't drift. Callers
    must check the scheme themselves: any non-http scheme also yields
    `None`.

    Returns:
    - `"loopback"`: `localhost`, `127.0.0.1` or `::1`, no userinfo.
    - `"private-ip"`: a literal private IPv4/IPv6 address (see
      `_PRIVATE_IPV4_NETWORKS`/`_PRIVATE_IPV6_NETWORK`), no userinfo.
      Sending a token there additionally needs `allow_insecure_http`.
    - `None`: anything else, a hard "never eligible, opt-in or not":
      hostnames (no DNS resolution), public IPs, `user@host` userinfo,
      IPv4-mapped IPv6 (`::ffff:10.0.0.5`), IPv6 zone ids
      (`fd00::1%eth0`, which `ipaddress` accepts and still reports as
      private), invalid ports, unparsable URLs.

    Total over any string: never raises. The port is read eagerly
    because `urlsplit()` validates it lazily on first `.port` access.
    """
    try:
        parts = urlsplit(base_url)
        if parts.scheme != "http":
            return None
        _ = parts.port
    except ValueError:
        return None
    if parts.username is not None or parts.password is not None:
        return None
    hostname = parts.hostname
    if not hostname or "%" in hostname:
        return None
    if hostname in _LOOPBACK_HOSTS:
        return "loopback"
    try:
        addr = ipaddress.ip_address(hostname)
    except ValueError:
        return None  # a hostname, not a literal IP -- no DNS resolution here
    if isinstance(addr, ipaddress.IPv4Address):
        return "private-ip" if any(addr in network for network in _PRIVATE_IPV4_NETWORKS) else None
    if addr.ipv4_mapped is not None:
        return None
    return "private-ip" if addr in _PRIVATE_IPV6_NETWORK else None


def base_url_shape_problem(base_url):
    """Why `base_url` is refused as a tracker address, or `None`.

    `urlsplit()` (which keys the credentials entry in
    `ccpr.credentials.normalize_base_url()`) and the HTTP client's connect
    host disagree on userinfo, a query or fragment and a backslash
    (`https://legit.com:443@evil.com`, `https://evil.com\\@legit.com`), so a
    token bound to one host could be sent to another. A tracker address has
    none of them, nor whitespace or control characters. The single check used
    by the config schema and by token resolution.
    """
    if any(ch == "\\" or ch.isspace() or not ch.isprintable() for ch in base_url):
        return "must not contain a backslash, whitespace or control characters"
    if "?" in base_url or "#" in base_url:
        return "must not contain a query or fragment"
    try:
        parts = urlsplit(base_url)
    except ValueError:
        return None  # unparseable: refused by the callers' own urlsplit() handling
    if "@" in parts.netloc:
        return "must not contain userinfo (user@host)"
    if "%" in parts.netloc:
        # http.client percent-decodes the host, the credentials key keeps it literal.
        return "must not contain a percent sign in the host"
    return None


def validate_base_url_scheme(base_url):
    """https-only, except loopback or literal private-IP hosts (via
    `classify_plain_http_host()`), so `ccpr check` catches a bad
    `base_url` before any token is sent. A URL `urlsplit()` rejects
    with `ValueError` is treated as a rejection (fail closed).
    """
    problem = base_url_shape_problem(base_url)
    if problem is not None:
        return f"base_url {problem}, got {base_url!r}"
    try:
        scheme = urlsplit(base_url).scheme
    except ValueError:
        return _HTTPS_ONLY_REASON.format(base_url=base_url)
    if scheme == "https":
        return None
    if scheme == "http" and classify_plain_http_host(base_url) is not None:
        return None
    return _HTTPS_ONLY_REASON.format(base_url=base_url)


@dataclass
class WorkItemsConfig:
    """Which work-item tracker the engine talks to."""

    provider: Literal["files", "youtrack"]  # which work-item tracker the engine talks to
    youtrack: YouTrackConfig | None = None  # required iff provider == "youtrack"

    def validate(self):
        if self.provider == "youtrack" and self.youtrack is None:
            return ["youtrack: required when provider is 'youtrack'"]
        if self.provider != "youtrack" and self.youtrack is not None:
            return ["youtrack: must not be set unless provider is 'youtrack'"]
        return []


@dataclass
class ProjectMeta:
    """Facts about the project `ccpr.setup.detect` can't derive on its
    own and that don't change at runtime -- gathered once by the
    project-setup recipe's `ask` step, not re-detected on every run.
    """

    type: Literal["web-app", "service", "library", "cli", "mobile", "other"]
    git_host: Literal["github", "gitlab", "forgejo-gitea", "other", "unknown"]
    # Short project key used in sprint names (`<key> Sprint <N>`) by the
    # `files` provider; the project folder name is used when unset. The
    # youtrack provider always uses the tracker project's short name.
    key: str | None = None  # letters, digits, underscore and hyphen only

    def validate(self):
        if self.key is not None and not _PROJECT_ID_RE.match(self.key):
            return [f"key: must match {_PROJECT_ID_RE.pattern} (letters, digits, underscore, hyphen only), got {self.key!r}"]
        return []


@dataclass
class ProjectConfig:
    """Top-level `ccpr.config.yml` document."""

    version: int  # config schema version
    work_items: WorkItemsConfig
    companion_level: Literal["step", "phase", "exceptions"]  # how often the companion checks in
    regulatory: list[str] | None = None  # applicable regulatory regimes, e.g. ["gdpr"]
    # Command name -> shell command string. The second (besides a
    # recipe phase entry's `outcomes`) mapping allowed arbitrary keys.
    commands: dict[str, str] | None = None  # command name -> shell command string
    recipe_sources: list[str] | None = None  # extra locations to load recipes from
    project: ProjectMeta | None = None  # project type/git host, gathered by project-setup
    ccpr_version: str | None = None  # PEP 440 ccpr version the project expects; set by `ccpr config pin-version`

    _removed_fields = _RENAMED_RECIPE_CONFIG_KEYS

    def validate(self):
        reason = None if self.ccpr_version is None else invalid_version_reason(self.ccpr_version)
        return [f"ccpr_version: {reason}"] if reason else []


@dataclass
class SetupAnswers:
    """Input shape of `ccpr config write --answers <file.yml>`: the fields
    the `project-setup` recipe's `ask` step gathers because
    `ccpr.setup.detect` can't derive them (or, for `project_type`/
    `git_host`, to override its guess). A field the answers omit keeps the
    existing config's value; `work_items` is replaced as a whole, not merged.

    Reuses `WorkItemsConfig`/`YouTrackConfig`/`CredentialEntry`, so the
    loader rejects a raw token in an answers file the same way.
    `youtrack_credentials` never reaches `ccpr.config.yml`: it is written
    to the user-local credentials file, keyed by
    `work_items.youtrack.base_url`, or by `work_items.youtrack.instance`, in
    which case it carries the `base_url` itself (and otherwise must not).
    """

    work_items: WorkItemsConfig
    companion_level: Literal["step", "phase", "exceptions"]
    project_type: Literal["web-app", "service", "library", "cli", "mobile", "other"] | None = None
    git_host: Literal["github", "gitlab", "forgejo-gitea", "other", "unknown"] | None = None
    project_key: str | None = None  # `project.key`: short key for sprint names
    regulatory: list[str] | None = None
    commands: dict[str, str] | None = None
    recipe_sources: list[str] | None = None
    # Only meaningful when work_items.provider is "youtrack";
    # ccpr.commands.config_cmd rejects it otherwise.
    youtrack_credentials: CredentialEntry | None = None

    _removed_fields = _RENAMED_RECIPE_CONFIG_KEYS

    def validate(self):
        youtrack = self.work_items.youtrack
        if self.youtrack_credentials is None or youtrack is None:
            return []
        entry_base_url = self.youtrack_credentials.base_url
        if youtrack.instance is None:
            if entry_base_url is not None:
                return ["youtrack_credentials.base_url: only allowed when work_items.youtrack names an instance"]
            return []
        if entry_base_url is None:
            return ["youtrack_credentials.base_url: required when work_items.youtrack names an instance"]
        scheme_issue = validate_base_url_scheme(entry_base_url)
        return [f"youtrack_credentials.{scheme_issue}"] if scheme_issue else []
