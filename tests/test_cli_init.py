"""End-to-end tests for `ccpr init`, run via the real `python -m ccpr` entry
point as a subprocess -- exercising the actual CLI wiring (argument
parsing, exit codes, --json output), not just `ccpr.install.run`
directly (see test_install_run.py for the deeper orchestration cases).

Most tests here run against this repo's own real content (15 shipped
agents, the shipped src/ccpr/data/hooks/registry.yml -- one production guard,
team-guard) via `--project <tmp>`. The auto-detection
tests use a standalone fixture ccpr root laid out as a real `.ccpr/`
submodule would be, so no-project-root and git-submodule-adoption
behaviour can be exercised without touching this repo's own git
history.
"""

from ccpr.paths import data_root
import json
import subprocess
from pathlib import Path

import pytest

from ccpr.install.self_test import REGISTRY_MISSING_REASON
from ccpr.install.settings import hook_command
from _cli_engine_test_helpers import (
    ccpr_argv,
    ccpr_data_dir,
    ccpr_env,
    git,
    make_project,
    run_ccpr as run_ccpr_in_project,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
CCPR_ENV = ccpr_env(REPO_ROOT / "src")


def run_ccpr(*args, cwd=None):
    return subprocess.run(
        ccpr_argv(*args),
        capture_output=True,
        text=True,
        cwd=cwd,
        env=CCPR_ENV,
    )


def _init_git_repo(path):
    subprocess.run(["git", "init"], cwd=path, check=True, capture_output=True, text=True)


def test_fresh_project_init_succeeds_with_real_shipped_content(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 0, result.stderr
    agents_dir = project / ".claude" / "agents"
    shipped_agents = sorted(p.name for p in (data_root() / "agents").glob("*.md"))
    copied_agents = sorted(p.name for p in agents_dir.glob("*.md"))
    assert copied_agents == shipped_agents

    settings = json.loads((project / ".claude" / "settings.json").read_text())
    assert settings["permissions"]["deny"][0] == "SendMessage"
    assert "Edit(.ccpr-state/runs/**)" in settings["permissions"]["deny"]
    assert settings["permissions"]["allow"] == ["Bash(ccpr:*)"]
    assert "defaultMode" not in settings["permissions"]
    # src/ccpr/data/hooks/registry.yml registers team-guard for PreToolUse.
    pretooluse_groups = settings["hooks"]["PreToolUse"]
    assert any(
        group.get("matcher") == "Agent|Task"
        and any(h["command"] == hook_command("team-guard") for h in group["hooks"])
        for group in pretooluse_groups
    )

    for rel in (
        ".ccpr-local/recipes/.gitkeep",
        ".ccpr-state/runs/.gitkeep",
        ".ccpr-state/inbox/incoming/.gitignore",
        ".ccpr-state/inbox/incoming/.gitkeep",
    ):
        assert (project / rel).is_file()


def test_team_guard_hook_registration_passes_the_init_self_test(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)

    result = run_ccpr("init", "--project", str(project), "--non-interactive", "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    hook_check = next(r for r in payload["self_test"] if r["id"] == "hook:PreToolUse/team-guard")
    assert hook_check["status"] == "ok"


@pytest.mark.xfail(
    strict=True,
    reason="IC-193: init does not yet replace hook entries of the old python3 script format, so they stay next to the new ones",
)
def test_init_on_a_project_with_old_format_hook_entries_creates_no_duplicates(tmp_path):
    project = tmp_path / "project"
    (project / ".claude").mkdir(parents=True)
    _init_git_repo(project)
    old_entries = [
        {
            "matcher": "Agent|Task",
            "hooks": [{"type": "command", "command": 'python3 "$CLAUDE_PROJECT_DIR/.ccpr/hooks/team_guard.py"', "timeout": 30}],
        }
    ]
    (project / ".claude" / "settings.json").write_text(
        json.dumps({"hooks": {"PreToolUse": old_entries}}), encoding="utf-8"
    )

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 0, result.stderr
    settings = json.loads((project / ".claude" / "settings.json").read_text(encoding="utf-8"))
    commands = [h["command"] for group in settings["hooks"]["PreToolUse"] for h in group["hooks"]]
    assert commands == [hook_command("team-guard")]


def test_subagent_start_hook_is_registered_without_a_matcher_and_passes_the_self_test(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)

    result = run_ccpr("init", "--project", str(project), "--non-interactive", "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    hook_check = next(r for r in payload["self_test"] if r["id"] == "hook:SubagentStart/subagent-start")
    assert hook_check["status"] == "ok"
    settings = json.loads((project / ".claude" / "settings.json").read_text(encoding="utf-8"))
    (group,) = settings["hooks"]["SubagentStart"]
    assert "matcher" not in group


def test_second_run_is_byte_identical(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    run_ccpr("init", "--project", str(project), "--non-interactive")

    def snapshot():
        return {
            str(p.relative_to(project)): p.read_bytes()
            for p in sorted(project.rglob("*"))
            if p.is_file() and ".git" not in p.parts
        }

    before = snapshot()
    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 0, result.stderr
    assert snapshot() == before


def test_second_run_touches_no_file(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    run_ccpr("init", "--project", str(project), "--non-interactive")

    def mtimes():
        return {
            str(p.relative_to(project)): p.lstat().st_mtime_ns
            for p in sorted(project.rglob("*"))
            if p.is_file() and ".git" not in p.relative_to(project).parts
        }

    before = mtimes()
    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 0, result.stderr
    assert mtimes() == before


def test_non_git_project_non_interactive_exits_nonzero(tmp_path):
    project = tmp_path / "not-a-repo"
    project.mkdir()

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode != 0
    assert "git" in result.stderr.lower()


def test_json_flag_prints_a_valid_json_summary(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)

    result = run_ccpr("init", "--project", str(project), "--non-interactive", "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["exit_code"] == 0
    assert payload["project_root"] == str(project)


def test_invalid_config_fails_the_self_test_and_json_reports_it(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: youtrack\ncompanion_level: phase\n",
        encoding="utf-8",
    )

    result = run_ccpr("init", "--project", str(project), "--non-interactive", "--json")

    assert result.returncode != 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert any(r["id"] == "config-invalid:work_items" and r["status"] == "fail" for r in payload["self_test"])


def test_project_owned_agent_conflict_exits_nonzero_and_is_not_overwritten(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    dest_dir = project / ".claude" / "agents"
    dest_dir.mkdir(parents=True)
    conflicting_name = sorted(p.name for p in (data_root() / "agents").glob("*.md"))[0]
    (dest_dir / conflicting_name).write_text("project-authored content, not a ccpr copy\n")

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode != 0
    assert (dest_dir / conflicting_name).read_text() == "project-authored content, not a ccpr copy\n"


def test_help_mentions_init(tmp_path):
    result = run_ccpr("--help")

    assert result.returncode == 0
    assert "init" in result.stdout.lower()


def test_init_without_project_outside_a_git_repository_names_the_working_directory_and_hints_nothing(tmp_path):
    # No --project, no CLAUDE_PROJECT_DIR: the working directory is the start
    # directory, and with no git repository around it init must fail loudly,
    # not guess a project.
    result = run_ccpr("init", "--non-interactive", cwd=tmp_path)

    assert result.returncode == 2
    assert str(tmp_path) in result.stderr
    assert "not inside a git repository" in result.stderr
    assert "git init" not in result.stderr
    assert not (tmp_path / ".git").exists()


def test_init_commits_the_state_placeholders_and_the_ignore_for_transient_files_and_nothing_else(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    for key, value in (("user.email", "t@example.com"), ("user.name", "T")):
        subprocess.run(["git", "config", key, value], cwd=project, check=True)

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 0, result.stderr
    shown = subprocess.run(
        ["git", "show", "--name-only", "--format=%s", "HEAD"], cwd=project, capture_output=True, text=True, check=True
    ).stdout.split("\n")
    assert shown[0] == "chore(ccpr): init state directories"
    assert sorted(p for p in shown[1:] if p) == [
        ".ccpr-state/.gitignore",
        ".ccpr-state/inbox/incoming/.gitignore",
        ".ccpr-state/inbox/incoming/.gitkeep",
        ".ccpr-state/runs/.gitkeep",
    ]
    status = subprocess.run(
        ["git", "status", "--porcelain", "--", ".ccpr-state"], cwd=project, capture_output=True, text=True, check=True
    ).stdout
    assert status == ""


def _project_with_settings(tmp_path, registry_text=None):
    """A `make_project()` project whose `.ccpr/` data root has no hook
    registry (or `registry_text` as its content) and which already has a
    `.claude/settings.json` holding a ccpr-generated hook.
    """
    project = make_project(tmp_path)
    if registry_text is not None:
        hooks_dir = ccpr_data_dir(project) / "hooks"
        hooks_dir.mkdir(parents=True)
        (hooks_dir / "registry.yml").write_text(registry_text, encoding="utf-8")
    settings_path = project / ".claude" / "settings.json"
    settings_path.parent.mkdir(parents=True)
    settings = {"hooks": {"PreToolUse": [{"matcher": "Agent|Task", "hooks": [{"type": "command", "command": hook_command("team-guard")}]}]}}
    settings_path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    return project, settings_path


def _assert_init_failed_without_writing(project, settings_path, settings_before, head_before):
    assert settings_path.read_bytes() == settings_before
    assert git(project, "rev-parse", "HEAD").strip() == head_before
    assert not (project / ".claude" / "agents").exists()
    assert not (project / ".ccpr-state").exists()


def test_init_without_hook_registry_fails_and_writes_nothing(tmp_path):
    project, settings_path = _project_with_settings(tmp_path)
    settings_before = settings_path.read_bytes()
    head_before = git(project, "rev-parse", "HEAD").strip()

    result = run_ccpr_in_project(project, "init", "--non-interactive")

    assert result.returncode == 1, result.stdout + result.stderr
    registry_path = ccpr_data_dir(project) / "hooks" / "registry.yml"
    assert (
        f"{registry_path}: {REGISTRY_MISSING_REASON}"
        in result.stderr
    )
    _assert_init_failed_without_writing(project, settings_path, settings_before, head_before)


@pytest.mark.parametrize("registry_text", ["", "hooks: [unclosed\n"], ids=["empty-file", "invalid-yaml"])
def test_init_with_unusable_hook_registry_fails_and_leaves_settings_unchanged(tmp_path, registry_text):
    project, settings_path = _project_with_settings(tmp_path, registry_text)
    settings_before = settings_path.read_bytes()

    result = run_ccpr_in_project(project, "init", "--non-interactive")

    assert result.returncode == 1, result.stdout + result.stderr
    assert settings_path.read_bytes() == settings_before
