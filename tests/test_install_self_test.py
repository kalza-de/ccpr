"""Tests for `ccpr.install.self_test` -- post-install/session-start verification."""

import json
import shutil
from pathlib import Path

import pytest

from ccpr.install.self_test import CheckResult, self_test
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


def _fails(results):
    return [r for r in results if r.status == "fail"]


def test_result_is_a_structured_check_result():
    result = CheckResult(id="x", status="ok", message="fine")

    assert result.id == "x"
    assert result.status == "ok"
    assert result.message == "fine"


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


def test_missing_registry_hook_in_settings_is_a_fail(ccpr_root, tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    _write_healthy_project(ccpr_root, project_root)
    settings_path = project_root / ".claude" / "settings.json"
    data = json.loads(settings_path.read_text())
    del data["hooks"]["Stop"]
    settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    results = self_test(project_root, ccpr_root)

    assert any("Stop" in r.message and "fixture_stop_guard.py" in r.message for r in _fails(results))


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
