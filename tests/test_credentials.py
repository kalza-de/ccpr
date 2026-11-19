"""Tests for `ccpr.credentials` -- the user-local credentials file
resolver ("instance name -> base_url and token") that keeps a secret's source and the
host it's valid for out of the versioned `ccpr.config.yml`.

Every test points `CCPR_CONFIG_DIR` at a tmp_path directory via the
`path=` override or the env var -- never the real home directory.
"""

import json

import pytest

from ccpr import credentials
from ccpr.schema import config as config_schema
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


def _write_credentials(path, entries_yaml):
    _write_private_file(path, "credentials:\n" + entries_yaml)


INSTANCE = "tracker-1"


def _write_instance_entry(path, base_url="https://example.com", extra="    token_env: MY_TOKEN_VAR\n", name=INSTANCE):
    _write_credentials(path, f"  {name}:\n    base_url: {base_url}\n{extra}")


def _resolve_token_error(path, project_root):
    _resolved, error = credentials.resolve_token(INSTANCE, path=path, project_root=project_root)
    return error


def _has_credential_error(path, project_root):
    with pytest.raises(credentials.CredentialsError) as excinfo:
        credentials.has_credential(INSTANCE, path=path, project_root=project_root)
    return str(excinfo.value)


def _upsert_credential_error(path, project_root):
    with pytest.raises(credentials.CredentialsError) as excinfo:
        credentials.upsert_credential(
            INSTANCE,
            CredentialEntry(token_env="X", base_url="https://example.com"),
            path=path,
            project_root=project_root,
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
    _write_instance_entry(path, extra="    token: super-secret-value\n")

    doc, error = credentials.load_credentials_file(path)

    assert doc is None
    assert "unknown field" in error.lower()


# --------------------------------------------- credentials file keys


def test_load_credentials_file_refuses_an_entry_keyed_by_a_url_and_names_the_way_out(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  https://youtrack.example.com:\n    token_env: X\n")

    doc, error = credentials.load_credentials_file(path)

    assert doc is None
    assert "https://youtrack.example.com" in error
    assert "delete" in error
    assert "delete that entry, then run" in error
    assert "instance" in error
    assert "ccpr config write" in error
    assert "or set" not in error


def test_url_key_message_says_the_instance_goes_in_the_answers_not_in_the_config(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  https://youtrack.example.com:\n    token_env: X\n")

    _, error = credentials.load_credentials_file(path)

    assert "delete that entry, then run `ccpr config write`" in error
    assert "answers" in error
    assert "youtrack_credentials" in error
    assert "set in ccpr.config.yml" not in error


def _url_key_error(tmp_path, key):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, f"  '{key}':\n    token_env: X\n")
    doc, error = credentials.load_credentials_file(path)
    assert doc is None
    return error.replace(str(path), "")


URL_KEY_WITH_SECRET = "https://user:secret@tracker.example.com"


def _url_key_error_for_entry(tmp_path, entry_yaml):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, f"  '{URL_KEY_WITH_SECRET}':\n{entry_yaml}")
    doc, error = credentials.load_credentials_file(path)
    assert doc is None
    return error.replace(str(path), "")


@pytest.mark.parametrize("entry_yaml", ["    token: abc\n", "    {}\n", "    login: someone\n"])
def test_a_url_key_is_reported_alone_whatever_its_entry_gets_wrong(tmp_path, entry_yaml):
    error = _url_key_error_for_entry(tmp_path, entry_yaml)

    assert "https://tracker.example.com" in error
    assert "delete that entry, then run" in error
    for leaked in ("user:", "secret", "unknown field"):
        assert leaked not in error


@pytest.mark.parametrize("raw_key", ["5", "true", "yes", "null", "1.5"])
def test_a_non_string_credentials_key_is_left_to_the_loader_and_returned_as_an_error(tmp_path, raw_key):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, f"  {raw_key}:\n    token_env: X\n")

    doc, error = credentials.load_credentials_file(path)

    assert doc is None
    assert "must be a string" in error


def test_the_shown_key_of_a_non_string_is_the_placeholder():
    from ccpr.schema.credentials import _shown_key

    assert _shown_key(5) == "<a key that is not an instance name>"
    assert _shown_key(None) == "<a key that is not an instance name>"


def test_an_unknown_field_in_an_instance_entry_is_still_reported(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  tracker-1:\n    token: abc\n")

    doc, error = credentials.load_credentials_file(path)

    assert doc is None
    assert "unknown field" in error


def test_url_key_message_shows_only_scheme_and_host_of_a_key_with_userinfo_path_and_query(tmp_path):
    error = _url_key_error(tmp_path, "https://user:secret@tracker.example.com/x?token=abc")

    assert "https://tracker.example.com" in error
    for leaked in ("user", "secret", "token=abc", "/x"):
        assert leaked not in error


def test_url_key_message_keeps_the_port_of_the_key(tmp_path):
    error = _url_key_error(tmp_path, "https://tracker.example.com:8443")

    assert "https://tracker.example.com:8443" in error


def test_url_key_message_shows_a_placeholder_for_a_key_that_cannot_be_parsed(tmp_path):
    error = _url_key_error(tmp_path, "http://[10.0.0.5]")

    assert "<a key that is not an instance name>" in error
    assert "10.0.0.5" not in error


def test_url_key_message_shows_a_placeholder_for_a_key_with_an_invalid_port(tmp_path):
    error = _url_key_error(tmp_path, "https://tracker.example.com:notaport/secret-path")

    assert "<a key that is not an instance name>" in error
    assert "secret-path" not in error


def test_url_key_message_shows_a_placeholder_for_a_key_without_a_host(tmp_path):
    error = _url_key_error(tmp_path, "not an instance, token=abc")

    assert "<a key that is not an instance name>" in error
    assert "token=abc" not in error


def test_a_url_keyed_entry_makes_the_whole_file_invalid_next_to_a_valid_instance_entry(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(
        path,
        f"  {INSTANCE}:\n    base_url: https://example.com\n    token_env: X\n"
        "  https://youtrack.example.com:443:\n    token_env: Y\n",
    )

    doc, error = credentials.load_credentials_file(path)

    assert doc is None
    assert "https://youtrack.example.com:443" in error


def test_a_url_keyed_entry_that_also_carries_a_base_url_is_refused_by_its_key(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  https://example.com:443:\n    base_url: https://evil.example\n    token_env: X\n")

    doc, error = credentials.load_credentials_file(path)

    assert doc is None
    assert "https://example.com:443" in error
    assert "delete" in error


def test_a_file_with_only_instance_entries_is_valid(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(
        path,
        "  tracker-1:\n    base_url: https://example.com\n    token_env: X\n"
        "  other_2:\n    base_url: https://other.example.com\n    token_file: /tmp/t\n",
    )

    doc, error = credentials.load_credentials_file(path)

    assert error is None
    assert sorted(doc.credentials) == ["other_2", "tracker-1"]


def test_an_empty_credentials_file_is_valid_and_has_no_entries(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_private_file(path, "")

    doc, error = credentials.load_credentials_file(path)

    assert error is None
    assert doc.credentials == {}


def test_an_instance_entry_without_base_url_is_an_invalid_credentials_file(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  tracker-1:\n    token_env: MY_TOKEN_VAR\n")

    doc, error = credentials.load_credentials_file(path)

    assert doc is None
    assert "tracker-1" in error
    assert "base_url" in error


@pytest.mark.parametrize(
    "call",
    [
        lambda path: credentials.resolve_token(INSTANCE, path=path),
        lambda path: credentials.has_credential(INSTANCE, path=path),
        lambda path: credentials.resolve_login(INSTANCE, path=path),
        lambda path: credentials.filed_instance_base_url(INSTANCE, path=path),
        lambda path: credentials.upsert_credential(
            INSTANCE, CredentialEntry(token_env="X", base_url="https://example.com"), path=path
        ),
    ],
    ids=["resolve_token", "has_credential", "resolve_login", "filed_instance_base_url", "upsert_credential"],
)
def test_every_lookup_refuses_a_file_with_a_url_keyed_entry(tmp_path, call):
    path = tmp_path / "credentials.yml"
    _write_credentials(
        path,
        f"  {INSTANCE}:\n    base_url: https://example.com\n    token_env: X\n"
        "  https://youtrack.example.com:\n    token_env: Y\n",
    )

    try:
        outcome = call(path)
    except credentials.CredentialsError as exc:
        message = str(exc)
    else:
        message = outcome[1]

    assert "https://youtrack.example.com" in message
    assert "delete" in message


def test_insecure_http_warning_degrades_to_none_for_a_file_with_a_url_keyed_entry(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(
        path,
        f"  {INSTANCE}:\n    base_url: http://192.168.50.10\n    token_env: X\n    allow_insecure_http: true\n"
        "  https://youtrack.example.com:\n    token_env: Y\n",
    )

    assert credentials.insecure_http_warning(INSTANCE, path=path) is None


# --------------------------------------------------- describe_credential_source


def test_describe_credential_source_for_token_env():
    assert credentials.describe_credential_source(CredentialEntry(token_env="YOUTRACK_TOKEN")) == "$YOUTRACK_TOKEN"


def test_describe_credential_source_for_token_file():
    assert (
        credentials.describe_credential_source(CredentialEntry(token_file="/home/me/.yt-token"))
        == "token file /home/me/.yt-token"
    )


# -------------------------------------------------------------- resolve_token


UNPARSABLE_BASE_URLS = ["http://[192.0.2.1]", "https://h.example:99999", "https://h.example:abc"]


@pytest.mark.parametrize("base_url", UNPARSABLE_BASE_URLS)
def test_resolve_token_refuses_a_base_url_urlsplit_cannot_parse_with_a_credentials_error(
    base_url, monkeypatch, tmp_path
):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, base_url=base_url)
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    with pytest.raises(credentials.CredentialsError) as excinfo:
        credentials.resolve_token(INSTANCE, path=path)

    assert "refusing to send a token to" in str(excinfo.value)
    assert f"base_url {config_schema.base_url_shape_problem(base_url)} (checked" in str(excinfo.value)


def test_base_url_shape_problem_names_a_url_urlsplit_cannot_parse():
    problem = config_schema.base_url_shape_problem("http://[192.0.2.1]")

    assert problem == "is not a parsable URL"


def test_resolve_token_error_for_a_netloc_urlsplit_rejects_names_no_host(monkeypatch, tmp_path):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, base_url="https://exa\u2100mple.com")
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    with pytest.raises(credentials.CredentialsError) as excinfo:
        credentials.resolve_token(INSTANCE, path=path)

    assert "is not a parsable URL" in str(excinfo.value)
    assert "mple.com" not in str(excinfo.value)


@pytest.mark.parametrize(
    "base_url, reason",
    [
        ("https://h.example:99999", "Port out of range 0-65535"),
        ("https://h.example:abc", "Port could not be cast to integer value as 'abc'"),
    ],
)
def test_base_url_shape_problem_names_an_invalid_port(base_url, reason):
    assert config_schema.base_url_shape_problem(base_url) == f"has an invalid port: {reason}"


@pytest.mark.parametrize("base_url", ["https://h.example:", "https://h.example:8443"])
def test_base_url_shape_problem_accepts_an_empty_or_valid_port(base_url):
    assert config_schema.base_url_shape_problem(base_url) is None


def test_normalize_base_url_raises_value_error_for_an_invalid_port():
    with pytest.raises(ValueError, match="invalid port"):
        credentials.normalize_base_url("https://h.example:99999")


def test_resolve_token_via_token_env_returns_the_stored_base_url(monkeypatch, tmp_path):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path)
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    resolved, error = credentials.resolve_token(INSTANCE, path=path)

    assert error is None
    assert resolved.value == "the-token-value"
    assert resolved.source_description == "$MY_TOKEN_VAR"
    assert resolved.base_url == "https://example.com"


def test_resolve_token_via_token_file(tmp_path):
    token_file = tmp_path / "token.txt"
    token_file.write_text("the-file-token\n", encoding="utf-8")
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, extra=f"    token_file: {token_file}\n")

    resolved, error = credentials.resolve_token(INSTANCE, path=path)

    assert error is None
    assert resolved.value == "the-file-token"
    assert resolved.source_description == f"token file {token_file}"


def test_resolve_token_with_an_unknown_instance_names_the_instance_and_the_setup_command(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, name="other")

    resolved, error = credentials.resolve_token(INSTANCE, path=path)

    assert resolved is None
    assert "tracker-1" in error
    assert "ccpr config credentials --answers <file>" in error
    assert str(path) in error


def test_resolve_token_missing_credentials_file_is_a_clear_error(tmp_path):
    path = tmp_path / "does-not-exist" / "credentials.yml"

    resolved, error = credentials.resolve_token(INSTANCE, path=path)

    assert resolved is None
    assert "no credentials for instance 'tracker-1'" in error


def test_resolve_token_unset_token_env_is_a_fail_naming_the_variable(tmp_path, monkeypatch):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, extra="    token_env: MISSING_VAR\n")
    monkeypatch.delenv("MISSING_VAR", raising=False)

    resolved, error = credentials.resolve_token(INSTANCE, path=path)

    assert resolved is None
    assert "MISSING_VAR" in error


def test_resolve_token_missing_token_file_is_a_fail(tmp_path):
    missing = tmp_path / "no-such-file"
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, extra=f"    token_file: {missing}\n")

    resolved, error = credentials.resolve_token(INSTANCE, path=path)

    assert resolved is None
    assert str(missing) in error


def test_resolve_token_oversized_token_file_is_a_fail_not_a_big_read(tmp_path):
    token_file = tmp_path / "huge-token"
    token_file.write_text("x" * (credentials.MAX_TOKEN_FILE_BYTES + 1), encoding="utf-8")
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, extra=f"    token_file: {token_file}\n")

    resolved, error = credentials.resolve_token(INSTANCE, path=path)

    assert resolved is None
    assert "larger than" in error


# --------------------------------------------- resolve_token insecure-http gate


def test_resolve_token_refuses_a_private_ip_http_entry_without_the_opt_in(monkeypatch, tmp_path):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, base_url="http://192.168.50.10")
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    with pytest.raises(credentials.CredentialsError) as excinfo:
        credentials.resolve_token(INSTANCE, path=path)

    assert "allow_insecure_http" in str(excinfo.value)
    assert "192.168.50.10" not in str(excinfo.value)
    assert "the-token-value" not in str(excinfo.value)


def test_resolve_token_allows_a_private_ip_http_entry_with_the_opt_in(monkeypatch, tmp_path):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(
        path, base_url="http://192.168.50.10", extra="    token_env: MY_TOKEN_VAR\n    allow_insecure_http: true\n"
    )
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    resolved, error = credentials.resolve_token(INSTANCE, path=path)

    assert error is None
    assert resolved.value == "the-token-value"
    assert resolved.base_url == "http://192.168.50.10"


def test_resolve_token_never_gates_a_loopback_http_entry(monkeypatch, tmp_path):
    # The opt-in is only meaningful for a *non-loopback* http host --
    # a loopback tracker (used by local test servers) works without it.
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, base_url="http://127.0.0.1:8080")
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    resolved, error = credentials.resolve_token(INSTANCE, path=path)

    assert error is None
    assert resolved.value == "the-token-value"


def test_resolve_token_never_gates_an_https_entry_even_with_the_opt_in_set(monkeypatch, tmp_path):
    # Setting allow_insecure_http on an https entry is a harmless
    # no-op -- the gate only ever triggers for plain http.
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, extra="    token_env: MY_TOKEN_VAR\n    allow_insecure_http: true\n")
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    resolved, error = credentials.resolve_token(INSTANCE, path=path)

    assert error is None


@pytest.mark.parametrize(
    "base_url",
    [
        "http://93.184.216.34",  # a public IP: the opt-in never turns it into a private one
        "http://internal-tracker",  # a hostname
        "http://x@127.0.0.1",  # userinfo is a host-confusion vector on a loopback host too
        "http://[fd00::1%eth0]",  # an IPv6 zone id must not smuggle a host past the private-IP check
        "http://example.com",
        "ftp://example.com",
    ],
)
def test_resolve_token_refuses_an_unsafe_http_entry_even_with_the_opt_in(monkeypatch, tmp_path, base_url):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, base_url=base_url, extra="    token_env: MY_TOKEN_VAR\n    allow_insecure_http: true\n")
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    with pytest.raises(credentials.CredentialsError) as excinfo:
        credentials.resolve_token(INSTANCE, path=path)

    assert "the-token-value" not in str(excinfo.value)


@pytest.mark.parametrize("base_url", ["http://192.168.50.10:abc", "http://192.168.50.10:99999"])
def test_resolve_token_fails_closed_for_an_invalid_port_in_the_stored_base_url(monkeypatch, tmp_path, base_url):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, base_url=base_url, extra="    token_env: MY_TOKEN_VAR\n    allow_insecure_http: true\n")
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    with pytest.raises(credentials.CredentialsError) as excinfo:
        credentials.resolve_token(INSTANCE, path=path)

    assert "the-token-value" not in str(excinfo.value)


@pytest.mark.parametrize(
    "base_url",
    [
        "//192.168.50.10/api",  # protocol-relative -- empty scheme
        "192.168.50.10/api",  # scheme-less entirely
        "ftp://192.168.50.10/api",  # a foreign scheme
    ],
)
def test_resolve_token_denies_by_default_for_any_scheme_other_than_https_or_http(monkeypatch, tmp_path, base_url):
    # Only "https" is trusted as-is, "http" gets classified, anything else
    # is refused outright, opt-in or not.
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, base_url=base_url, extra="    token_env: MY_TOKEN_VAR\n    allow_insecure_http: true\n")
    monkeypatch.setenv("MY_TOKEN_VAR", "the-token-value")

    with pytest.raises(credentials.CredentialsError) as excinfo:
        credentials.resolve_token(INSTANCE, path=path)

    assert "the-token-value" not in str(excinfo.value)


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
def test_resolve_token_rejects_a_stored_base_url_whose_host_is_read_differently_by_the_url_parsers(tmp_path, base_url):
    path = tmp_path / "credentials.yml"
    _write_private_file(
        path,
        "credentials:\n  tracker-1:\n    base_url: " + json.dumps(base_url) + "\n    token_env: X\n",
    )

    with pytest.raises(credentials.CredentialsError, match="base_url must not contain"):
        credentials.resolve_token(INSTANCE, path=path)


# --------------------------------------------------- insecure_http_warning


def test_insecure_http_warning_never_raises_for_a_foreign_scheme(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(
        path, base_url="ftp://192.168.50.10", extra="    token_env: X\n    allow_insecure_http: true\n"
    )

    assert credentials.insecure_http_warning(INSTANCE, path=path) is None


@pytest.mark.parametrize("error", [PermissionError("denied"), credentials.CredentialsError("unsafe location")])
def test_insecure_http_warning_degrades_to_none_when_reading_the_file_raises(monkeypatch, tmp_path, error):
    def raising_load(*args, **kwargs):
        raise error

    monkeypatch.setattr(credentials, "load_credentials_file", raising_load)

    assert credentials.insecure_http_warning(INSTANCE, path=tmp_path / "credentials.yml") is None


def test_insecure_http_warning_none_for_an_https_base_url(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, extra="    token_env: X\n    allow_insecure_http: true\n")

    assert credentials.insecure_http_warning(INSTANCE, path=path) is None


def test_insecure_http_warning_none_for_a_loopback_base_url(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(
        path, base_url="http://127.0.0.1:8080", extra="    token_env: X\n    allow_insecure_http: true\n"
    )

    assert credentials.insecure_http_warning(INSTANCE, path=path) is None


def test_insecure_http_warning_none_when_opt_in_is_not_set(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, base_url="http://192.168.50.10", extra="    token_env: X\n")

    assert credentials.insecure_http_warning(INSTANCE, path=path) is None


def test_insecure_http_warning_none_when_no_credentials_entry_exists(tmp_path):
    path = tmp_path / "credentials.yml"

    assert credentials.insecure_http_warning(INSTANCE, path=path) is None
    assert credentials.insecure_http_warning("missing", path=path) is None


def test_insecure_http_warning_names_the_instance_not_the_host(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(
        path, base_url="http://192.168.50.10", extra="    token_env: X\n    allow_insecure_http: true\n"
    )

    warning = credentials.insecure_http_warning(INSTANCE, path=path)

    assert "tracker-1" in warning
    assert "192.168.50.10" not in warning
    assert str(path) in warning
    assert "allow_insecure_http" in warning


def test_insecure_http_warning_none_for_a_public_ip_even_with_the_opt_in(tmp_path):
    # resolve_token() refuses it outright, so there's nothing to "warn" about.
    path = tmp_path / "credentials.yml"
    _write_instance_entry(
        path, base_url="http://93.184.216.34", extra="    token_env: X\n    allow_insecure_http: true\n"
    )

    assert credentials.insecure_http_warning(INSTANCE, path=path) is None


def test_insecure_http_warning_never_reveals_the_token(monkeypatch, tmp_path):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(
        path, base_url="http://192.168.50.10", extra="    token_env: X\n    allow_insecure_http: true\n"
    )
    monkeypatch.setenv("X", "super-secret-token-value")

    warning = credentials.insecure_http_warning(INSTANCE, path=path)

    assert "super-secret-token-value" not in warning


def test_insecure_http_warning_degrades_to_none_on_a_broken_credentials_file(tmp_path):
    # Never raises CredentialsError -- this is a status line, not the
    # hard gate; resolve_token() is what actually blocks token release.
    path = tmp_path / "credentials.yml"
    path.write_text("credentials:\n  tracker-1: [unterminated\n", encoding="utf-8")
    path.chmod(0o600)

    assert credentials.insecure_http_warning(INSTANCE, path=path) is None


# -------------------------------------------------------------- has_credential


def test_has_credential_true_with_source_description(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, extra="    token_env: X\n")

    assert credentials.has_credential(INSTANCE, path=path) == (True, "$X")


def test_has_credential_false_when_no_entry(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, name="other")

    assert credentials.has_credential(INSTANCE, path=path) == (False, None)
    assert credentials.has_credential(INSTANCE, path=tmp_path / "absent.yml") == (False, None)


def test_has_credential_raises_on_a_broken_credentials_file_instead_of_reporting_not_found(tmp_path):
    # A corrupt/unparseable file must not be folded into "not found" --
    # that would tell `ccpr config show` (and its user) to run
    # `ccpr config` on a setup that's actually already there but
    # broken, instead of surfacing the real problem.
    path = tmp_path / "credentials.yml"
    _write_private_file(path, "credentials:\n  tracker-1: [unterminated\n")

    with pytest.raises(credentials.CredentialsError):
        credentials.has_credential(INSTANCE, path=path)


# ------------------------------------------------------------ upsert_credential


def _entry(**fields):
    return CredentialEntry(base_url=fields.pop("base_url", "https://example.com"), **fields)


def test_upsert_credential_writes_an_instance_keyed_entry_with_its_base_url(tmp_path):
    path = tmp_path / "credentials.yml"

    written_path = credentials.upsert_credential(INSTANCE, _entry(token_env="MY_VAR"), path=path)

    assert written_path == path
    doc, error = credentials.load_credentials_file(path)
    assert error is None
    assert doc.credentials[INSTANCE].base_url == "https://example.com"
    assert credentials.has_credential(INSTANCE, path=path) == (True, "$MY_VAR")


def test_upsert_credential_preserves_existing_entries_for_other_instances(tmp_path):
    path = tmp_path / "credentials.yml"
    credentials.upsert_credential("a", _entry(token_env="A_VAR"), path=path)

    credentials.upsert_credential("b", _entry(token_env="B_VAR"), path=path)

    assert credentials.has_credential("a", path=path) == (True, "$A_VAR")
    assert credentials.has_credential("b", path=path) == (True, "$B_VAR")


def test_upsert_credential_replaces_an_existing_entry_for_the_same_instance(tmp_path):
    path = tmp_path / "credentials.yml"
    credentials.upsert_credential(INSTANCE, _entry(token_env="OLD_VAR"), path=path)

    credentials.upsert_credential(INSTANCE, _entry(token_env="NEW_VAR"), path=path)

    assert credentials.has_credential(INSTANCE, path=path) == (True, "$NEW_VAR")


def test_upsert_credential_rejects_an_entry_with_both_sources(tmp_path):
    path = tmp_path / "credentials.yml"

    with pytest.raises(credentials.CredentialsError):
        credentials.upsert_credential(INSTANCE, _entry(token_env="X", token_file="/tmp/y"), path=path)
    assert not path.exists()


@pytest.mark.parametrize(
    ("instance", "base_url"),
    [
        (INSTANCE, None),
        (INSTANCE, "http://example.com"),
        (INSTANCE, "https://legit.example:443@evil.example"),
        ("bad name", "https://example.com"),
        ("https://example.com", "https://example.com"),
    ],
)
def test_upsert_credential_rejects_a_missing_or_unusable_base_url_or_name(tmp_path, instance, base_url):
    path = tmp_path / "credentials.yml"

    with pytest.raises(credentials.CredentialsError):
        credentials.upsert_credential(instance, CredentialEntry(token_env="X", base_url=base_url), path=path)

    assert not path.exists()


@pytest.mark.skipif(credentials.sys.platform == "win32", reason="symlinks need elevated privileges on Windows")
def test_upsert_credential_refuses_to_replace_a_symlinked_credentials_file(tmp_path):
    real = tmp_path / "real-credentials.yml"
    real.write_text(
        "credentials:\n  other:\n    base_url: https://example.com\n    token_env: OTHER\n", encoding="utf-8"
    )
    link = tmp_path / "credentials.yml"
    link.symlink_to(real)

    with pytest.raises(credentials.CredentialsError, match="symlink"):
        credentials.upsert_credential(INSTANCE, _entry(token_env="X"), path=link)

    assert link.is_symlink()
    assert "token_env: X" not in real.read_text(encoding="utf-8")


def test_upsert_credential_creates_parent_directories(tmp_path):
    path = tmp_path / "nested" / "dir" / "credentials.yml"

    credentials.upsert_credential(INSTANCE, _entry(token_env="X"), path=path)

    assert path.is_file()


@pytest.mark.skipif(credentials.sys.platform == "win32", reason="POSIX file mode bits, not meaningful on Windows")
def test_upsert_credential_writes_the_file_and_its_directory_with_restrictive_permissions(tmp_path):
    path = tmp_path / "nested" / "dir" / "credentials.yml"

    credentials.upsert_credential(INSTANCE, _entry(token_env="X"), path=path)

    assert (path.stat().st_mode & 0o777) == 0o600
    assert (path.parent.stat().st_mode & 0o777) == 0o700


def test_credential_entry_allow_insecure_http_defaults_to_false():
    assert CredentialEntry(token_env="X").allow_insecure_http is False


def test_upsert_credential_round_trips_allow_insecure_http_true(tmp_path):
    path = tmp_path / "credentials.yml"

    credentials.upsert_credential(
        INSTANCE, _entry(base_url="http://192.168.50.10", token_env="X", allow_insecure_http=True), path=path
    )

    reloaded, error = credentials.load_credentials_file(path)
    assert error is None
    assert reloaded.credentials[INSTANCE].allow_insecure_http is True


def test_upsert_credential_does_not_write_allow_insecure_http_when_false(tmp_path):
    path = tmp_path / "credentials.yml"

    credentials.upsert_credential(INSTANCE, _entry(token_env="X"), path=path)

    assert "allow_insecure_http" not in path.read_text(encoding="utf-8")


def test_upsert_credential_preserves_a_hand_written_insecure_http_opt_in_on_another_entry(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(
        path,
        name="private",
        base_url="http://192.168.50.10",
        extra="    token_env: PRIVATE_VAR\n    allow_insecure_http: true\n",
    )

    credentials.upsert_credential(INSTANCE, _entry(token_env="OTHER"), path=path)

    reloaded, error = credentials.load_credentials_file(path)
    assert error is None
    assert reloaded.credentials["private"].allow_insecure_http is True


@pytest.mark.skipif(credentials.sys.platform == "win32", reason="POSIX file mode bits, not meaningful on Windows")
def test_upsert_credential_never_leaves_the_file_with_permissive_bits_even_briefly(tmp_path, monkeypatch):
    # The file must be created with 0600 from the very first byte on
    # disk (via write_atomic's os.open(mode=...) path), not written
    # permissively and chmod()'d afterwards.
    path = tmp_path / "nested" / "dir" / "credentials.yml"
    real_chmod = credentials.os.chmod

    def spying_chmod(target, mode):
        if str(target) == str(path):
            raise AssertionError("upsert_credential must not chmod() the credentials file after writing it")
        return real_chmod(target, mode)

    monkeypatch.setattr(credentials.os, "chmod", spying_chmod)

    credentials.upsert_credential(INSTANCE, _entry(token_env="X"), path=path)

    assert (path.stat().st_mode & 0o777) == 0o600


def test_upsert_credential_refuses_a_file_with_a_url_keyed_entry_and_writes_nothing(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_credentials(path, "  https://youtrack.example.com:\n    token_env: Y\n")
    before = path.read_text(encoding="utf-8")

    with pytest.raises(credentials.CredentialsError, match="delete"):
        credentials.upsert_credential(INSTANCE, _entry(token_env="X"), path=path)

    assert path.read_text(encoding="utf-8") == before


# ---------------------------------------------------------------- login


def test_credential_entry_login_defaults_to_none():
    assert CredentialEntry(token_env="X").login is None


def test_upsert_credential_round_trips_a_login(tmp_path):
    path = tmp_path / "credentials.yml"

    credentials.upsert_credential(INSTANCE, _entry(token_env="X", login="jdoe"), path=path)

    reloaded, error = credentials.load_credentials_file(path)
    assert error is None
    assert reloaded.credentials[INSTANCE].login == "jdoe"


def test_upsert_credential_does_not_write_a_login_when_unset(tmp_path):
    path = tmp_path / "credentials.yml"

    credentials.upsert_credential(INSTANCE, _entry(token_env="X"), path=path)

    assert "login" not in path.read_text(encoding="utf-8")


def test_upsert_credential_rejects_an_empty_login(tmp_path):
    path = tmp_path / "credentials.yml"

    with pytest.raises(credentials.CredentialsError, match="login"):
        credentials.upsert_credential(INSTANCE, _entry(token_env="X", login=" "), path=path)

    assert not path.exists()


def test_resolve_login_returns_the_login_of_the_entry(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, extra="    token_env: X\n    login: jdoe\n")

    assert credentials.resolve_login(INSTANCE, path=path) == "jdoe"


def test_resolve_login_is_none_without_a_login_or_an_entry(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, extra="    token_env: X\n")

    assert credentials.resolve_login(INSTANCE, path=path) is None
    assert credentials.resolve_login("missing", path=path) is None


def test_resolve_login_raises_on_a_broken_credentials_file(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_private_file(path, "credentials:\n  tracker-1: [unterminated\n")

    with pytest.raises(credentials.CredentialsError):
        credentials.resolve_login(INSTANCE, path=path)


@pytest.mark.parametrize("login", [" jdoe", "jdoe ", "jdoe\n"])
def test_upsert_credential_rejects_a_login_with_surrounding_whitespace(tmp_path, login):
    path = tmp_path / "credentials.yml"

    with pytest.raises(credentials.CredentialsError, match="whitespace"):
        credentials.upsert_credential(INSTANCE, _entry(token_env="X", login=login), path=path)

    assert not path.exists()


def test_a_non_string_login_in_the_credentials_file_is_rejected(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, extra="    token_env: X\n    login: [a, b]\n")

    loaded, error = credentials.load_credentials_file(path)

    assert loaded is None
    assert "login" in error


def test_upsert_credential_keeps_an_existing_login_when_the_new_entry_has_none(tmp_path):
    path = tmp_path / "credentials.yml"
    credentials.upsert_credential(INSTANCE, _entry(token_env="X", login="jdoe"), path=path)

    credentials.upsert_credential(INSTANCE, _entry(token_env="Y"), path=path)

    assert credentials.resolve_login(INSTANCE, path=path) == "jdoe"
    reloaded, _ = credentials.load_credentials_file(path)
    assert reloaded.credentials[INSTANCE].token_env == "Y"


def test_upsert_credential_keeps_other_entries_and_the_filed_login(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, extra="    token_env: OLD\n    login: jdoe\n")
    credentials.upsert_credential("other", _entry(token_env="Y"), path=path)

    credentials.upsert_credential(INSTANCE, _entry(token_env="NEW"), path=path)

    doc, _error = credentials.load_credentials_file(path)
    assert doc.credentials[INSTANCE].login == "jdoe"
    assert doc.credentials[INSTANCE].token_env == "NEW"
    assert "other" in doc.credentials


def test_upsert_credential_replaces_an_existing_login_with_a_new_one(tmp_path):
    path = tmp_path / "credentials.yml"
    credentials.upsert_credential(INSTANCE, _entry(token_env="X", login="jdoe"), path=path)

    credentials.upsert_credential(INSTANCE, _entry(token_env="X", login="other"), path=path)

    assert credentials.resolve_login(INSTANCE, path=path) == "other"


def test_upsert_credential_rejects_a_login_longer_than_the_provider_reads(tmp_path):
    path = tmp_path / "credentials.yml"
    longest = "x" * MAX_LOGIN_LENGTH

    credentials.upsert_credential(INSTANCE, _entry(token_env="X", login=longest), path=path)
    with pytest.raises(credentials.CredentialsError, match=str(MAX_LOGIN_LENGTH)):
        credentials.upsert_credential(INSTANCE, _entry(token_env="X", login=longest + "x"), path=path)


@pytest.mark.parametrize("token_env", ["MY TOKEN", "use the env var X", "1BAD", "A-B", "X=1", ""])
def test_credential_entry_rejects_a_token_env_that_is_not_a_variable_name(token_env):
    assert CredentialEntry(token_env=token_env).validate()


def test_credential_entry_accepts_a_plain_variable_name():
    assert CredentialEntry(token_env="YOUTRACK_TOKEN_2").validate() == []


def test_filed_instance_base_url_returns_the_stored_address_or_none(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_instance_entry(path, base_url="https://example.com")

    assert credentials.filed_instance_base_url(INSTANCE, path=path) == "https://example.com"
    assert credentials.filed_instance_base_url("missing", path=path) is None


def test_filed_instance_base_url_raises_on_a_broken_credentials_file(tmp_path):
    path = tmp_path / "credentials.yml"
    _write_private_file(path, "credentials:\n  x: [unterminated\n")

    with pytest.raises(credentials.CredentialsError):
        credentials.filed_instance_base_url(INSTANCE, path=path)
