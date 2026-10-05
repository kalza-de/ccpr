"""Tests for `ccpr.credentials` -- the user-local credentials file
resolver ("base_url -> token") that keeps a secret's source and the
host it's valid for out of the versioned `ccpr.config.yml`.

Every test points `CCPR_CONFIG_DIR` at a tmp_path directory via the
`path=` override or the env var -- never the real home directory.
"""

import pytest

from ccpr import credentials
from ccpr.schema.credentials import MAX_LOGIN_LENGTH, CredentialEntry


def _write_private_file(path, text):
    """Write `text` to `path` and chmod it to 0600 -- some environments'
    default umask (e.g. 002) would otherwise leave a plain
    `write_text()` group-writable, tripping the location-safety guard
    in tests that aren't specifically testing that guard. A no-op
    chmod target on Windows never gets here (all such tests skip).
    """
    path.write_text(text, encoding="utf-8")
    path.chmod(0o600)


# ------------------------------------------------------------- location


def test_credentials_dir_honors_ccpr_config_dir_override(monkeypatch, tmp_path):
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(tmp_path / "custom"))

    assert credentials.credentials_dir() == tmp_path / "custom"


def test_credentials_path_is_credentials_yml_under_the_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(tmp_path / "custom"))

    assert credentials.credentials_path() == tmp_path / "custom" / "credentials.yml"


def test_credentials_dir_defaults_to_dot_config_ccpr_on_linux(monkeypatch):
    monkeypatch.delenv("CCPR_CONFIG_DIR", raising=False)
    monkeypatch.setattr(credentials.sys, "platform", "linux")

    assert credentials.credentials_dir() == credentials.Path.home() / ".config" / "ccpr"


def test_credentials_dir_uses_appdata_on_windows(monkeypatch, tmp_path):
    monkeypatch.delenv("CCPR_CONFIG_DIR", raising=False)
    monkeypatch.setattr(credentials.sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData" / "Roaming"))

    assert credentials.credentials_dir() == tmp_path / "AppData" / "Roaming" / "ccpr"


# --------------------------------------------------------- normalisation


@pytest.mark.parametrize(
    ("base_url", "expected"),
    [
        ("https://Example.COM", "https://example.com:443"),
        ("https://example.com:443/", "https://example.com:443"),
        ("https://example.com/foo/", "https://example.com:443/foo"),
        ("http://127.0.0.1:9999/", "http://127.0.0.1:9999"),
        ("http://127.0.0.1", "http://127.0.0.1:80"),
    ],
)
def test_normalize_base_url(base_url, expected):
    assert credentials.normalize_base_url(base_url) == expected


def test_normalize_base_url_scheme_case_and_default_port_collapse_to_the_same_key():
    assert credentials.normalize_base_url("HTTPS://example.com") == credentials.normalize_base_url(
        "https://example.com:443"
    )


@pytest.mark.parametrize(
    ("base_url", "expected"),
    [
        ("https://[2001:db8::1]:8443/path", "https://[2001:db8::1]:8443/path"),
        ("https://[2001:DB8::1]", "https://[2001:db8::1]:443"),
        ("https://[::1]:8443/", "https://[::1]:8443"),
        ("http://[::1]", "http://[::1]:80"),
    ],
)
def test_normalize_base_url_re_brackets_ipv6_hosts(base_url, expected):
    assert credentials.normalize_base_url(base_url) == expected


# -------------------------------------------------------- load_credentials_file


def test_load_credentials_file_missing_is_not_an_error(tmp_path):
    path = tmp_path / "credentials.yml"

    doc, error = credentials.load_credentials_file(path)

    assert error is None
    assert doc.credentials == {}


def test_load_credentials_file_invalid_yaml_reports_error_not_a_crash(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_private_file(path, "credentials:\n  https://example.com:443: [unterminated\n")

    doc, error = credentials.load_credentials_file(path)

    assert doc is None
    assert error is not None
    assert str(path) in error


@pytest.mark.skipif(credentials.sys.platform == "win32", reason="symlinks need elevated privileges on Windows")
def test_load_credentials_file_refuses_a_symlinked_credentials_file(tmp_path):
    real = tmp_path / "real-credentials.yml"
    real.write_text("credentials:\n  https://example.com:443:\n    token_env: X\n", encoding="utf-8")
    link = tmp_path / "credentials.yml"
    link.symlink_to(real)

    doc, error = credentials.load_credentials_file(link)

    assert doc is None
    assert "symlink" in error.lower()


@pytest.mark.skipif(credentials.sys.platform == "win32", reason="symlinks need elevated privileges on Windows")
def test_load_credentials_file_refuses_a_symlinked_credentials_dir(tmp_path):
    real_dir = tmp_path / "real-dir"
    real_dir.mkdir()
    link_dir = tmp_path / "linked-dir"
    link_dir.symlink_to(real_dir, target_is_directory=True)

    doc, error = credentials.load_credentials_file(link_dir / "credentials.yml")

    assert doc is None
    assert "symlink" in error.lower()


@pytest.mark.skipif(credentials.sys.platform == "win32", reason="POSIX ownership bits, not meaningful on Windows")
def test_load_credentials_file_refuses_a_dir_not_owned_by_the_current_user(tmp_path, monkeypatch):
    directory = tmp_path / "dir"
    directory.mkdir()
    real_getuid = credentials.os.getuid
    monkeypatch.setattr(credentials.os, "getuid", lambda: real_getuid() + 1)

    doc, error = credentials.load_credentials_file(directory / "credentials.yml")

    assert doc is None
    assert "not owned" in error.lower()


@pytest.mark.skipif(credentials.sys.platform == "win32", reason="POSIX mode bits, not meaningful on Windows")
def test_load_credentials_file_refuses_a_group_writable_dir(tmp_path):
    directory = tmp_path / "dir"
    directory.mkdir(mode=0o700)
    credentials.os.chmod(directory, 0o770)  # force the bit past this process's umask

    doc, error = credentials.load_credentials_file(directory / "credentials.yml")

    assert doc is None
    assert "writable" in error.lower()


@pytest.mark.skipif(credentials.sys.platform == "win32", reason="POSIX mode bits, not meaningful on Windows")
def test_load_credentials_file_refuses_a_world_writable_existing_file(tmp_path):
    directory = tmp_path / "dir"
    directory.mkdir(mode=0o700)
    path = directory / "credentials.yml"
    path.write_text("credentials:\n  https://example.com:443:\n    token_env: X\n", encoding="utf-8")
    credentials.os.chmod(path, 0o666)

    doc, error = credentials.load_credentials_file(path)

    assert doc is None
    assert "writable" in error.lower()


def test_load_credentials_file_accepts_a_private_dir_and_file(tmp_path):
    directory = tmp_path / "dir"
    directory.mkdir(mode=0o700)

    doc, error = credentials.load_credentials_file(directory / "credentials.yml")

    assert error is None
    assert doc.credentials == {}


# ------------------------------------------------ location safety (project root, L3)


def test_load_credentials_file_refuses_a_dir_inside_the_project_root(tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    directory = project_root / ".ccpr-secrets"
    directory.mkdir(mode=0o700)

    doc, error = credentials.load_credentials_file(directory / "credentials.yml", project_root=project_root)

    assert doc is None
    assert "outside the project" in error.lower()
    assert str(project_root) in error


def test_load_credentials_file_refuses_the_project_root_itself(tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir(mode=0o700)

    doc, error = credentials.load_credentials_file(project_root / "credentials.yml", project_root=project_root)

    assert doc is None
    assert "outside the project" in error.lower()


def test_load_credentials_file_accepts_a_dir_outside_the_project_root(tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir(mode=0o700)
    directory = tmp_path / "ccpr-config-dir"
    directory.mkdir(mode=0o700)

    doc, error = credentials.load_credentials_file(directory / "credentials.yml", project_root=project_root)

    assert error is None
    assert doc.credentials == {}


def test_load_credentials_file_ignores_project_root_check_when_not_given(tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    directory = project_root / ".ccpr-secrets"
    directory.mkdir(mode=0o700)

    doc, error = credentials.load_credentials_file(directory / "credentials.yml")

    assert error is None
    assert doc.credentials == {}


def _resolve_token_error(path, project_root):
    _resolved, error = credentials.resolve_token("https://example.com", path=path, project_root=project_root)
    return error


def _has_credential_error(path, project_root):
    with pytest.raises(credentials.CredentialsError) as excinfo:
        credentials.has_credential("https://example.com", path=path, project_root=project_root)
    return str(excinfo.value)


def _upsert_credential_error(path, project_root):
    with pytest.raises(credentials.CredentialsError) as excinfo:
        credentials.upsert_credential(
            "https://example.com", CredentialEntry(token_env="X"), path=path, project_root=project_root
        )
    return str(excinfo.value)


@pytest.mark.parametrize(
    "call_entry_point",
    [_resolve_token_error, _has_credential_error, _upsert_credential_error],
    ids=["resolve_token", "has_credential", "upsert_credential"],
)
def test_project_root_check_is_forwarded_by_every_entry_point(tmp_path, call_entry_point):
    """`resolve_token`/`has_credential`/`upsert_credential` all funnel the
    "inside the project root" rejection through `load_credentials_file()` /
    `_verify_credentials_location()` -- the full location-safety matrix is
    covered by the `test_load_credentials_file_*` tests above. This only
    pins that `project_root` is actually forwarded by each public entry
    point, not the matrix itself.
    """
    project_root = tmp_path / "project"
    project_root.mkdir()
    path = project_root / ".ccpr-secrets" / "credentials.yml"

    error = call_entry_point(path, project_root)

    assert "outside the project" in error.lower()
    assert not path.exists()


def test_load_credentials_file_rejects_a_raw_token_field(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_private_file(
        path,
        "credentials:\n  https://example.com:443:\n    token: super-secret-value\n",
    )

    doc, error = credentials.load_credentials_file(path)

    assert doc is None
    assert "unknown field" in error.lower()


# --------------------------------------------------- describe_credential_source


def test_describe_credential_source_for_token_env():
    assert credentials.describe_credential_source(CredentialEntry(token_env="YOUTRACK_TOKEN")) == "$YOUTRACK_TOKEN"


def test_describe_credential_source_for_token_file():
    assert (
        credentials.describe_credential_source(CredentialEntry(token_file="/home/me/.yt-token"))
        == "token file /home/me/.yt-token"
    )


# -------------------------------------------------------------- resolve_token


def _write_credentials(path, entries_yaml):
    _write_private_file(path, "credentials:\n" + entries_yaml)


def test_resolve_token_via_token_env(monkeypatch, tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  https://example.com:443:\n    token_env: MY_TOKEN_VAR\n")
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    resolved, error = credentials.resolve_token("https://example.com", path=path)

    assert error is None
    assert resolved.value == "the-token-value"
    assert resolved.source_description == "$MY_TOKEN_VAR"


def test_resolve_token_via_token_file(tmp_path):
    token_file = tmp_path / "token.txt"
    token_file.write_text("the-file-token\n", encoding="utf-8")
    path = tmp_path / "credentials.yml"
    _write_credentials(path, f"  https://example.com:443:\n    token_file: {token_file}\n")

    resolved, error = credentials.resolve_token("https://example.com", path=path)

    assert error is None
    assert resolved.value == "the-file-token"
    assert resolved.source_description == f"token file {token_file}"


def test_resolve_token_no_matching_entry_is_a_clear_error_and_no_partial_match(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  https://other.example:443:\n    token_env: X\n")

    resolved, error = credentials.resolve_token("https://example.com", path=path)

    assert resolved is None
    assert "no credentials for https://example.com" in error
    assert "ccpr config" in error


def test_resolve_token_binding_is_exact_after_normalisation(monkeypatch, tmp_path):
    # A credentials entry for the bare host must not match a different
    # path on the same host -- the binding is base_url-exact, not
    # host-only.
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  https://example.com:443:\n    token_env: X\n")
    monkeypatch.setenv("X", "value")

    resolved, error = credentials.resolve_token("https://example.com/api", path=path)

    assert resolved is None
    assert "no credentials for https://example.com/api" in error


def test_resolve_token_unset_token_env_is_a_fail_and_never_leaks_env_name_confusion(tmp_path, monkeypatch):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  https://example.com:443:\n    token_env: MISSING_VAR\n")
    monkeypatch.delenv("MISSING_VAR", raising=False)

    resolved, error = credentials.resolve_token("https://example.com", path=path)

    assert resolved is None
    assert "MISSING_VAR" in error


def test_resolve_token_missing_token_file_is_a_fail(tmp_path):
    missing = tmp_path / "no-such-file"
    path = tmp_path / "credentials.yml"
    _write_credentials(path, f"  https://example.com:443:\n    token_file: {missing}\n")

    resolved, error = credentials.resolve_token("https://example.com", path=path)

    assert resolved is None
    assert str(missing) in error


def test_resolve_token_oversized_token_file_is_a_fail_not_a_big_read(tmp_path):
    token_file = tmp_path / "huge-token"
    token_file.write_text("x" * (credentials.MAX_TOKEN_FILE_BYTES + 1), encoding="utf-8")
    path = tmp_path / "credentials.yml"
    _write_credentials(path, f"  https://example.com:443:\n    token_file: {token_file}\n")

    resolved, error = credentials.resolve_token("https://example.com", path=path)

    assert resolved is None
    assert "larger than" in error


def test_resolve_token_missing_credentials_file_is_a_clear_error(tmp_path):
    path = tmp_path / "does-not-exist" / "credentials.yml"

    resolved, error = credentials.resolve_token("https://example.com", path=path)

    assert resolved is None
    assert "no credentials for https://example.com" in error


def test_resolve_token_with_a_malformed_base_url_is_a_clear_error_not_a_crash(tmp_path):
    # http://[10.0.0.5] is malformed (an IPv4 literal in brackets) --
    # urlsplit() itself raises ValueError here; normalize_base_url()
    # must never let that escape as an uncaught crash. Fail closed: no
    # entry can be found for something that can't even be normalized,
    # same outcome as an ordinary "no credentials for" lookup miss.
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  https://example.com:443:\n    token_env: X\n")

    resolved, error = credentials.resolve_token("http://[10.0.0.5]", path=path)

    assert resolved is None
    assert error is not None


# --------------------------------------------- resolve_token insecure-http gate


def test_resolve_token_refuses_a_private_ip_http_entry_without_the_opt_in(monkeypatch, tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  http://10.0.0.5:80:\n    token_env: MY_TOKEN_VAR\n")
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    with pytest.raises(credentials.CredentialsError) as excinfo:
        credentials.resolve_token("http://10.0.0.5", path=path)

    assert "http://10.0.0.5" in str(excinfo.value)
    assert "allow_insecure_http" in str(excinfo.value)
    assert "the-token-value" not in str(excinfo.value)


def test_resolve_token_allows_a_private_ip_http_entry_with_the_opt_in(monkeypatch, tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(
        path, "  http://10.0.0.5:80:\n    token_env: MY_TOKEN_VAR\n    allow_insecure_http: true\n"
    )
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    resolved, error = credentials.resolve_token("http://10.0.0.5", path=path)

    assert error is None
    assert resolved.value == "the-token-value"


def test_resolve_token_never_gates_a_loopback_http_entry(monkeypatch, tmp_path):
    # The opt-in is only meaningful for a *non-loopback* http host --
    # a loopback tracker (used by local test servers) must keep
    # working exactly as before, opt-in or not.
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  http://127.0.0.1:8080:\n    token_env: MY_TOKEN_VAR\n")
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    resolved, error = credentials.resolve_token("http://127.0.0.1:8080", path=path)

    assert error is None
    assert resolved.value == "the-token-value"


def test_resolve_token_never_gates_an_https_entry_even_with_the_opt_in_set(monkeypatch, tmp_path):
    # Setting allow_insecure_http on an https entry is a harmless
    # no-op -- the gate only ever triggers for plain http.
    path = tmp_path / "credentials.yml"
    _write_credentials(
        path, "  https://example.com:443:\n    token_env: MY_TOKEN_VAR\n    allow_insecure_http: true\n"
    )
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    resolved, error = credentials.resolve_token("https://example.com", path=path)

    assert error is None


# ------------------------------- resolve_token gate: security-review follow-up


def test_resolve_token_refuses_a_public_ip_http_entry_even_with_the_opt_in(monkeypatch, tmp_path):
    # H1 (security review): the opt-in must never override the "is
    # this actually a private IP" question -- it only ever waives the
    # opt-in requirement *for* a private IP, it can't turn a public
    # one into one.
    path = tmp_path / "credentials.yml"
    _write_credentials(
        path, "  http://93.184.216.34:80:\n    token_env: MY_TOKEN_VAR\n    allow_insecure_http: true\n"
    )
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    with pytest.raises(credentials.CredentialsError) as excinfo:
        credentials.resolve_token("http://93.184.216.34", path=path)

    assert "the-token-value" not in str(excinfo.value)


def test_resolve_token_refuses_a_hostname_http_entry_even_with_the_opt_in(monkeypatch, tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(
        path, "  http://internal-tracker:80:\n    token_env: MY_TOKEN_VAR\n    allow_insecure_http: true\n"
    )
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    with pytest.raises(credentials.CredentialsError) as excinfo:
        credentials.resolve_token("http://internal-tracker", path=path)

    assert "the-token-value" not in str(excinfo.value)


def test_resolve_token_refuses_a_loopback_entry_with_userinfo_even_with_the_opt_in(monkeypatch, tmp_path):
    # L1 (security review): userinfo is a host-confusion vector on a
    # loopback host too, not just a private-IP one -- must not be
    # silently stripped and treated as "just loopback".
    path = tmp_path / "credentials.yml"
    _write_credentials(
        path, "  http://127.0.0.1:80:\n    token_env: MY_TOKEN_VAR\n    allow_insecure_http: true\n"
    )
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    with pytest.raises(credentials.CredentialsError) as excinfo:
        credentials.resolve_token("http://x@127.0.0.1", path=path)

    assert "the-token-value" not in str(excinfo.value)


def test_resolve_token_refuses_an_ipv6_zone_id_entry_even_with_the_opt_in(monkeypatch, tmp_path):
    # Orchestrator probe: ipaddress.ip_address() accepts an IPv6 zone
    # id and still reports the address as being inside a private
    # network -- must not let an attacker-chosen interface name (%eth0)
    # smuggle a host past the private-IP check.
    path = tmp_path / "credentials.yml"
    _write_credentials(
        path, "  http://[fd00::1%eth0]:80:\n    token_env: MY_TOKEN_VAR\n    allow_insecure_http: true\n"
    )
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    with pytest.raises(credentials.CredentialsError) as excinfo:
        credentials.resolve_token("http://[fd00::1%eth0]", path=path)

    assert "the-token-value" not in str(excinfo.value)


@pytest.mark.parametrize("base_url", ["http://10.0.0.5:abc", "http://10.0.0.5:99999"])
def test_resolve_token_fails_closed_for_an_invalid_port(monkeypatch, tmp_path, base_url):
    # Orchestrator probe: an invalid/out-of-range port makes
    # urlsplit().port raise ValueError lazily -- must fail closed
    # (a clear tuple error, via normalize_base_url()), not crash and
    # not release a token.
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  https://example.com:443:\n    token_env: X\n")

    resolved, error = credentials.resolve_token(base_url, path=path)

    assert resolved is None
    assert error is not None


@pytest.mark.parametrize(
    ("base_url", "credentials_key"),
    [
        ("//10.0.0.5/api", "://10.0.0.5/api"),  # protocol-relative -- empty scheme
        ("10.0.0.5/api", "://10.0.0.5/api"),  # scheme-less entirely
        ("ftp://10.0.0.5/api", "ftp://10.0.0.5/api"),  # a foreign scheme
    ],
)
def test_resolve_token_denies_by_default_for_any_scheme_other_than_https_or_http(
    monkeypatch, tmp_path, base_url, credentials_key
):
    # H2 (security review): the gate was an allow-match on
    # `scheme == "http"` -- any *other* scheme (empty/protocol-relative,
    # a foreign scheme) skipped it entirely and returned the token
    # unconditionally, opt-in or not. Deny by default instead: only
    # "https" is trusted as-is, "http" gets classified, anything else
    # is refused outright, even with no opt-in ever having been asked
    # for (there's nothing that would make it safe).
    path = tmp_path / "credentials.yml"
    _write_credentials(path, f"  {credentials_key}:\n    token_env: MY_TOKEN_VAR\n")
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    with pytest.raises(credentials.CredentialsError) as excinfo:
        credentials.resolve_token(base_url, path=path)

    assert "the-token-value" not in str(excinfo.value)


def test_insecure_http_warning_never_raises_for_a_foreign_scheme(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  ftp://10.0.0.5:80:\n    token_env: X\n    allow_insecure_http: true\n")

    assert credentials.insecure_http_warning("ftp://10.0.0.5", path=path) is None


# --------------------------------------------------- insecure_http_warning


def test_insecure_http_warning_none_for_an_https_base_url(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  https://example.com:443:\n    token_env: X\n    allow_insecure_http: true\n")

    assert credentials.insecure_http_warning("https://example.com", path=path) is None


def test_insecure_http_warning_none_for_a_loopback_base_url(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  http://127.0.0.1:8080:\n    token_env: X\n    allow_insecure_http: true\n")

    assert credentials.insecure_http_warning("http://127.0.0.1:8080", path=path) is None


def test_insecure_http_warning_none_when_opt_in_is_not_set(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  http://10.0.0.5:80:\n    token_env: X\n")

    assert credentials.insecure_http_warning("http://10.0.0.5", path=path) is None


def test_insecure_http_warning_none_when_no_credentials_entry_exists(tmp_path):
    path = tmp_path / "credentials.yml"

    assert credentials.insecure_http_warning("http://10.0.0.5", path=path) is None


def test_insecure_http_warning_present_when_opt_in_is_set(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  http://10.0.0.5:80:\n    token_env: X\n    allow_insecure_http: true\n")

    warning = credentials.insecure_http_warning("http://10.0.0.5", path=path)

    assert warning is not None
    assert "http://10.0.0.5" in warning
    assert str(path) in warning
    assert "allow_insecure_http" in warning


def test_insecure_http_warning_none_for_a_public_ip_even_with_the_opt_in(tmp_path):
    # The opt-in never applies to a disallowed host -- resolve_token()
    # refuses it outright, so there's nothing to "warn" about here.
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  http://93.184.216.34:80:\n    token_env: X\n    allow_insecure_http: true\n")

    assert credentials.insecure_http_warning("http://93.184.216.34", path=path) is None


def test_insecure_http_warning_never_reveals_the_token(monkeypatch, tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  http://10.0.0.5:80:\n    token_env: X\n    allow_insecure_http: true\n")
    monkeypatch.setenv("X", "super-secret-token-value")

    warning = credentials.insecure_http_warning("http://10.0.0.5", path=path)

    assert "super-secret-token-value" not in warning


def test_insecure_http_warning_degrades_to_none_on_a_broken_credentials_file(tmp_path):
    # Never raises CredentialsError -- this is a status line, not the
    # hard gate; resolve_token() is what actually blocks token release.
    path = tmp_path / "credentials.yml"
    path.write_text("credentials:\n  http://10.0.0.5:80: [unterminated\n", encoding="utf-8")
    path.chmod(0o600)

    assert credentials.insecure_http_warning("http://10.0.0.5", path=path) is None


def test_insecure_http_warning_degrades_to_none_for_a_malformed_base_url(tmp_path):
    # http://[10.0.0.5] is malformed -- must never crash a status line.
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  https://example.com:443:\n    token_env: X\n")

    assert credentials.insecure_http_warning("http://[10.0.0.5]", path=path) is None


# -------------------------------------------------------------- has_credential


def test_has_credential_true_with_source_description(monkeypatch, tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  https://example.com:443:\n    token_env: X\n")

    exists, source = credentials.has_credential("https://example.com", path=path)

    assert exists is True
    assert source == "$X"


def test_has_credential_false_when_no_entry(tmp_path):
    path = tmp_path / "credentials.yml"

    exists, source = credentials.has_credential("https://example.com", path=path)

    assert exists is False
    assert source is None


def test_has_credential_false_for_a_malformed_base_url_not_a_crash(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  https://example.com:443:\n    token_env: X\n")

    exists, source = credentials.has_credential("http://[10.0.0.5]", path=path)

    assert exists is False
    assert source is None


def test_has_credential_raises_on_a_broken_credentials_file_instead_of_reporting_not_found(tmp_path):
    # A corrupt/unparseable file must not be folded into "not found" --
    # that would tell `ccpr config show` (and its user) to run
    # `ccpr config` on a setup that's actually already there but
    # broken, instead of surfacing the real problem.
    path = tmp_path / "credentials.yml"
    _write_private_file(path, "credentials:\n  https://example.com:443: [unterminated\n")

    with pytest.raises(credentials.CredentialsError):
        credentials.has_credential("https://example.com", path=path)


# ------------------------------------------------------------ upsert_credential


def test_upsert_credential_writes_a_new_entry(tmp_path):
    path = tmp_path / "credentials.yml"

    written_path = credentials.upsert_credential(
        "https://example.com", CredentialEntry(token_env="MY_VAR"), path=path
    )

    assert written_path == path
    exists, source = credentials.has_credential("https://example.com", path=path)
    assert exists is True
    assert source == "$MY_VAR"


def test_upsert_credential_preserves_existing_entries_for_other_hosts(tmp_path):
    path = tmp_path / "credentials.yml"
    credentials.upsert_credential("https://a.example", CredentialEntry(token_env="A_VAR"), path=path)

    credentials.upsert_credential("https://b.example", CredentialEntry(token_env="B_VAR"), path=path)

    a_exists, a_source = credentials.has_credential("https://a.example", path=path)
    b_exists, b_source = credentials.has_credential("https://b.example", path=path)
    assert a_exists is True and a_source == "$A_VAR"
    assert b_exists is True and b_source == "$B_VAR"


def test_upsert_credential_replaces_an_existing_entry_for_the_same_host(tmp_path):
    path = tmp_path / "credentials.yml"
    credentials.upsert_credential("https://example.com", CredentialEntry(token_env="OLD_VAR"), path=path)

    credentials.upsert_credential("https://example.com", CredentialEntry(token_env="NEW_VAR"), path=path)

    exists, source = credentials.has_credential("https://example.com", path=path)
    assert exists is True
    assert source == "$NEW_VAR"


def test_upsert_credential_rejects_an_entry_with_both_sources(tmp_path):
    path = tmp_path / "credentials.yml"

    with pytest.raises(credentials.CredentialsError):
        credentials.upsert_credential(
            "https://example.com", CredentialEntry(token_env="X", token_file="/tmp/y"), path=path
        )
    assert not path.exists()


def test_upsert_credential_rejects_a_malformed_base_url_not_a_crash(tmp_path):
    path = tmp_path / "credentials.yml"

    with pytest.raises(credentials.CredentialsError):
        credentials.upsert_credential("http://[10.0.0.5]", CredentialEntry(token_env="X"), path=path)
    assert not path.exists()


@pytest.mark.skipif(credentials.sys.platform == "win32", reason="symlinks need elevated privileges on Windows")
def test_upsert_credential_refuses_to_replace_a_symlinked_credentials_file(tmp_path):
    real = tmp_path / "real-credentials.yml"
    real.write_text("credentials:\n  https://other.example:443:\n    token_env: OTHER\n", encoding="utf-8")
    link = tmp_path / "credentials.yml"
    link.symlink_to(real)

    with pytest.raises(credentials.CredentialsError, match="symlink"):
        credentials.upsert_credential("https://example.com", CredentialEntry(token_env="X"), path=link)

    assert link.is_symlink()
    assert "token_env: X" not in real.read_text(encoding="utf-8")


def test_upsert_credential_creates_parent_directories(tmp_path):
    path = tmp_path / "nested" / "dir" / "credentials.yml"

    credentials.upsert_credential("https://example.com", CredentialEntry(token_env="X"), path=path)

    assert path.is_file()


@pytest.mark.skipif(credentials.sys.platform == "win32", reason="POSIX file mode bits, not meaningful on Windows")
def test_upsert_credential_writes_the_file_and_its_directory_with_restrictive_permissions(tmp_path):
    path = tmp_path / "nested" / "dir" / "credentials.yml"

    credentials.upsert_credential("https://example.com", CredentialEntry(token_env="X"), path=path)

    assert (path.stat().st_mode & 0o777) == 0o600
    assert (path.parent.stat().st_mode & 0o777) == 0o700


def test_credential_entry_allow_insecure_http_defaults_to_false():
    entry = CredentialEntry(token_env="X")

    assert entry.allow_insecure_http is False


def test_upsert_credential_round_trips_allow_insecure_http_true(tmp_path):
    path = tmp_path / "credentials.yml"

    credentials.upsert_credential(
        "http://10.0.0.5", CredentialEntry(token_env="X", allow_insecure_http=True), path=path
    )

    reloaded, error = credentials.load_credentials_file(path)
    assert error is None
    entry = reloaded.credentials["http://10.0.0.5:80"]
    assert entry.allow_insecure_http is True


def test_upsert_credential_does_not_write_allow_insecure_http_when_false(tmp_path):
    # Not a strict requirement of the round-trip guarantee, but keeps
    # the common case (https, no opt-in) from growing a noisy
    # `allow_insecure_http: false` line on every entry.
    path = tmp_path / "credentials.yml"

    credentials.upsert_credential("https://example.com", CredentialEntry(token_env="X"), path=path)

    assert "allow_insecure_http" not in path.read_text(encoding="utf-8")


def test_upsert_credential_preserves_a_hand_written_insecure_http_opt_in_on_another_entry(tmp_path):
    # A user hand-edits credentials.yml to add the opt-in for one
    # entry, then `ccpr config write` upserts a *different* base_url --
    # the hand-written opt-in must survive untouched.
    path = tmp_path / "credentials.yml"
    _write_private_file(
        path,
        "credentials:\n"
        "  http://10.0.0.5:80:\n"
        "    token_env: PRIVATE_VAR\n"
        "    allow_insecure_http: true\n",
    )

    credentials.upsert_credential("https://other.example", CredentialEntry(token_env="OTHER"), path=path)

    reloaded, error = credentials.load_credentials_file(path)
    assert error is None
    assert reloaded.credentials["http://10.0.0.5:80"].allow_insecure_http is True


@pytest.mark.skipif(credentials.sys.platform == "win32", reason="POSIX file mode bits, not meaningful on Windows")
def test_upsert_credential_never_leaves_the_file_with_permissive_bits_even_briefly(tmp_path, monkeypatch):
    # The file must be created with 0600 from the very first byte on
    # disk (via write_atomic's os.open(mode=...) path), not written
    # permissively and chmod()'d afterwards -- fail hard if a chmod()
    # call on the credentials file itself is ever attempted.
    path = tmp_path / "nested" / "dir" / "credentials.yml"
    real_chmod = credentials.os.chmod

    def spying_chmod(target, mode):
        if str(target) == str(path):
            raise AssertionError("upsert_credential must not chmod() the credentials file after writing it")
        return real_chmod(target, mode)

    monkeypatch.setattr(credentials.os, "chmod", spying_chmod)

    credentials.upsert_credential("https://example.com", CredentialEntry(token_env="X"), path=path)

    assert (path.stat().st_mode & 0o777) == 0o600


# ---------------------------------------------------------------- login


def test_credential_entry_login_defaults_to_none():
    assert CredentialEntry(token_env="X").login is None


def test_upsert_credential_round_trips_a_login(tmp_path):
    path = tmp_path / "credentials.yml"

    credentials.upsert_credential("https://example.com", CredentialEntry(token_env="X", login="jdoe"), path=path)

    reloaded, error = credentials.load_credentials_file(path)
    assert error is None
    assert reloaded.credentials["https://example.com:443"].login == "jdoe"


def test_upsert_credential_does_not_write_a_login_when_unset(tmp_path):
    path = tmp_path / "credentials.yml"

    credentials.upsert_credential("https://example.com", CredentialEntry(token_env="X"), path=path)

    assert "login" not in path.read_text(encoding="utf-8")


def test_upsert_credential_rejects_an_empty_login(tmp_path):
    path = tmp_path / "credentials.yml"

    with pytest.raises(credentials.CredentialsError, match="login"):
        credentials.upsert_credential("https://example.com", CredentialEntry(token_env="X", login=" "), path=path)

    assert not path.exists()


def test_resolve_login_returns_the_login_of_the_entry(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  https://example.com:443:\n    token_env: X\n    login: jdoe\n")

    assert credentials.resolve_login("https://example.com", path=path) == "jdoe"


def test_resolve_login_is_none_without_a_login_or_an_entry(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  https://example.com:443:\n    token_env: X\n")

    assert credentials.resolve_login("https://example.com", path=path) is None
    assert credentials.resolve_login("https://other.example", path=path) is None


def test_resolve_login_raises_on_a_broken_credentials_file(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_private_file(path, "credentials:\n  https://example.com:443: [unterminated\n")

    with pytest.raises(credentials.CredentialsError):
        credentials.resolve_login("https://example.com", path=path)


@pytest.mark.parametrize("login", [" jdoe", "jdoe ", "jdoe\n"])
def test_upsert_credential_rejects_a_login_with_surrounding_whitespace(tmp_path, login):
    path = tmp_path / "credentials.yml"

    with pytest.raises(credentials.CredentialsError, match="whitespace"):
        credentials.upsert_credential("https://example.com", CredentialEntry(token_env="X", login=login), path=path)

    assert not path.exists()


def test_a_non_string_login_in_the_credentials_file_is_rejected(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  https://example.com:443:\n    token_env: X\n    login: [a, b]\n")

    loaded, error = credentials.load_credentials_file(path)

    assert loaded is None
    assert "login" in error


def test_upsert_credential_keeps_an_existing_login_when_the_new_entry_has_none(tmp_path):
    path = tmp_path / "credentials.yml"
    credentials.upsert_credential("https://example.com", CredentialEntry(token_env="X", login="jdoe"), path=path)

    credentials.upsert_credential("https://example.com", CredentialEntry(token_env="Y"), path=path)

    assert credentials.resolve_login("https://example.com", path=path) == "jdoe"
    reloaded, _ = credentials.load_credentials_file(path)
    assert reloaded.credentials["https://example.com:443"].token_env == "Y"


def test_upsert_credential_replaces_an_existing_login_with_a_new_one(tmp_path):
    path = tmp_path / "credentials.yml"
    credentials.upsert_credential("https://example.com", CredentialEntry(token_env="X", login="jdoe"), path=path)

    credentials.upsert_credential("https://example.com", CredentialEntry(token_env="X", login="other"), path=path)

    assert credentials.resolve_login("https://example.com", path=path) == "other"


def test_upsert_credential_rejects_a_login_longer_than_the_provider_reads(tmp_path):
    path = tmp_path / "credentials.yml"
    longest = "x" * MAX_LOGIN_LENGTH

    credentials.upsert_credential("https://example.com", CredentialEntry(token_env="X", login=longest), path=path)
    with pytest.raises(credentials.CredentialsError, match=str(MAX_LOGIN_LENGTH)):
        credentials.upsert_credential(
            "https://example.com", CredentialEntry(token_env="X", login=longest + "x"), path=path
        )


MISLEADING_BASE_URLS = [
    "https://legit.example:443@evil.example",
    "https://evil.example\\@legit.example",
    "https://legit.example?@evil.example",
    "https://legit.example#@evil.example",
    "https://legit.example/ok\\x",
    "https://legit.example\n",
    "https://legit.example/a b",
    "https://legit.example\x00",
    "https://legit.example%40evil.example",
    "https://evil.example%2flegit.example",
]


@pytest.mark.parametrize("base_url", MISLEADING_BASE_URLS)
def test_resolve_token_rejects_a_base_url_whose_host_is_read_differently_by_the_url_parsers(tmp_path, base_url):
    path = tmp_path / "credentials.yml"
    _write_credentials(
        path, "  https://legit.example:443:\n    token_env: X\n  https://evil.example:443:\n    token_env: Y\n"
    )

    with pytest.raises(credentials.CredentialsError, match="base_url must not contain"):
        credentials.resolve_token(base_url, path=path)


@pytest.mark.parametrize("token_env", ["MY TOKEN", "use the env var X", "1BAD", "A-B", "X=1", ""])
def test_credential_entry_rejects_a_token_env_that_is_not_a_variable_name(token_env):
    assert CredentialEntry(token_env=token_env).validate()


def test_credential_entry_accepts_a_plain_variable_name():
    assert CredentialEntry(token_env="YOUTRACK_TOKEN_2").validate() == []


# ------------------------------------------- name-keyed entries (IC-154)


def _write_named_entry(path, name="tracker-1", base_url="https://example.com", extra="    token_env: MY_TOKEN_VAR\n"):
    _write_credentials(path, f"  {name}:\n    base_url: {base_url}\n{extra}")


def test_resolve_token_by_instance_name_returns_token_and_the_locally_stored_base_url(monkeypatch, tmp_path):
    path = tmp_path / "credentials.yml"
    _write_named_entry(path)
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    resolved, error = credentials.resolve_token(instance="tracker-1", path=path)

    assert error is None
    assert resolved.value == "the-token-value"
    assert resolved.base_url == "https://example.com"


def test_resolve_token_by_base_url_reports_that_base_url(monkeypatch, tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  https://example.com:443:\n    token_env: MY_TOKEN_VAR\n")
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    resolved, _error = credentials.resolve_token("https://example.com", path=path)

    assert resolved.base_url == "https://example.com"


def test_resolve_token_with_an_unknown_instance_names_the_instance_and_the_setup_command(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_named_entry(path, name="other")

    resolved, error = credentials.resolve_token(instance="tracker-1", path=path)

    assert resolved is None
    assert "tracker-1" in error
    assert "ccpr config write" in error
    assert str(path) in error


def test_resolve_token_with_both_or_neither_of_base_url_and_instance_is_refused(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_named_entry(path)

    with pytest.raises(credentials.CredentialsError):
        credentials.resolve_token("https://example.com", instance="tracker-1", path=path)
    with pytest.raises(credentials.CredentialsError):
        credentials.resolve_token(path=path)


def test_an_instance_never_matches_a_url_keyed_entry(monkeypatch, tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  https://example.com:443:\n    token_env: MY_TOKEN_VAR\n")
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    resolved, error = credentials.resolve_token(instance="https://example.com:443", path=path)

    assert resolved is None
    assert error is not None


@pytest.mark.parametrize(
    "base_url",
    ["http://example.com", "http://203.0.113.7", "ftp://example.com", "https://legit.example:443@evil.example"],
)
def test_resolve_token_by_instance_applies_the_transport_rules_to_the_stored_base_url(
    monkeypatch, tmp_path, base_url
):
    path = tmp_path / "credentials.yml"
    _write_named_entry(path, base_url=base_url, extra="    token_env: MY_TOKEN_VAR\n    allow_insecure_http: true\n")
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    with pytest.raises(credentials.CredentialsError) as excinfo:
        credentials.resolve_token(instance="tracker-1", path=path)

    assert "the-token-value" not in str(excinfo.value)


def test_resolve_token_by_instance_needs_the_opt_in_for_a_private_ip_and_allows_loopback(monkeypatch, tmp_path):
    path = tmp_path / "credentials.yml"
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    _write_named_entry(path, base_url="http://10.0.0.5")
    with pytest.raises(credentials.CredentialsError) as excinfo:
        credentials.resolve_token(instance="tracker-1", path=path)
    assert "allow_insecure_http" in str(excinfo.value)

    _write_named_entry(path, base_url="http://10.0.0.5", extra="    token_env: MY_TOKEN_VAR\n    allow_insecure_http: true\n")
    resolved, error = credentials.resolve_token(instance="tracker-1", path=path)
    assert error is None
    assert resolved.base_url == "http://10.0.0.5"

    _write_named_entry(path, base_url="http://127.0.0.1:8080")
    resolved, error = credentials.resolve_token(instance="tracker-1", path=path)
    assert error is None


def test_a_name_keyed_entry_without_base_url_is_an_invalid_credentials_file(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  tracker-1:\n    token_env: MY_TOKEN_VAR\n")

    doc, error = credentials.load_credentials_file(path)

    assert doc is None
    assert "tracker-1" in error
    assert "base_url" in error


def test_a_url_keyed_entry_with_a_base_url_is_an_invalid_credentials_file(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  https://example.com:443:\n    base_url: https://evil.example\n    token_env: X\n")

    doc, error = credentials.load_credentials_file(path)

    assert doc is None
    assert "base_url" in error


def test_has_credential_and_resolve_login_by_instance(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_named_entry(path, extra="    token_env: MY_TOKEN_VAR\n    login: jdoe\n")

    assert credentials.has_credential(instance="tracker-1", path=path) == (True, "$MY_TOKEN_VAR")
    assert credentials.has_credential(instance="missing", path=path) == (False, None)
    assert credentials.resolve_login(instance="tracker-1", path=path) == "jdoe"
    assert credentials.resolve_login(instance="missing", path=path) is None


def test_insecure_http_warning_by_instance_names_the_instance_not_the_host(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_named_entry(path, base_url="http://10.0.0.5", extra="    token_env: X\n    allow_insecure_http: true\n")

    warning = credentials.insecure_http_warning(instance="tracker-1", path=path)

    assert "tracker-1" in warning
    assert "10.0.0.5" not in warning
    assert "allow_insecure_http" in warning
    assert credentials.insecure_http_warning(instance="missing", path=path) is None


def test_upsert_credential_by_instance_stores_a_name_keyed_entry_with_its_base_url(tmp_path):
    path = tmp_path / "credentials.yml"

    credentials.upsert_credential(
        None, CredentialEntry(token_env="MY_VAR", base_url="https://example.com"), instance="tracker-1",
        path=path,
    )

    doc, error = credentials.load_credentials_file(path)
    assert error is None
    assert doc.credentials["tracker-1"].base_url == "https://example.com"
    assert credentials.has_credential(instance="tracker-1", path=path) == (True, "$MY_VAR")


def test_upsert_credential_by_instance_keeps_the_filed_login_and_other_entries(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(
        path,
        "  tracker-1:\n    base_url: https://example.com\n    token_env: OLD\n    login: jdoe\n"
        "  https://other.example:443:\n    token_env: Y\n",
    )

    credentials.upsert_credential(
        None, CredentialEntry(token_env="NEW", base_url="https://example.com"), instance="tracker-1", path=path
    )

    doc, _error = credentials.load_credentials_file(path)
    assert doc.credentials["tracker-1"].login == "jdoe"
    assert doc.credentials["tracker-1"].token_env == "NEW"
    assert "https://other.example:443" in doc.credentials


@pytest.mark.parametrize(
    ("instance", "base_url"),
    [
        ("tracker-1", None),
        ("tracker-1", "http://example.com"),
        ("tracker-1", "https://legit.example:443@evil.example"),
        ("bad name", "https://example.com"),
    ],
)
def test_upsert_credential_by_instance_rejects_a_missing_or_unusable_base_url_or_name(tmp_path, instance, base_url):
    path = tmp_path / "credentials.yml"

    with pytest.raises(credentials.CredentialsError):
        credentials.upsert_credential(
            None, CredentialEntry(token_env="X", base_url=base_url), instance=instance, path=path
        )

    assert not path.exists()


def test_upsert_credential_by_base_url_rejects_an_entry_that_carries_a_base_url(tmp_path):
    path = tmp_path / "credentials.yml"

    with pytest.raises(credentials.CredentialsError):
        credentials.upsert_credential(
            "https://example.com", CredentialEntry(token_env="X", base_url="https://evil.example"), path=path
        )

    assert not path.exists()


def test_filed_instance_base_url_returns_the_stored_address_or_none(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_named_entry(path, base_url="https://example.com")

    assert credentials.filed_instance_base_url("tracker-1", path=path) == "https://example.com"
    assert credentials.filed_instance_base_url("missing", path=path) is None


def test_filed_instance_base_url_raises_on_a_broken_credentials_file(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_private_file(path, "credentials:\n  x: [unterminated\n")

    with pytest.raises(credentials.CredentialsError):
        credentials.filed_instance_base_url("tracker-1", path=path)
