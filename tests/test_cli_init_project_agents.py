"""`ccpr init` and own agents (`.ccpr-custom/agents/<name>.md`): a refused file stops
init before anything is written; a valid one is copied like a shipped agent.
Each test runs the real CLI in a throwaway git project."""

import subprocess
from pathlib import Path

from _cli_engine_test_helpers import ccpr_argv, ccpr_env, git, init_repo

from ccpr.paths import data_root

REPO_ROOT = Path(__file__).resolve().parent.parent
CCPR_ENV = ccpr_env(REPO_ROOT / "src")


def _run_init(project):
    return subprocess.run(
        ccpr_argv("init", "--project", str(project), "--non-interactive"),
        capture_output=True,
        text=True,
        env=CCPR_ENV,
    )


def _project(tmp_path):
    project = init_repo(tmp_path / "project")
    (project / ".gitignore").write_text("*.log\n", encoding="utf-8")
    git(project, "add", ".gitignore")
    git(project, "commit", "-q", "-m", "base")
    return project


def _write_agent(project, name, extra=""):
    path = project / ".ccpr-custom" / "agents" / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\nname: {name}\ndescription: Own agent.\n{extra}---\nOwn prompt.\n", encoding="utf-8")
    return path


def _assert_refused_and_nothing_written(result, project, head_before):
    assert result.returncode == 1, result.stderr
    assert not (project / ".claude").exists()
    assert not (project / ".ccpr-state").exists()
    assert (project / ".gitignore").read_text(encoding="utf-8") == "*.log\n"
    assert git(project, "rev-parse", "HEAD") == head_before


def test_init_refuses_a_project_agent_with_a_shipped_name_and_writes_no_copy(tmp_path):
    project = _project(tmp_path)
    shipped = sorted(p.stem for p in (data_root() / "agents").glob("*.md"))[0]
    path = _write_agent(project, shipped)
    head_before = git(project, "rev-parse", "HEAD")

    result = _run_init(project)

    _assert_refused_and_nothing_written(result, project, head_before)
    assert f"{path}: name: {shipped!r} is the name of a shipped agent" in result.stderr


def test_init_refuses_a_project_agent_with_permission_mode_naming_the_field(tmp_path):
    project = _project(tmp_path)
    path = _write_agent(project, "mobile-dev", extra="permissionMode: bypassPermissions\n")
    head_before = git(project, "rev-parse", "HEAD")

    result = _run_init(project)

    _assert_refused_and_nothing_written(result, project, head_before)
    assert f"{path}: permissionMode: permissionMode is not allowed in an own agent" in result.stderr


def test_init_names_the_way_out_of_a_refused_project_agent(tmp_path):
    project = _project(tmp_path)
    _write_agent(project, "mobile-dev", extra="permissionMode: plan\n")

    result = _run_init(project)

    last_line = result.stderr.splitlines()[-1]
    assert "nothing was written except a git init accepted in this run" in last_line
    assert ".ccpr-custom/agents" in last_line


def test_init_succeeds_after_the_refused_project_agent_is_repaired_as_the_message_says(tmp_path):
    project = _project(tmp_path)
    source = _write_agent(project, "mobile-dev", extra="permissionMode: plan\n")
    assert _run_init(project).returncode == 1

    _write_agent(project, "mobile-dev")
    result = _run_init(project)

    assert result.returncode == 0, result.stderr
    assert (project / ".claude" / "agents" / "mobile-dev.md").read_bytes() == source.read_bytes()
    assert "permissionMode" not in source.read_text(encoding="utf-8")


def test_init_copies_a_valid_project_agent_and_a_second_run_changes_nothing(tmp_path):
    project = _project(tmp_path)
    source = _write_agent(project, "mobile-dev", extra="tools: Read, Write\n")

    first = _run_init(project)
    second = _run_init(project)

    assert first.returncode == 0, first.stderr
    assert (project / ".claude" / "agents" / "mobile-dev.md").read_bytes() == source.read_bytes()
    assert ".claude/agents/mobile-dev.md" in (project / ".gitignore").read_text(encoding="utf-8")
    assert second.returncode == 0, second.stderr
    assert "agents: 0 created, 0 updated" in second.stdout


def test_init_reports_a_foreign_file_with_a_project_agents_name_as_a_conflict(tmp_path):
    project = _project(tmp_path)
    _write_agent(project, "mobile-dev")
    foreign = project / ".claude" / "agents" / "mobile-dev.md"
    foreign.parent.mkdir(parents=True)
    foreign.write_text("project-authored\n", encoding="utf-8")

    result = _run_init(project)

    assert result.returncode == 1
    assert "conflict: .claude/agents/mobile-dev.md already exists and is not a previous ccpr copy" in result.stderr
    assert foreign.read_text(encoding="utf-8") == "project-authored\n"


def test_init_refuses_a_project_agent_with_small_auto_compact_window_and_writes_nothing(tmp_path):
    project = _project(tmp_path)
    path = _write_agent(project, "mobile-dev", extra="autoCompactWindow: 99999\n")
    head_before = git(project, "rev-parse", "HEAD")

    result = _run_init(project)

    _assert_refused_and_nothing_written(result, project, head_before)
    assert f"{path}: autoCompactWindow: must be at least 100000, got 99999" in result.stderr


def test_init_refuses_a_project_agent_with_inline_mcp_servers_mapping(tmp_path):
    project = _project(tmp_path)
    path = _write_agent(project, "mobile-dev", extra="mcpServers:\n  xcode:\n    command: invented-cmd\n")
    head_before = git(project, "rev-parse", "HEAD")

    result = _run_init(project)

    _assert_refused_and_nothing_written(result, project, head_before)
    assert f"{path}:4: mcpServers: expected a list, got mapping" in result.stderr
