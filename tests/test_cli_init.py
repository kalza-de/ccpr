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
import os
import subprocess
from pathlib import Path

import pytest
import yaml

from ccpr.install.projectfiles import replace_blanket_claude_ignore
from ccpr.install.self_test import REGISTRY_MISSING_REASON
from ccpr.install.settings import hook_command
from _cli_engine_test_helpers import (
    ccpr_argv,
    ccpr_data_dir,
    ccpr_env,
    git,
    make_project,
    run_ccpr as run_ccpr_in_project,
    SHIPPED_DATA_ROOT,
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
        group.get("matcher") == "Agent|Task" and any(h["command"] == hook_command("team-guard") for h in group["hooks"])
        for group in pretooluse_groups
    )

    for rel in (
        ".ccpr-custom/recipes/.gitkeep",
        ".ccpr-state/runs/.gitkeep",
        ".ccpr-state/inbox/incoming/.gitignore",
        ".ccpr-state/inbox/incoming/.gitkeep",
    ):
        assert (project / rel).is_file()


def test_init_writes_the_ask_rule_for_config_permission_mode(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 0, result.stderr
    settings = json.loads((project / ".claude" / "settings.json").read_text())
    assert "Bash(ccpr config permission-mode:*)" in settings["permissions"]["ask"]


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


OLD_HOOK_COMMAND = 'python3 "$CLAUDE_PROJECT_DIR/.ccpr/hooks/team_guard.py"'
OLD_ASK_RULE = "Bash(.ccpr/bin/ccpr decide:*)"
OLD_ALLOW_RULE = "Bash(.ccpr/bin/ccpr:*)"


def _write_settings(project, data):
    (project / ".claude").mkdir(parents=True, exist_ok=True)
    (project / ".claude" / "settings.json").write_text(json.dumps(data), encoding="utf-8")


def _legacy_hook_project(project):
    _write_settings(
        project,
        {
            "hooks": {
                "PreToolUse": [{"matcher": "Agent|Task", "hooks": [{"type": "command", "command": OLD_HOOK_COMMAND}]}]
            }
        },
    )
    return ".claude/settings.json", OLD_HOOK_COMMAND


def _legacy_ask_rule_project(project):
    _write_settings(project, {"permissions": {"ask": [OLD_ASK_RULE]}})
    return ".claude/settings.json", OLD_ASK_RULE


def _legacy_allow_rule_project(project):
    _write_settings(project, {"permissions": {"allow": [OLD_ALLOW_RULE]}})
    return ".claude/settings.json", OLD_ALLOW_RULE


def _legacy_submodule_project(project):
    (project / ".gitmodules").write_text(
        '[submodule ".ccpr"]\n\tpath = .ccpr\n\turl = https://example.invalid/ccpr.git\n'
    )
    return ".gitmodules", ".ccpr"


def _tree_snapshot(project):
    return {
        str(p.relative_to(project)): (p.read_bytes() if p.is_file() else None)
        for p in sorted(project.rglob("*"))
        if ".git" not in p.relative_to(project).parts
    }


@pytest.mark.parametrize(
    "make_legacy",
    [_legacy_hook_project, _legacy_ask_rule_project, _legacy_allow_rule_project, _legacy_submodule_project],
)
def test_init_on_a_project_with_a_legacy_entry_aborts_naming_it_and_writes_nothing(tmp_path, make_legacy):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    file_name, entry = make_legacy(project)
    tree_before = _tree_snapshot(project)
    status_before = git(project, "status", "--porcelain")

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 1, result.stderr
    findings = [line for line in result.stderr.splitlines() if file_name in line and entry in line]
    assert len(findings) == 1, result.stderr
    procedure = [
        line
        for line in result.stderr.splitlines()
        if "settings.json" in line and "submodule" in line and "init" in line
    ]
    assert len(procedure) == 1, result.stderr
    for shell_word in ("git ", "rm ", "sed ", "`"):
        assert shell_word not in procedure[0]
    assert _tree_snapshot(project) == tree_before
    assert git(project, "status", "--porcelain") == status_before


def test_init_on_a_project_without_legacy_entries_is_unaffected_by_the_detection(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    _write_settings(
        project,
        {
            "hooks": {"PreToolUse": [{"hooks": [{"type": "command", "command": "python3 scripts/lint.py"}]}]},
            "permissions": {"ask": ["Bash(ccpr decide:*)"]},
        },
    )
    (project / ".gitmodules").write_text(
        '[submodule "vendor"]\n\tpath = vendor\n\turl = https://example.invalid/v.git\n'
    )

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 0, result.stderr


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


def test_init_overwrites_a_modified_agent_copy_and_names_it_in_one_line(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    run_ccpr("init", "--project", str(project), "--non-interactive")
    agents_dir = project / ".claude" / "agents"
    shipped = sorted(p.name for p in (data_root() / "agents").glob("*.md"))
    edited, untouched = shipped[0], shipped[1]
    (agents_dir / edited).write_text("adapted for this project\n", encoding="utf-8")

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 0, result.stderr
    assert (agents_dir / edited).read_bytes() == (data_root() / "agents" / edited).read_bytes()
    lines = [line for line in result.stdout.splitlines() if f"agents/{edited}" in line]
    assert len(lines) == 1, result.stdout
    assert "overwritten" in lines[0]
    assert f"agents/{untouched}" not in result.stdout


def test_init_does_not_overwrite_a_same_name_file_outside_the_managed_block(tmp_path):
    project = tmp_path / "project"
    (project / ".claude" / "agents").mkdir(parents=True)
    _init_git_repo(project)
    shipped = sorted(p.name for p in (data_root() / "agents").glob("*.md"))[0]
    own = project / ".claude" / "agents" / shipped
    own.write_text("the project's own agent\n", encoding="utf-8")

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 1
    assert f"conflict: .claude/agents/{shipped} already exists" in result.stderr
    assert own.read_text(encoding="utf-8") == "the project's own agent\n"


BLANKET_CLAUDE_IGNORES = [
    ".claude",
    ".claude/",
    "/.claude",
    "/.claude/",
    ".claude/*",
    ".claude/**",
    "/.claude/*",
    "/.claude/**",
]
UNION_MERGE_LINE = ".claude/agent-memory/**/MEMORY.md merge=union"


def _is_ignored(project, rel):
    result = subprocess.run(["git", "-C", str(project), "check-ignore", "-q", rel], capture_output=True, text=True)
    return result.returncode == 0


@pytest.mark.parametrize("blanket", BLANKET_CLAUDE_IGNORES)
def test_init_replaces_a_blanket_claude_ignore_by_targeted_ignores_and_reports_it(tmp_path, blanket):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    (project / ".gitignore").write_text(f"node_modules/\n{blanket}  \nbuild/\n", encoding="utf-8")

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 0, result.stderr
    lines = (project / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert lines[:3] == ["node_modules/", ".claude/settings.local.json", "build/"]
    assert blanket not in [line.strip() for line in lines]
    report = [line for line in result.stdout.splitlines() if "gitignore" in line and blanket in line]
    assert len(report) == 1, result.stdout
    assert not _is_ignored(project, ".claude/agent-memory/senior-developer/MEMORY.md")
    assert not _is_ignored(project, ".claude/rules/rule.md")
    assert not _is_ignored(project, ".claude/settings.json")
    assert _is_ignored(project, ".claude/settings.local.json")
    assert _is_ignored(project, ".claude/agents/senior-developer.md")


def test_init_keeps_crlf_line_endings_when_replacing_a_blanket_claude_ignore(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    (project / ".gitignore").write_bytes(b"node_modules\r\n.claude/\r\nbuild\r\n")

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 0, result.stderr
    content = (project / ".gitignore").read_bytes()
    assert content.startswith(b"node_modules\r\n.claude/settings.local.json\r\nbuild\r\n")
    assert b".claude/\r\n" not in content


def test_second_init_leaves_a_crlf_gitignore_byte_identical(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    (project / ".gitignore").write_bytes(b"node_modules\r\n.claude/\r\nbuild\r\n")
    assert run_ccpr("init", "--project", str(project), "--non-interactive").returncode == 0
    after_first = (project / ".gitignore").read_bytes()

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 0, result.stderr
    assert (project / ".gitignore").read_bytes() == after_first
    assert after_first.count(b"\r\n") >= 3


def test_init_appends_the_union_merge_to_a_crlf_gitattributes_with_crlf_and_second_init_changes_nothing(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    (project / ".gitattributes").write_bytes(b"* text=auto\r\n*.png binary\r\n")

    first = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert first.returncode == 0, first.stderr
    after_first = (project / ".gitattributes").read_bytes()
    assert after_first == b"* text=auto\r\n*.png binary\r\n.claude/agent-memory/**/MEMORY.md merge=union\r\n"
    second = run_ccpr("init", "--project", str(project), "--non-interactive")
    assert second.returncode == 0, second.stderr
    assert (project / ".gitattributes").read_bytes() == after_first


@pytest.mark.parametrize("line", [b" .claude/", b"\t.claude/", b".claude/\t", b".claude/\\ "])
def test_init_leaves_a_line_alone_that_git_does_not_read_as_a_blanket_claude_ignore(tmp_path, line):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    original = b"node_modules\n" + line + b"\nbuild\n"
    (project / ".gitignore").write_bytes(original)
    assert not _is_ignored(project, ".claude/rules/rule.md")

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 0, result.stderr
    assert (project / ".gitignore").read_bytes().startswith(original)
    assert "gitignore: replaced" not in result.stdout


def test_replacing_a_blanket_claude_ignore_keeps_a_missing_final_newline_missing(tmp_path):
    (tmp_path / ".gitignore").write_bytes(b"build\r\n.claude/")

    replace_blanket_claude_ignore(tmp_path)

    assert (tmp_path / ".gitignore").read_bytes() == b"build\r\n.claude/settings.local.json"


def _init_with_settings(tmp_path, mode=None):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    settings = project / ".claude" / "settings.json"
    settings.parent.mkdir()
    settings.write_bytes(b"\xff\xfe{")
    if mode is not None:
        settings.chmod(mode)
    return project, settings


def _assert_init_names_the_unreadable_settings_file(result, settings):
    assert result.returncode == 1, result.stdout
    lines = result.stderr.splitlines()
    assert len(lines) == 1, result.stderr
    assert lines[0].startswith(f"ccpr init: error: {settings}: cannot read file: ")
    assert "unexpected" not in result.stderr


def test_init_names_a_settings_file_that_is_not_utf8_and_leaves_it_alone(tmp_path):
    project, settings = _init_with_settings(tmp_path)

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    _assert_init_names_the_unreadable_settings_file(result, settings)
    assert settings.read_bytes() == b"\xff\xfe{"


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root reads files regardless of mode")
def test_init_names_a_settings_file_it_cannot_read_and_leaves_it_alone(tmp_path):
    project, settings = _init_with_settings(tmp_path, mode=0)

    try:
        result = run_ccpr("init", "--project", str(project), "--non-interactive")
    finally:
        settings.chmod(0o644)

    _assert_init_names_the_unreadable_settings_file(result, settings)
    assert settings.read_bytes() == b"\xff\xfe{"


def test_init_leaves_comments_negations_and_narrower_claude_ignores_alone(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    original = "# .claude/\n!.claude/rules/\n.claude/cache/\n.claude/settings.local.json\n"
    (project / ".gitignore").write_text(original, encoding="utf-8")

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 0, result.stderr
    assert (project / ".gitignore").read_text(encoding="utf-8").startswith(original)
    assert "blanket" not in result.stdout


def test_init_does_not_duplicate_settings_local_json_when_replacing_a_blanket_ignore(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    (project / ".gitignore").write_text(".claude/\n.claude/settings.local.json\n", encoding="utf-8")

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 0, result.stderr
    lines = (project / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert lines.count(".claude/settings.local.json") == 1
    assert ".claude/" not in lines


def test_init_writes_the_union_merge_for_agent_memory_once(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    (project / ".gitattributes").write_text("* text=auto eol=lf", encoding="utf-8")

    first = run_ccpr("init", "--project", str(project), "--non-interactive")
    after_first = (project / ".gitattributes").read_text(encoding="utf-8")
    second = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert first.returncode == 0 and second.returncode == 0, first.stderr + second.stderr
    assert after_first == f"* text=auto eol=lf\n{UNION_MERGE_LINE}\n"
    assert (project / ".gitattributes").read_text(encoding="utf-8") == after_first


def test_init_creates_gitattributes_with_the_union_merge_when_there_is_none(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 0, result.stderr
    assert (project / ".gitattributes").read_text(encoding="utf-8") == f"{UNION_MERGE_LINE}\n"


def test_init_refuses_a_symlinked_gitattributes_and_leaves_its_target_alone(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    target = tmp_path / "elsewhere"
    target.write_text("# not ours\n", encoding="utf-8")
    (project / ".gitattributes").symlink_to(target)

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 1
    assert ".gitattributes" in result.stderr
    assert target.read_text(encoding="utf-8") == "# not ours\n"


def test_second_init_changes_nothing_in_a_project_that_started_with_a_blanket_ignore(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    (project / ".gitignore").write_text(".claude/\n", encoding="utf-8")
    (project / ".gitattributes").write_text("* text=auto eol=lf\n", encoding="utf-8")
    run_ccpr("init", "--project", str(project), "--non-interactive")
    before = _tree_snapshot(project)
    status_before = git(project, "status", "--porcelain")

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 0, result.stderr
    assert _tree_snapshot(project) == before
    assert git(project, "status", "--porcelain") == status_before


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


def test_failing_self_test_check_makes_init_fail_and_json_reports_it(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n",
        encoding="utf-8",
    )
    (project / ".ccpr-state").mkdir()
    (project / ".ccpr-state" / "workitems").symlink_to(tmp_path)

    result = run_ccpr("init", "--project", str(project), "--non-interactive", "--json")

    assert result.returncode != 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert any(r["id"] == "workitems-files" and r["status"] == "fail" for r in payload["self_test"])


def test_invalid_config_makes_init_fail_before_the_self_test_and_json_reports_it(tmp_path):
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
    assert any(e.startswith("invalid ccpr.config.yml: ") and "work_items" in e for e in payload["errors"])
    assert payload["self_test"] == []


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
    settings = {
        "hooks": {
            "PreToolUse": [
                {"matcher": "Agent|Task", "hooks": [{"type": "command", "command": hook_command("team-guard")}]}
            ]
        }
    }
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
    assert f"{registry_path}: {REGISTRY_MISSING_REASON}" in result.stderr
    _assert_init_failed_without_writing(project, settings_path, settings_before, head_before)


def _shipped_registry_text_without(hook_name):
    registry = yaml.safe_load((SHIPPED_DATA_ROOT / "hooks" / "registry.yml").read_text(encoding="utf-8"))
    registry["hooks"] = [h for h in registry["hooks"] if h["name"] != hook_name]
    return yaml.safe_dump(registry)


@pytest.mark.parametrize(
    ("registry_text", "missing_hook"),
    [
        ("hooks: []\n", "team-guard"),
        (_shipped_registry_text_without("team-guard"), "team-guard"),
        (_shipped_registry_text_without("subagent-start"), "subagent-start"),
    ],
    ids=["empty-registry", "without-team-guard", "without-context-hook"],
)
def test_init_with_an_incomplete_hook_registry_fails_naming_the_hook_and_leaves_settings_unchanged(
    tmp_path, registry_text, missing_hook
):
    project, settings_path = _project_with_settings(tmp_path, registry_text)
    settings_before = settings_path.read_bytes()
    head_before = git(project, "rev-parse", "HEAD").strip()

    result = run_ccpr_in_project(project, "init", "--non-interactive")

    assert result.returncode == 1, result.stdout + result.stderr
    assert f"mandatory hook '{missing_hook}' is missing" in result.stderr
    _assert_init_failed_without_writing(project, settings_path, settings_before, head_before)


@pytest.mark.parametrize("registry_text", ["", "hooks: [unclosed\n"], ids=["empty-file", "invalid-yaml"])
def test_init_with_unusable_hook_registry_fails_and_leaves_settings_unchanged(tmp_path, registry_text):
    project, settings_path = _project_with_settings(tmp_path, registry_text)
    settings_before = settings_path.read_bytes()

    result = run_ccpr_in_project(project, "init", "--non-interactive")

    assert result.returncode == 1, result.stdout + result.stderr
    assert settings_path.read_bytes() == settings_before


# ------------------------------------------- a linked .claude or .claude/agents


def _outside_dir(tmp_path):
    outside = tmp_path / "outside"
    (outside / "agents").mkdir(parents=True)
    (outside / "settings.json").write_text("not ccpr's\n", encoding="utf-8")
    (outside / "agents" / "old-agent.md").write_text("stale copy\n", encoding="utf-8")
    return outside


def _listing(directory):
    return {
        str(p.relative_to(directory)): (p.read_bytes() if p.is_file() else None) for p in sorted(directory.rglob("*"))
    }


def _commit_count(project):
    return int(git(project, "rev-list", "--count", "HEAD").strip())


def _project_with_linked(tmp_path, which, outside):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    git(project, "config", "user.email", "test@example.com")
    git(project, "config", "user.name", "Test")
    git(project, "commit", "-q", "-m", "initial", "--allow-empty")
    if which == ".claude":
        (project / ".claude").symlink_to(outside)
    else:
        (project / ".claude").mkdir()
        (project / ".claude" / "agents").symlink_to(outside / "agents")
    return project


def _project_state(project):
    return git(project, "status", "--porcelain", "--ignored"), _commit_count(project)


@pytest.mark.parametrize("which", [".claude", ".claude/agents"])
def test_init_refuses_a_linked_claude_dir_and_writes_nothing_anywhere(tmp_path, which):
    outside = _outside_dir(tmp_path)
    project = _project_with_linked(tmp_path, which, outside)
    git(project, "add", "-A")
    before_outside = _listing(outside)
    before_project = _project_state(project)
    before_tree = _tree_snapshot(project)

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 1
    assert "unexpected error" not in result.stderr
    assert f"{which}: refusing a symlinked path" in result.stderr
    assert "replace" in result.stderr
    assert _listing(outside) == before_outside
    assert _project_state(project) == before_project
    assert _tree_snapshot(project) == before_tree


@pytest.mark.parametrize("which", [".claude", ".claude/agents"])
def test_init_leaves_a_stale_agent_copy_behind_the_link_in_place(tmp_path, which):
    outside = _outside_dir(tmp_path)
    project = _project_with_linked(tmp_path, which, outside)
    (project / ".gitignore").write_text(
        "# >>> ccpr managed >>>\n.claude/agents/old-agent.md\n# <<< ccpr managed <<<\n", encoding="utf-8"
    )

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 1
    assert (outside / "agents" / "old-agent.md").read_text(encoding="utf-8") == "stale copy\n"


def _link_claude_inside(project):
    (project / "real-claude").mkdir()
    (project / ".claude").symlink_to(project / "real-claude")


def _link_claude_dangling(project):
    (project / ".claude").symlink_to(project / "missing-dir")


def _claude_is_a_plain_file(project):
    (project / ".claude").write_text("not a directory\n", encoding="utf-8")


def _link_agents_inside(project):
    (project / ".claude").mkdir()
    (project / "real-agents").mkdir()
    (project / ".claude" / "agents").symlink_to(project / "real-agents")


def _link_agents_dangling(project):
    (project / ".claude").mkdir()
    (project / ".claude" / "agents").symlink_to(project / "missing-dir")


def _agents_is_a_plain_file(project):
    (project / ".claude").mkdir()
    (project / ".claude" / "agents").write_text("not a directory\n", encoding="utf-8")


@pytest.mark.parametrize(
    ("make_variant", "named"),
    [
        (_link_claude_inside, ".claude: refusing a symlinked path"),
        (_link_claude_dangling, ".claude: refusing a symlinked path"),
        (_claude_is_a_plain_file, ".claude: expected a directory"),
        (_link_agents_inside, ".claude/agents: refusing a symlinked path"),
        (_link_agents_dangling, ".claude/agents: refusing a symlinked path"),
        (_agents_is_a_plain_file, ".claude/agents: expected a directory"),
    ],
)
def test_init_refuses_every_other_unsafe_claude_dir_before_writing_anything(tmp_path, make_variant, named):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    make_variant(project)
    before_tree = _tree_snapshot(project)

    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 1
    assert "unexpected error" not in result.stderr
    assert named in result.stderr
    assert _tree_snapshot(project) == before_tree
    assert not (project / ".gitignore").exists()
    assert not (project / ".ccpr-state").exists()


def test_init_works_again_once_the_linked_claude_dir_is_replaced_by_a_real_directory(tmp_path):
    outside = _outside_dir(tmp_path)
    project = _project_with_linked(tmp_path, ".claude", outside)
    assert run_ccpr("init", "--project", str(project), "--non-interactive").returncode == 1

    (project / ".claude").unlink()
    (project / ".claude").mkdir()
    result = run_ccpr("init", "--project", str(project), "--non-interactive")

    assert result.returncode == 0, result.stderr
    assert (project / ".claude" / "settings.json").is_file()


def test_init_and_permission_mode_work_in_a_project_reached_through_a_symlink(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _init_git_repo(project)
    reached = tmp_path / "reached"
    reached.symlink_to(project)

    init_result = run_ccpr("init", "--project", str(reached), "--non-interactive")
    mode_result = run_ccpr("config", "permission-mode", "auto", "--project", str(reached))

    assert init_result.returncode == 0, init_result.stderr
    assert mode_result.returncode == 0, mode_result.stderr
    assert (project / ".claude" / "settings.json").is_file()
    assert json.loads((project / ".claude" / "settings.local.json").read_text())["permissions"]["defaultMode"] == "auto"


def test_permission_mode_through_the_cli_refuses_a_linked_claude_dir_and_writes_nothing(tmp_path):
    outside = _outside_dir(tmp_path)
    project = _project_with_linked(tmp_path, ".claude", outside)
    before_outside = _listing(outside)

    result = run_ccpr("config", "permission-mode", "auto", "--project", str(project))

    assert result.returncode == 1
    assert ".claude: refusing a symlinked path" in result.stderr
    assert _listing(outside) == before_outside
