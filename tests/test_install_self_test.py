"""Tests for `ccpr.install.self_test` -- post-install/session-start verification."""

import http.server
import json
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest
import yaml

from ccpr import credentials
from ccpr.install.legacy import find_legacy_entries
from ccpr.install.self_test import REGISTRY_MISSING_REASON, CheckResult, self_test
from ccpr.install.settings import PERMISSION_RULES, hook_command

FIXTURE_CCPR_ROOT = Path(__file__).resolve().parent / "fixtures" / "ccpr_root"


@pytest.fixture
def ccpr_root(tmp_path):
    dest = tmp_path / "ccpr_root"
    shutil.copytree(FIXTURE_CCPR_ROOT, dest)
    return dest


def _healthy_settings():
    def group(name, matcher=None):
        entry = {"hooks": [{"type": "command", "command": hook_command(name), "timeout": 30}]}
        return dict(entry, matcher=matcher) if matcher else entry

    return {
        "hooks": {
            "PreToolUse": [group("team-guard", "Agent|Task")],
            "SessionStart": [group("session-start")],
            "UserPromptSubmit": [group("prompt-status")],
            "SubagentStart": [group("subagent-start")],
        },
        "permissions": {kind: list(rules) for kind, rules in PERMISSION_RULES.items()},
    }


def _write_healthy_project(ccpr_root, project_root):
    agents_dir = project_root / ".claude" / "agents"
    agents_dir.mkdir(parents=True)
    for src in (ccpr_root / "agents").glob("*.md"):
        (agents_dir / src.name).write_bytes(src.read_bytes())

    settings_path = project_root / ".claude" / "settings.json"
    settings_path.write_text(json.dumps(_healthy_settings(), indent=2) + "\n", encoding="utf-8")


def _fails(results):
    return [r for r in results if r.status == "fail"]


def test_healthy_install_has_no_failures(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)

    results = self_test(project_root, ccpr_root)

    assert _fails(results) == []
    assert all(isinstance(r, CheckResult) for r in results)


def test_missing_agent_copy_is_a_fail(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    (project_root / ".claude" / "agents" / "agent-one.md").unlink()

    results = self_test(project_root, ccpr_root)

    fails = _fails(results)
    assert any("agent-one.md" in r.message for r in fails)
    assert any(r.id == "agent-copy:agent-one.md" for r in fails)


def test_agent_copy_that_differs_from_source_is_a_fail(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    (project_root / ".claude" / "agents" / "agent-one.md").write_text("tampered\n")

    results = self_test(project_root, ccpr_root)

    assert any("agent-one.md" in r.message and "differs" in r.message for r in _fails(results))


def test_stale_agent_copy_no_longer_shipped_is_a_fail(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)

    # Simulate a previous ccpr init that copied "agent-one.md", followed
    # by the ccpr submodule dropping that agent -- the managed
    # .gitignore block still lists it, but the source is gone.
    (ccpr_root / "agents" / "agent-one.md").unlink()
    gitignore_path = project_root / ".gitignore"
    gitignore_path.write_text(
        "\n".join(
            [
                "# >>> ccpr managed >>>",
                ".claude/agents/agent-one.md",
                ".claude/agents/agent-two.md",
                "# <<< ccpr managed <<<",
                "",
            ]
        ),
        encoding="utf-8",
    )

    results = self_test(project_root, ccpr_root)

    fails = _fails(results)
    assert any(r.id == "agent-copy:agent-one.md" and "stale" in r.message for r in fails)


def _healthy_project_with_own_agent(ccpr_root, tmp_path, name="mobile-dev", source_text=None):
    """A healthy project whose own agent `name` has a source, a copy and a managed block entry."""
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    source = project_root / ".ccpr-custom" / "agents" / f"{name}.md"
    source.parent.mkdir(parents=True)
    text = source_text or f"---\nname: {name}\ndescription: Own agent.\n---\nOwn prompt.\n"
    source.write_text(text, encoding="utf-8")
    (project_root / ".claude" / "agents" / f"{name}.md").write_text(text, encoding="utf-8")
    (project_root / ".gitignore").write_text(
        f"# >>> ccpr managed >>>\n.claude/agents/{name}.md\n# <<< ccpr managed <<<\n", encoding="utf-8"
    )
    return project_root, source


def test_own_agent_with_a_matching_copy_is_ok_and_not_reported_as_stale(ccpr_root, tmp_path):
    project_root, _source = _healthy_project_with_own_agent(ccpr_root, tmp_path)

    results = self_test(project_root, ccpr_root)

    assert _fails(results) == []
    assert any(r.id == "agent-copy:mobile-dev.md" and r.status == "ok" for r in results)


def test_project_agent_copy_that_differs_from_its_source_fails(ccpr_root, tmp_path):
    project_root, _source = _healthy_project_with_own_agent(ccpr_root, tmp_path)
    (project_root / ".claude" / "agents" / "mobile-dev.md").write_text("tampered\n")

    fails = _fails(self_test(project_root, ccpr_root))

    assert [r.id for r in fails] == ["agent-copy:mobile-dev.md"]
    assert "differs" in fails[0].message


def test_own_agent_without_a_copy_is_a_fail(ccpr_root, tmp_path):
    project_root, _source = _healthy_project_with_own_agent(ccpr_root, tmp_path)
    (project_root / ".claude" / "agents" / "mobile-dev.md").unlink()

    fails = _fails(self_test(project_root, ccpr_root))

    assert [r.id for r in fails] == ["agent-copy:mobile-dev.md"]
    assert "missing" in fails[0].message


def test_copy_without_any_source_is_stale(ccpr_root, tmp_path):
    project_root, source = _healthy_project_with_own_agent(ccpr_root, tmp_path)
    source.unlink()

    fails = _fails(self_test(project_root, ccpr_root))

    assert [r.id for r in fails] == ["agent-copy:mobile-dev.md"]
    assert "stale" in fails[0].message and "ccpr init" in fails[0].message


def test_invalid_own_agent_source_is_a_fail_naming_the_file_and_its_copy_is_not_called_stale(ccpr_root, tmp_path):
    project_root, source = _healthy_project_with_own_agent(
        ccpr_root, tmp_path, source_text="---\nname: mobile-dev\n---\nNo description.\n"
    )

    fails = _fails(self_test(project_root, ccpr_root))

    assert [r.id for r in fails] == ["agent-source:mobile-dev"]
    assert str(source) in fails[0].message and "description" in fails[0].message
    assert "stale" not in fails[0].message


def test_symlinked_own_agent_source_is_a_fail(ccpr_root, tmp_path):
    project_root, source = _healthy_project_with_own_agent(ccpr_root, tmp_path)
    real = tmp_path / "elsewhere.md"
    real.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    source.unlink()
    source.symlink_to(real)

    fails = _fails(self_test(project_root, ccpr_root))

    assert [r.id for r in fails] == ["agent-source:mobile-dev"]


def test_own_agent_named_like_a_shipped_agent_fails_as_a_source(ccpr_root, tmp_path):
    project_root, source = _healthy_project_with_own_agent(ccpr_root, tmp_path, name="agent-one")

    fails = _fails(self_test(project_root, ccpr_root))

    assert "agent-source:agent-one" in [r.id for r in fails]


def test_healthy_install_reports_legacy_entries_as_ok(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)

    results = self_test(project_root, ccpr_root)

    assert [(r.id, r.status) for r in results if r.id == "legacy-entries"] == [("legacy-entries", "ok")]


def test_a_single_legacy_entry_is_a_fail_with_a_count_of_one_finding_and_the_finding_as_message(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    (project_root / ".gitmodules").write_text('[submodule ".ccpr"]\n\tpath = .ccpr\n')

    results = self_test(project_root, ccpr_root)

    (legacy,) = [r for r in results if r.id == "legacy-entries"]
    assert legacy.status == "fail"
    assert find_legacy_entries(project_root) == [".gitmodules: submodule path .ccpr"]
    assert legacy.message == "1 finding: .gitmodules: submodule path .ccpr"


def test_several_legacy_entries_are_a_fail_with_their_count_before_the_joined_findings(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    settings_path = project_root / ".claude" / "settings.json"
    data = json.loads(settings_path.read_text())
    data["hooks"]["Legacy"] = [
        {"hooks": [{"type": "command", "command": "python3 .ccpr/hooks/one.py"}]},
        {"hooks": [{"type": "command", "command": "python3 .ccpr/hooks/two.py"}]},
    ]
    settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    (project_root / ".gitmodules").write_text('[submodule ".ccpr"]\n\tpath = .ccpr\n')
    findings = find_legacy_entries(project_root)
    assert len(findings) == 3

    results = self_test(project_root, ccpr_root)

    (legacy,) = [r for r in results if r.id == "legacy-entries"]
    assert legacy.status == "fail"
    assert legacy.message == "3 findings: " + "\n".join(findings)


def test_missing_registry_hook_in_settings_is_a_fail(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    settings_path = project_root / ".claude" / "settings.json"
    data = json.loads(settings_path.read_text())
    del data["hooks"]["UserPromptSubmit"]
    settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    results = self_test(project_root, ccpr_root)

    assert any("UserPromptSubmit" in r.message and "prompt-status" in r.message for r in _fails(results))


def test_missing_sendmessage_deny_is_a_fail(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    settings_path = project_root / ".claude" / "settings.json"
    data = json.loads(settings_path.read_text())
    data["permissions"]["deny"] = []
    settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    results = self_test(project_root, ccpr_root)

    assert any("SendMessage" in r.message for r in _fails(results))


@pytest.mark.parametrize(
    ("kind", "rule"),
    [(kind, rule) for kind, rules in PERMISSION_RULES.items() for rule in rules],
)
def test_each_missing_permission_rule_is_a_fail(ccpr_root, tmp_path, kind, rule):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    settings_path = project_root / ".claude" / "settings.json"
    data = json.loads(settings_path.read_text())
    data["permissions"][kind].remove(rule)
    settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    results = self_test(project_root, ccpr_root)

    assert any(rule in r.message for r in _fails(results))


def test_missing_settings_json_is_a_fail_not_a_crash(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    agents_dir = project_root / ".claude" / "agents"
    agents_dir.mkdir(parents=True)
    for src in (ccpr_root / "agents").glob("*.md"):
        (agents_dir / src.name).write_bytes(src.read_bytes())

    results = self_test(project_root, ccpr_root)

    assert _fails(results) != []
    assert any(r.id == "settings-file" for r in results)


def _result(results, check_id):
    return next((r for r in results if r.id == check_id), None)


def _write_project_config(project_root, text):
    (project_root / "ccpr.config.yml").write_text(text, encoding="utf-8")


def test_missing_ccpr_config_yml_is_info_not_a_failure(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)

    results = self_test(project_root, ccpr_root)

    config_result = _result(results, "config-missing")
    assert config_result is not None
    assert config_result.status == "info"
    assert _fails(results) == []


def test_invalid_ccpr_config_yml_is_a_fail_with_validation_details(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(
        project_root,
        "version: 1\nwork_items:\n  provider: youtrack\ncompanion_level: phase\n",
    )

    results = self_test(project_root, ccpr_root)

    fails = _fails(results)
    assert fails != []
    assert any(r.id.startswith("config-invalid:") for r in fails)
    assert any("youtrack" in r.message.lower() for r in fails)


def test_invalid_config_with_two_independent_issues_gets_two_distinct_ids(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(
        project_root,
        "version: 1\nwork_items:\n  provider: youtrack\ncompanion_level: always\n",
    )

    results = self_test(project_root, ccpr_root)

    fails = _fails(results)
    ids = {r.id for r in fails if r.id.startswith("config-invalid:")}
    assert len(ids) == 2
    assert ids == {"config-invalid:work_items", "config-invalid:companion_level"}


def test_valid_config_with_files_provider_and_existing_workitems_dir_is_ok(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(
        project_root,
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n",
    )
    (project_root / ".ccpr-state" / "workitems").mkdir(parents=True)

    results = self_test(project_root, ccpr_root)

    assert _fails(results) == []
    assert _result(results, "workitems-files").status == "ok"


def test_valid_config_with_files_provider_and_missing_workitems_dir_is_a_warn(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(
        project_root,
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n",
    )

    results = self_test(project_root, ccpr_root)

    assert _fails(results) == []
    workitems_result = _result(results, "workitems-files")
    assert workitems_result.status == "warn"


def test_valid_config_with_files_provider_and_symlinked_workitems_dir_is_a_fail(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(
        project_root,
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n",
    )
    real_dir = tmp_path / "elsewhere"
    real_dir.mkdir()
    (project_root / ".ccpr-state").mkdir(parents=True)
    (project_root / ".ccpr-state" / "workitems").symlink_to(real_dir)

    results = self_test(project_root, ccpr_root)

    workitems_result = _result(results, "workitems-files")
    assert workitems_result.status == "fail"
    assert "symlink" in workitems_result.message.lower()


def _youtrack_config_text(instance="tracker-1"):
    # Since IC-45, ccpr.config.yml never carries a token source -- see
    # ccpr.credentials for where token_env/token_file now live.
    return "\n".join(
        [
            "version: 1",
            "work_items:",
            "  provider: youtrack",
            "  youtrack:",
            f"    instance: {instance}",
            "    project: DEMO",
            "companion_level: phase",
            "",
        ]
    )


@pytest.fixture
def credentials_dir(monkeypatch, tmp_path):
    """Points `CCPR_CONFIG_DIR` at a tmp_path directory -- never the
    real home directory -- so `ccpr.credentials.resolve_token()`
    (called with no `path=` override, exactly like production code)
    reads from an isolated location.
    """
    directory = tmp_path / "ccpr-config-dir"
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(directory))
    return directory


def _write_credentials(directory, base_url, *, token_env=None, token_file=None, allow_insecure_http=None):
    lines = ["credentials:", "  tracker-1:", f"    base_url: {base_url}"]
    if token_env is not None:
        lines.append(f"    token_env: {token_env}")
    if token_file is not None:
        lines.append(f"    token_file: {token_file}")
    if allow_insecure_http is not None:
        lines.append(f"    allow_insecure_http: {'true' if allow_insecure_http else 'false'}")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "credentials.yml"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    # Some environments' default umask (e.g. 002) would otherwise leave
    # this group-writable, tripping ccpr.credentials' own location-safety
    # guard -- these tests aren't exercising that guard, so pin it private.
    if credentials.sys.platform != "win32":
        path.chmod(0o600)
        directory.chmod(0o700)


def test_youtrack_provider_refuses_a_credentials_dir_inside_the_project(ccpr_root, tmp_path, monkeypatch):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(project_root, _youtrack_config_text())
    monkeypatch.setenv("CCPR_CONFIG_DIR", str(project_root / ".ccpr-secrets"))

    results = self_test(project_root, ccpr_root)

    fails = _fails(results)
    assert any(r.id == "workitems-youtrack-token" for r in fails)
    assert any("outside the project" in r.message for r in fails)


def test_youtrack_provider_with_an_unparsable_base_url_is_a_fail_not_an_exception(
    ccpr_root, tmp_path, credentials_dir, monkeypatch
):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(project_root, _youtrack_config_text())
    monkeypatch.setenv("CCPR_TEST_YT_TOKEN", "t")
    _write_credentials(credentials_dir, "http://[192.0.2.1]", token_env="CCPR_TEST_YT_TOKEN")

    results = self_test(project_root, ccpr_root)

    fails = _fails(results)
    assert any(r.id == "workitems-youtrack-token" and "not a parsable URL" in r.message for r in fails)
    assert _result(results, "workitems-youtrack-reachable") is None


def test_youtrack_provider_with_no_matching_credentials_entry_is_a_fail(ccpr_root, tmp_path, credentials_dir):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(project_root, _youtrack_config_text())

    results = self_test(project_root, ccpr_root)

    fails = _fails(results)
    assert any(r.id == "workitems-youtrack-token" for r in fails)
    assert any("no credentials for instance 'tracker-1'" in r.message for r in fails)
    assert any("ccpr config" in r.message for r in fails)
    # No network result should be attempted once the token can't be resolved.
    assert _result(results, "workitems-youtrack-reachable") is None


def test_youtrack_provider_with_a_url_keyed_credentials_entry_is_a_fail_naming_the_key(
    ccpr_root, tmp_path, credentials_dir
):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(project_root, _youtrack_config_text())
    _write_credentials(credentials_dir, "https://youtrack.example.com", token_env="CCPR_TEST_YT_TOKEN")
    credentials_path = credentials_dir / "credentials.yml"
    credentials_path.write_text(
        credentials_path.read_text(encoding="utf-8") + "  https://youtrack.example.com:\n    token_env: X\n",
        encoding="utf-8",
    )

    results = self_test(project_root, ccpr_root)

    fails = _fails(results)
    assert any(r.id == "workitems-youtrack-token" and "https://youtrack.example.com" in r.message for r in fails)
    assert _result(results, "workitems-youtrack-reachable") is None


def test_youtrack_provider_with_unset_token_env_is_a_fail(ccpr_root, tmp_path, monkeypatch, credentials_dir):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(project_root, _youtrack_config_text())
    _write_credentials(credentials_dir, "https://youtrack.invalid", token_env="CCPR_TEST_YT_TOKEN")
    monkeypatch.delenv("CCPR_TEST_YT_TOKEN", raising=False)

    results = self_test(project_root, ccpr_root)

    fails = _fails(results)
    assert any(r.id == "workitems-youtrack-token" for r in fails)
    assert any("CCPR_TEST_YT_TOKEN" in r.message for r in fails)
    # No network result should be attempted once the token can't be resolved.
    assert _result(results, "workitems-youtrack-reachable") is None


def test_youtrack_provider_with_missing_token_file_is_a_fail(ccpr_root, tmp_path, credentials_dir):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    missing_token_path = tmp_path / "no-such-token-file"
    _write_project_config(project_root, _youtrack_config_text())
    _write_credentials(credentials_dir, "https://youtrack.invalid", token_file=str(missing_token_path))

    results = self_test(project_root, ccpr_root)

    fails = _fails(results)
    assert any(r.id == "workitems-youtrack-token" for r in fails)
    assert any(str(missing_token_path) in r.message for r in fails)


def test_youtrack_provider_with_oversized_token_file_is_a_fail_not_a_big_read(ccpr_root, tmp_path, credentials_dir):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    token_path = tmp_path / "huge-token-file"
    token_path.write_text("x" * (8192 + 1), encoding="utf-8")
    _write_project_config(project_root, _youtrack_config_text())
    _write_credentials(credentials_dir, "https://youtrack.invalid", token_file=str(token_path))

    results = self_test(project_root, ccpr_root)

    fails = _fails(results)
    assert any(r.id == "workitems-youtrack-token" for r in fails)
    assert any("larger than" in r.message for r in fails)


def test_youtrack_provider_with_private_ip_http_base_url_without_opt_in_is_a_fail(
    ccpr_root, tmp_path, monkeypatch, credentials_dir
):
    # IC-56: a private-IP http base_url is schema-valid, but resolving
    # its token is still gated on the user-local opt-in -- and this
    # never even attempts a network call (the gate fires before any
    # request is sent, so no real host at 10.0.0.5 is needed here).
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(project_root, _youtrack_config_text())
    _write_credentials(credentials_dir, "http://10.0.0.5:8080", token_env="CCPR_TEST_YT_TOKEN")
    monkeypatch.setenv("CCPR_TEST_YT_TOKEN", "super-secret-token-value")

    results = self_test(project_root, ccpr_root)

    fails = _fails(results)
    assert any(r.id == "workitems-youtrack-token" for r in fails)
    assert any("allow_insecure_http" in r.message for r in fails)
    for r in results:
        assert "super-secret-token-value" not in r.message
    assert _result(results, "workitems-youtrack-reachable") is None


def test_youtrack_provider_with_a_userinfo_base_url_fails_before_any_request(
    ccpr_root, tmp_path, monkeypatch, credentials_dir
):
    # `https://legit:443@evil` is read as host `evil` by urlsplit() and could
    # be read differently by the connect path: refused at validation time, so
    # the live request never happens.
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(project_root, _youtrack_config_text())
    _write_credentials(credentials_dir, "https://legit.invalid:443@evil.invalid", token_env="CCPR_TEST_YT_TOKEN")
    monkeypatch.setenv("CCPR_TEST_YT_TOKEN", "super-secret-token-value")

    results = self_test(project_root, ccpr_root)

    assert _fails(results)
    assert _result(results, "workitems-youtrack-reachable") is None
    for r in results:
        assert "super-secret-token-value" not in r.message


class _YoutrackTestHandler(http.server.BaseHTTPRequestHandler):
    """Minimal stand-in for the YouTrack `/api/users/me` endpoint."""

    response_code = 200
    seen_authorization = []
    redirect_target = None  # set to a path to make the ping path respond 302 there
    project_fields = ["Type", "State", "Priority", "Fix versions", "Sprints"]
    field_listing_code = 200

    def do_GET(self):  # noqa: N802 -- BaseHTTPRequestHandler's naming convention.
        type(self).seen_authorization.append(self.headers.get("Authorization"))
        if type(self).redirect_target is not None and self.path.startswith("/api/users/me"):
            self.send_response(302)
            self.send_header("Location", type(self).redirect_target)
            self.end_headers()
            return
        if "/customFields" in self.path:
            self.send_response(type(self).field_listing_code)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            listing = [{"id": f"pcf-{i}", "field": {"name": n}} for i, n in enumerate(type(self).project_fields)]
            self.wfile.write(json.dumps(listing).encode("utf-8"))
            return
        self.send_response(type(self).response_code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"login": "test-user"}')

    def log_message(self, format, *args):  # noqa: A002 -- silence test server logging.
        pass


@pytest.fixture
def youtrack_server():
    """A local HTTP server standing in for a YouTrack instance. The
    caller sets `_YoutrackTestHandler.response_code` before issuing a
    request to control what it returns.
    """
    _YoutrackTestHandler.response_code = 200
    _YoutrackTestHandler.seen_authorization = []
    _YoutrackTestHandler.redirect_target = None
    _YoutrackTestHandler.project_fields = ["Type", "State", "Priority", "Fix versions", "Sprints"]
    _YoutrackTestHandler.field_listing_code = 200
    server = http.server.HTTPServer(("127.0.0.1", 0), _YoutrackTestHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        thread.join(timeout=5)


def _base_url(server):
    return f"http://127.0.0.1:{server.server_address[1]}"


def test_youtrack_reachable_with_valid_token_is_ok(ccpr_root, tmp_path, monkeypatch, youtrack_server, credentials_dir):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(project_root, _youtrack_config_text())
    _write_credentials(credentials_dir, _base_url(youtrack_server), token_env="CCPR_TEST_YT_TOKEN")
    monkeypatch.setenv("CCPR_TEST_YT_TOKEN", "super-secret-token-value")

    results = self_test(project_root, ccpr_root)

    assert _fails(results) == []
    assert _result(results, "workitems-youtrack-reachable").status == "ok"
    # ping, then field listing
    assert _YoutrackTestHandler.seen_authorization == ["Bearer super-secret-token-value"] * 2


def _self_test_against(youtrack_server, ccpr_root, tmp_path, monkeypatch, credentials_dir, config_text=None):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(project_root, config_text or _youtrack_config_text())
    _write_credentials(credentials_dir, _base_url(youtrack_server), token_env="CCPR_TEST_YT_TOKEN")
    monkeypatch.setenv("CCPR_TEST_YT_TOKEN", "super-secret-token-value")
    return self_test(project_root, ccpr_root)


def test_youtrack_project_with_every_field_has_an_ok_fields_check(
    ccpr_root, tmp_path, monkeypatch, youtrack_server, credentials_dir
):
    results = _self_test_against(youtrack_server, ccpr_root, tmp_path, monkeypatch, credentials_dir)

    assert _result(results, "workitems-youtrack-fields").status == "ok"
    assert _fails(results) == []


def test_youtrack_project_without_a_required_field_is_a_fail_naming_it(
    ccpr_root, tmp_path, monkeypatch, youtrack_server, credentials_dir
):
    _YoutrackTestHandler.project_fields = ["State", "Priority", "Fix versions", "Sprints"]

    results = _self_test_against(youtrack_server, ccpr_root, tmp_path, monkeypatch, credentials_dir)

    fields = _result(results, "workitems-youtrack-fields")
    assert fields.status == "fail"
    assert (
        "youtrack project 'DEMO' has no custom field 'Type' -- add the field to this project in youtrack"
        in fields.message
    )


def test_youtrack_project_without_the_milestone_field_is_a_warn_naming_the_config_key(
    ccpr_root, tmp_path, monkeypatch, youtrack_server, credentials_dir
):
    _YoutrackTestHandler.project_fields = ["Type", "State", "Priority", "Sprints"]

    results = _self_test_against(youtrack_server, ccpr_root, tmp_path, monkeypatch, credentials_dir)

    fields = _result(results, "workitems-youtrack-fields")
    assert fields.status == "warn"
    assert "no field 'Fix versions' (milestone_field)" in fields.message
    assert _fails(results) == []


def test_youtrack_project_without_the_sprint_field_is_a_warn_naming_the_config_key(
    ccpr_root, tmp_path, monkeypatch, youtrack_server, credentials_dir
):
    _YoutrackTestHandler.project_fields = ["Type", "State", "Priority", "Fix versions"]

    results = _self_test_against(youtrack_server, ccpr_root, tmp_path, monkeypatch, credentials_dir)

    fields = _result(results, "workitems-youtrack-fields")
    assert fields.status == "warn"
    assert "no field 'Sprints' (sprint_field)" in fields.message
    assert _fails(results) == []


def test_youtrack_self_test_checks_the_configured_milestone_field(
    ccpr_root, tmp_path, monkeypatch, youtrack_server, credentials_dir
):
    config_text = _youtrack_config_text().replace(
        "    project: DEMO\n", "    project: DEMO\n    milestone_field: Releases\n"
    )

    results = _self_test_against(
        youtrack_server, ccpr_root, tmp_path, monkeypatch, credentials_dir, config_text=config_text
    )

    fields = _result(results, "workitems-youtrack-fields")
    assert fields.status == "warn"
    assert "no field 'Releases' (milestone_field)" in fields.message


def test_youtrack_project_missing_a_required_and_an_optional_field_is_a_fail_naming_both(
    ccpr_root, tmp_path, monkeypatch, youtrack_server, credentials_dir
):
    _YoutrackTestHandler.project_fields = ["State", "Priority", "Sprints"]

    results = _self_test_against(youtrack_server, ccpr_root, tmp_path, monkeypatch, credentials_dir)

    fields = _result(results, "workitems-youtrack-fields")
    assert fields.status == "fail"
    assert "'Type'" in fields.message
    assert "no field 'Fix versions' (milestone_field)" in fields.message


def test_youtrack_field_listing_that_fails_is_a_fail_with_the_request_message(
    ccpr_root, tmp_path, monkeypatch, youtrack_server, credentials_dir
):
    _YoutrackTestHandler.field_listing_code = 500

    results = _self_test_against(youtrack_server, ccpr_root, tmp_path, monkeypatch, credentials_dir)

    fields = _result(results, "workitems-youtrack-fields")
    assert fields.status == "fail"
    assert "not reachable/usable" in fields.message
    assert "super-secret-token-value" not in fields.message


@pytest.mark.parametrize("status", [401, 403])
def test_youtrack_field_listing_refused_for_lack_of_permission_is_a_warn(
    ccpr_root, tmp_path, monkeypatch, youtrack_server, credentials_dir, status
):
    _YoutrackTestHandler.field_listing_code = status

    results = _self_test_against(youtrack_server, ccpr_root, tmp_path, monkeypatch, credentials_dir)

    fields = _result(results, "workitems-youtrack-fields")
    assert fields.status == "warn"
    assert "project custom fields not checked: the token has no permission to list them" in fields.message


def test_youtrack_field_listing_that_is_not_found_is_a_fail(
    ccpr_root, tmp_path, monkeypatch, youtrack_server, credentials_dir
):
    _YoutrackTestHandler.field_listing_code = 404

    results = _self_test_against(youtrack_server, ccpr_root, tmp_path, monkeypatch, credentials_dir)

    assert _result(results, "workitems-youtrack-fields").status == "fail"


def test_youtrack_fields_are_not_checked_when_the_tracker_is_not_reachable(
    ccpr_root, tmp_path, monkeypatch, youtrack_server, credentials_dir
):
    _YoutrackTestHandler.response_code = 401

    results = _self_test_against(youtrack_server, ccpr_root, tmp_path, monkeypatch, credentials_dir)

    assert _result(results, "workitems-youtrack-reachable").status == "fail"
    assert _result(results, "workitems-youtrack-fields") is None


def test_youtrack_reachable_prints_a_checking_line_with_host_and_token_source_not_the_value(
    ccpr_root, tmp_path, monkeypatch, youtrack_server, credentials_dir
):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(project_root, _youtrack_config_text())
    _write_credentials(credentials_dir, _base_url(youtrack_server), token_env="CCPR_TEST_YT_TOKEN")
    monkeypatch.setenv("CCPR_TEST_YT_TOKEN", "super-secret-token-value")

    results = self_test(project_root, ccpr_root)

    checking = _result(results, "workitems-youtrack-checking")
    assert checking is not None
    assert checking.status == "info"
    assert _base_url(youtrack_server) in checking.message
    assert "$CCPR_TEST_YT_TOKEN" in checking.message
    assert "super-secret-token-value" not in checking.message
    # The transparency line must come before the actual request's result.
    ids = [r.id for r in results]
    assert ids.index("workitems-youtrack-checking") < ids.index("workitems-youtrack-reachable")


def test_youtrack_reachable_with_401_is_a_fail_and_never_leaks_the_token(
    ccpr_root, tmp_path, monkeypatch, youtrack_server, credentials_dir
):
    _YoutrackTestHandler.response_code = 401
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(project_root, _youtrack_config_text())
    _write_credentials(credentials_dir, _base_url(youtrack_server), token_env="CCPR_TEST_YT_TOKEN")
    monkeypatch.setenv("CCPR_TEST_YT_TOKEN", "super-secret-token-value")

    results = self_test(project_root, ccpr_root)

    reachable = _result(results, "workitems-youtrack-reachable")
    assert reachable.status == "fail"
    assert "401" in reachable.message
    for r in results:
        assert "super-secret-token-value" not in r.message


def test_youtrack_reachable_with_404_is_a_fail(ccpr_root, tmp_path, monkeypatch, youtrack_server, credentials_dir):
    _YoutrackTestHandler.response_code = 404
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(project_root, _youtrack_config_text())
    _write_credentials(credentials_dir, _base_url(youtrack_server), token_env="CCPR_TEST_YT_TOKEN")
    monkeypatch.setenv("CCPR_TEST_YT_TOKEN", "irrelevant-token")

    results = self_test(project_root, ccpr_root)

    reachable = _result(results, "workitems-youtrack-reachable")
    assert reachable.status == "fail"
    assert "404" in reachable.message


def test_youtrack_reachable_never_follows_a_redirect_off_base_url(
    ccpr_root, tmp_path, monkeypatch, youtrack_server, credentials_dir
):
    # A redirect target on the *same* server: if it were followed, the
    # server would see a second GET (with the Authorization header
    # re-sent) for it. Refusing the redirect must mean that second
    # request never happens, regardless of same- or cross-host target.
    _YoutrackTestHandler.redirect_target = "/elsewhere"
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(project_root, _youtrack_config_text())
    _write_credentials(credentials_dir, _base_url(youtrack_server), token_env="CCPR_TEST_YT_TOKEN")
    monkeypatch.setenv("CCPR_TEST_YT_TOKEN", "super-secret-token-value")

    results = self_test(project_root, ccpr_root)

    reachable = _result(results, "workitems-youtrack-reachable")
    assert reachable.status == "fail"
    assert "302" in reachable.message
    assert len(_YoutrackTestHandler.seen_authorization) == 1
    for r in results:
        assert "super-secret-token-value" not in r.message


def test_youtrack_reachable_never_follows_a_redirect_for_an_http_base_url_with_the_opt_in(
    ccpr_root, tmp_path, monkeypatch, youtrack_server, credentials_dir
):
    # IC-56: setting allow_insecure_http on a *loopback* http entry is
    # a harmless no-op (the gate never triggers for loopback), but it
    # must not somehow weaken the redirect refusal either -- the same
    # single-request assertion as the plain redirect test above, now
    # with the opt-in set.
    _YoutrackTestHandler.redirect_target = "/elsewhere"
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(project_root, _youtrack_config_text())
    _write_credentials(
        credentials_dir, _base_url(youtrack_server), token_env="CCPR_TEST_YT_TOKEN", allow_insecure_http=True
    )
    monkeypatch.setenv("CCPR_TEST_YT_TOKEN", "super-secret-token-value")

    results = self_test(project_root, ccpr_root)

    reachable = _result(results, "workitems-youtrack-reachable")
    assert reachable.status == "fail"
    assert "302" in reachable.message
    assert len(_YoutrackTestHandler.seen_authorization) == 1
    for r in results:
        assert "super-secret-token-value" not in r.message


def test_youtrack_token_with_an_embedded_newline_is_a_fail_and_never_leaks_the_token(
    ccpr_root, tmp_path, monkeypatch, youtrack_server, credentials_dir
):
    # A token containing a control character trips http.client's own
    # header-injection guard when the Authorization header is sent.
    # That guard's own exception message embeds the raw (invalid)
    # header value -- i.e. the token -- so this must be caught and
    # turned into a generic message, not str(exc).
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(project_root, _youtrack_config_text())
    _write_credentials(credentials_dir, _base_url(youtrack_server), token_env="CCPR_TEST_YT_TOKEN")
    monkeypatch.setenv("CCPR_TEST_YT_TOKEN", "secret-value\r\nX-Injected: evil")

    results = self_test(project_root, ccpr_root)

    reachable = _result(results, "workitems-youtrack-reachable")
    assert reachable.status == "fail"
    for r in results:
        assert "secret-value" not in r.message
        assert "X-Injected" not in r.message


def test_youtrack_unreachable_host_is_a_fail(ccpr_root, tmp_path, monkeypatch, credentials_dir):
    # A closed local port -- connection refused, nothing listening.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        closed_port = probe.getsockname()[1]

    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    base_url = f"http://127.0.0.1:{closed_port}"
    _write_project_config(project_root, _youtrack_config_text())
    _write_credentials(credentials_dir, base_url, token_env="CCPR_TEST_YT_TOKEN")
    monkeypatch.setenv("CCPR_TEST_YT_TOKEN", "irrelevant-token")

    results = self_test(project_root, ccpr_root)

    reachable = _result(results, "workitems-youtrack-reachable")
    assert reachable.status == "fail"
    assert "irrelevant-token" not in reachable.message


def test_quick_mode_performs_no_network_access(ccpr_root, tmp_path, monkeypatch, credentials_dir):
    # A non-routable address (TEST-NET-1, RFC 5737) instead of a plain
    # closed port: some sandboxes refuse a closed-port connection
    # immediately too, which would make a network-access bug pass by
    # accident. 192.0.2.1 must hang until our own timeout, so a quick
    # run that actually reached out would make this test slow.
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(project_root, _youtrack_config_text())
    _write_credentials(credentials_dir, "https://192.0.2.1", token_env="CCPR_TEST_YT_TOKEN")
    monkeypatch.setenv("CCPR_TEST_YT_TOKEN", "irrelevant-token")

    started = time.monotonic()
    results = self_test(project_root, ccpr_root, quick=True)
    elapsed = time.monotonic() - started

    assert elapsed < 1.0
    assert _result(results, "workitems-youtrack-reachable") is None
    assert _result(results, "workitems-youtrack-token") is None
    assert _fails(results) == []


def test_quick_mode_still_reports_config_validity(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(
        project_root,
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n",
    )

    results = self_test(project_root, ccpr_root, quick=True)

    assert _result(results, "config-valid").status == "ok"
    assert _result(results, "workitems-files") is None


# ------------------------------------------------ symbolic instance (IC-154)


def _instance_config_text(instance):
    return _youtrack_config_text(instance)


def _write_named_credentials(directory, instance, base_url, token_env="CCPR_TEST_YT_TOKEN"):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "credentials.yml"
    path.write_text(
        f"credentials:\n  {instance}:\n    base_url: {base_url}\n    token_env: {token_env}\n", encoding="utf-8"
    )
    if credentials.sys.platform != "win32":
        path.chmod(0o600)
        directory.chmod(0o700)


def test_youtrack_instance_reaches_the_locally_stored_host_with_its_token(
    ccpr_root, tmp_path, monkeypatch, youtrack_server, credentials_dir
):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(project_root, _instance_config_text("tracker-1"))
    _write_named_credentials(credentials_dir, "tracker-1", _base_url(youtrack_server))
    monkeypatch.setenv("CCPR_TEST_YT_TOKEN", "super-secret-token-value")

    results = self_test(project_root, ccpr_root)

    assert _fails(results) == []
    assert _result(results, "workitems-youtrack-reachable").status == "ok"
    # ping, then field listing
    assert _YoutrackTestHandler.seen_authorization == ["Bearer super-secret-token-value"] * 2
    checking = _result(results, "workitems-youtrack-checking")
    assert "tracker-1" in checking.message
    assert _base_url(youtrack_server) in checking.message
    assert "$CCPR_TEST_YT_TOKEN" in checking.message


def test_youtrack_instance_failure_messages_name_the_instance_not_the_host(
    ccpr_root, tmp_path, monkeypatch, youtrack_server, credentials_dir
):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(project_root, _instance_config_text("tracker-1"))
    _write_named_credentials(credentials_dir, "tracker-1", _base_url(youtrack_server))
    monkeypatch.setenv("CCPR_TEST_YT_TOKEN", "super-secret-token-value")
    _YoutrackTestHandler.response_code = 401

    results = self_test(project_root, ccpr_root)

    failure = _result(results, "workitems-youtrack-reachable")
    assert failure.status == "fail"
    assert "tracker-1" in failure.message
    assert "127.0.0.1" not in failure.message


def test_youtrack_instance_without_a_local_entry_is_a_fail_naming_the_instance(ccpr_root, tmp_path, credentials_dir):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(project_root, _instance_config_text("tracker-1"))

    results = self_test(project_root, ccpr_root)

    token_result = _result(results, "workitems-youtrack-token")
    assert token_result.status == "fail"
    assert "tracker-1" in token_result.message
    assert "ccpr config credentials --answers <file>" in token_result.message
    assert _result(results, "workitems-youtrack-reachable") is None


def test_youtrack_instance_with_a_stored_plain_http_public_host_is_a_fail(
    ccpr_root, tmp_path, monkeypatch, credentials_dir
):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    _write_project_config(project_root, _instance_config_text("tracker-1"))
    _write_named_credentials(credentials_dir, "tracker-1", "http://youtrack.example.invalid")
    monkeypatch.setenv("CCPR_TEST_YT_TOKEN", "super-secret-token-value")

    results = self_test(project_root, ccpr_root)

    token_result = _result(results, "workitems-youtrack-token")
    assert token_result.status == "fail"
    assert "plain http" in token_result.message
    assert _result(results, "workitems-youtrack-reachable") is None


def test_missing_hook_registry_is_a_fail(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    (ccpr_root / "hooks" / "registry.yml").unlink()

    results = self_test(project_root, ccpr_root)

    registry_fails = [r for r in _fails(results) if r.id == "hooks-registry"]
    assert len(registry_fails) == 1
    assert REGISTRY_MISSING_REASON in registry_fails[0].message


@pytest.mark.parametrize(
    "drop",
    [None, "team-guard", "subagent-start"],
    ids=["empty-registry", "without-team-guard", "without-context-hook"],
)
def test_a_registry_without_a_mandatory_hook_is_a_fail_naming_it(ccpr_root, tmp_path, drop):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    registry = ccpr_root / "hooks" / "registry.yml"
    loaded = yaml.safe_load(registry.read_text(encoding="utf-8"))
    loaded["hooks"] = [h for h in loaded["hooks"] if drop is not None and h["name"] != drop]
    registry.write_text(yaml.safe_dump(loaded), encoding="utf-8")
    missing = drop or "team-guard"

    results = self_test(project_root, ccpr_root)

    registry_fails = [r for r in _fails(results) if r.id == "hooks-registry"]
    assert len(registry_fails) == 1
    assert f"mandatory hook '{missing}' is missing" in registry_fails[0].message


def test_a_registry_hook_name_that_is_not_a_ccpr_hook_subcommand_is_a_fail_found_without_running_anything(
    ccpr_root, tmp_path, monkeypatch
):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    registry = ccpr_root / "hooks" / "registry.yml"
    registry.write_text(registry.read_text().replace("name: prompt-status", "name: no-such-hook"), encoding="utf-8")

    def _no_process(*args, **kwargs):
        raise AssertionError("the self-test must look the name up, not run it")

    monkeypatch.setattr(subprocess, "run", _no_process)
    monkeypatch.setattr(subprocess, "Popen", _no_process)

    results = self_test(project_root, ccpr_root)

    registry_fails = [r for r in _fails(results) if r.id == "hooks-registry"]
    assert len(registry_fails) == 1
    assert "no-such-hook" in registry_fails[0].message
    assert "not a hook ccpr has" in registry_fails[0].message


def _healthy_project_with_linked(ccpr_root, tmp_path, linked):
    """A healthy project whose `.claude` (or `.claude/agents`) is moved outside and linked back."""
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    outside = tmp_path / "outside"
    if linked == ".claude":
        (project_root / ".claude").rename(outside)
        (project_root / ".claude").symlink_to(outside)
    else:
        outside.mkdir()
        (project_root / ".claude" / "agents").rename(outside / "agents")
        (project_root / ".claude" / "agents").symlink_to(outside / "agents")
    return project_root


@pytest.mark.parametrize("quick", [False, True])
def test_a_linked_claude_dir_is_a_fail_naming_the_path_for_copies_and_settings(ccpr_root, tmp_path, quick):
    project_root = _healthy_project_with_linked(ccpr_root, tmp_path, ".claude")

    results = self_test(project_root, ccpr_root, quick=quick)

    messages = {r.id: r.message for r in _fails(results)}
    assert f"{project_root / '.claude'}: refusing a symlinked path" in messages["settings-file"]
    assert f"{project_root / '.claude'}: refusing a symlinked path" in messages["agent-copies"]
    assert not any(r.id.startswith("agent-copy:") and r.status == "ok" for r in results)


def test_a_linked_claude_agents_dir_is_a_fail_naming_the_path_and_settings_stay_checked(ccpr_root, tmp_path):
    project_root = _healthy_project_with_linked(ccpr_root, tmp_path, ".claude/agents")

    results = self_test(project_root, ccpr_root, quick=True)

    messages = {r.id: r.message for r in _fails(results)}
    assert f"{project_root / '.claude' / 'agents'}: refusing a symlinked path" in messages["agent-copies"]
    assert "settings-file" not in messages
