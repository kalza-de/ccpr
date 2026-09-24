"""Tests for `ccpr.install.self_test` -- post-install verification."""

import json
import shutil
from pathlib import Path

import pytest

from ccpr.install.self_test import self_test
from ccpr.install.settings import DENIED_TOOL, hook_command

FIXTURE_CCPR_ROOT = Path(__file__).resolve().parent / "fixtures" / "ccpr_root"


@pytest.fixture
def ccpr_root(tmp_path):
    dest = tmp_path / "ccpr_root"
    shutil.copytree(FIXTURE_CCPR_ROOT, dest)
    return dest


def _healthy_settings():
    return {
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Bash",
                    "hooks": [
                        {"type": "command", "command": hook_command("fixture_guard.py"), "timeout": 15}
                    ],
                }
            ],
            "Stop": [
                {"hooks": [{"type": "command", "command": hook_command("fixture_stop_guard.py"), "timeout": 30}]}
            ],
        },
        "permissions": {"deny": [DENIED_TOOL]},
    }


def _write_healthy_project(ccpr_root, project_root):
    agents_dir = project_root / ".claude" / "agents"
    agents_dir.mkdir(parents=True)
    for src in (ccpr_root / "agents").glob("*.md"):
        (agents_dir / src.name).write_bytes(src.read_bytes())

    settings_path = project_root / ".claude" / "settings.json"
    settings_path.write_text(json.dumps(_healthy_settings(), indent=2) + "\n", encoding="utf-8")


def test_healthy_install_has_no_issues(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)

    issues = self_test(project_root, ccpr_root)

    assert issues == []


def test_missing_agent_copy_is_an_issue(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    (project_root / ".claude" / "agents" / "agent-one.md").unlink()

    issues = self_test(project_root, ccpr_root)

    assert any("agent-one.md" in issue for issue in issues)


def test_agent_copy_that_differs_from_source_is_an_issue(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    (project_root / ".claude" / "agents" / "agent-one.md").write_text("tampered\n")

    issues = self_test(project_root, ccpr_root)

    assert any("agent-one.md" in issue for issue in issues)


def test_missing_registry_hook_in_settings_is_an_issue(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    settings_path = project_root / ".claude" / "settings.json"
    data = json.loads(settings_path.read_text())
    del data["hooks"]["Stop"]
    settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    issues = self_test(project_root, ccpr_root)

    assert any("Stop" in issue and "fixture_stop_guard.py" in issue for issue in issues)


def test_missing_sendmessage_deny_is_an_issue(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    settings_path = project_root / ".claude" / "settings.json"
    data = json.loads(settings_path.read_text())
    data["permissions"]["deny"] = []
    settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    issues = self_test(project_root, ccpr_root)

    assert any("SendMessage" in issue for issue in issues)


def test_missing_settings_json_is_an_issue_not_a_crash(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    agents_dir = project_root / ".claude" / "agents"
    agents_dir.mkdir(parents=True)
    for src in (ccpr_root / "agents").glob("*.md"):
        (agents_dir / src.name).write_bytes(src.read_bytes())

    issues = self_test(project_root, ccpr_root)

    assert issues != []
