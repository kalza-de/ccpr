"""A project that still has the old `.ccpr-local/` directory is refused loudly by every
engine command, by `check` and `init` and by the team guard hook, with the `git mv` that fixes it.
"""

import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "hooks"))

from _cli_engine_test_helpers import commit_all, git, make_project, run_ccpr  # noqa: E402
from helpers import new_project, run_guard_case, start_run  # noqa: E402

from ccpr.engine import session  # noqa: E402
from ccpr.paths import data_root  # noqa: E402
from ccpr.resolver import resolve  # noqa: E402

GIT_MV = "git mv .ccpr-local .ccpr-custom"
MV = "mv .ccpr-local .ccpr-custom"


def _legacy_project(tmp_path):
    project_root = make_project(tmp_path)
    (project_root / ".ccpr-local" / "recipes").mkdir(parents=True)
    (project_root / ".ccpr-local" / "recipes" / ".gitkeep").write_text("", encoding="utf-8")
    commit_all(project_root, "old layout")
    return project_root


def _the_way_out(stderr):
    """The command the message puts in backticks."""
    found = re.findall(r"`(git mv [^`]+)`", stderr)
    assert len(found) == 1, stderr
    return shlex.split(found[0])


def test_runs_start_refuses_a_legacy_local_dir_naming_the_git_mv(tmp_path):
    project_root = _legacy_project(tmp_path)

    result = run_ccpr(project_root, "runs", "start", "bugfix")

    assert result.returncode == 1
    assert f"`{GIT_MV}`" in result.stderr
    assert "Traceback" not in result.stderr
    assert list((project_root / ".ccpr-state").glob("runs/*.md")) == []


def test_step_done_and_gate_refuse_a_legacy_local_dir_of_a_started_run(tmp_path):
    project_root = make_project(tmp_path)
    assert run_ccpr(project_root, "runs", "start", "bugfix").returncode == 0
    (project_root / ".ccpr-local").mkdir()

    for command in (("step", "done", "investigate"), ("gate",)):
        result = run_ccpr(project_root, *command)

        assert result.returncode == 1, (command, result.stdout)
        assert f"`{GIT_MV}`" in result.stderr, command


def test_the_git_mv_of_the_message_makes_the_commands_work_again(tmp_path):
    project_root = _legacy_project(tmp_path)
    refused = run_ccpr(project_root, "runs", "start", "bugfix")

    moved = subprocess.run(_the_way_out(refused.stderr), cwd=project_root, capture_output=True, text=True)

    assert moved.returncode == 0, moved.stderr
    assert (project_root / ".ccpr-custom" / "recipes" / ".gitkeep").is_file()
    assert not (project_root / ".ccpr-local").exists()
    assert run_ccpr(project_root, "runs", "start", "bugfix").returncode == 0


def test_the_mv_of_the_message_moves_a_directory_git_does_not_track(tmp_path):
    project_root = make_project(tmp_path)
    (project_root / ".ccpr-local" / "recipes").mkdir(parents=True)
    (project_root / ".ccpr-local" / "recipes" / ".gitkeep").write_text("", encoding="utf-8")
    refused = run_ccpr(project_root, "runs", "start", "bugfix")

    assert refused.returncode == 1
    assert f"`{MV}`" in refused.stderr
    assert f"or `{MV}` if git does not track it" in refused.stderr
    moved = subprocess.run(shlex.split(MV), cwd=project_root, capture_output=True, text=True)

    assert moved.returncode == 0, moved.stderr
    assert (project_root / ".ccpr-custom" / "recipes" / ".gitkeep").is_file()
    assert not (project_root / ".ccpr-local").exists()
    assert run_ccpr(project_root, "runs", "start", "bugfix").returncode == 0


def test_a_project_with_only_the_new_directory_is_not_refused(tmp_path):
    project_root = make_project(tmp_path)
    (project_root / ".ccpr-custom" / "recipes").mkdir(parents=True)

    assert run_ccpr(project_root, "runs", "start", "bugfix").returncode == 0


def test_both_directories_present_are_refused_without_offering_a_git_mv(tmp_path):
    project_root = _legacy_project(tmp_path)
    (project_root / ".ccpr-custom").mkdir()

    result = run_ccpr(project_root, "runs", "start", "bugfix")

    assert result.returncode == 1
    assert ".ccpr-local" in result.stderr and ".ccpr-custom" in result.stderr
    assert "`git mv" not in result.stderr
    assert "both" in result.stderr


def test_a_legacy_file_instead_of_a_directory_is_refused_too(tmp_path):
    project_root = make_project(tmp_path)
    (project_root / ".ccpr-local").write_text("", encoding="utf-8")

    result = run_ccpr(project_root, "runs", "start", "bugfix")

    assert result.returncode == 1
    assert f"`{GIT_MV}`" in result.stderr


def test_check_reports_the_legacy_dir_as_an_error(tmp_path):
    project_root = _legacy_project(tmp_path)

    result = run_ccpr(project_root, "check")

    assert result.returncode != 0
    assert GIT_MV in result.stdout + result.stderr


def test_the_resolver_names_the_legacy_dir_as_an_issue(tmp_path):
    project_root = new_project(tmp_path)
    (project_root / ".ccpr-custom").rename(project_root / ".ccpr-local")

    resolution = resolve(data_root(), project_root=project_root, config=None)

    assert [e for e in resolution.errors if GIT_MV in e.reason]


def test_init_stops_on_a_legacy_dir_and_creates_no_custom_recipes(tmp_path):
    project_root = _legacy_project(tmp_path)

    result = run_ccpr(project_root, "init", "--non-interactive")

    assert result.returncode == 1, result.stdout
    assert f"`{GIT_MV}`" in result.stderr
    assert not (project_root / ".ccpr-custom").exists()
    assert git(project_root, "status", "--porcelain") == ""


def test_the_team_guard_blocks_on_a_legacy_dir_when_a_run_is_bound(tmp_path):
    project = new_project(tmp_path)
    run_state = start_run(project)
    session.bind(project, "sess-legacy", run_state.run)
    (project / ".ccpr-custom").rename(project / ".ccpr-local")
    payload = json.dumps(
        {
            "session_id": "sess-legacy",
            "hook_event_name": "PreToolUse",
            "tool_name": "Agent",
            "tool_input": {"subagent_type": "debugger"},
            "cwd": str(project),
        }
    )

    result = run_guard_case("team-guard", payload, env={"PATH": "/usr/bin:/bin", "CLAUDE_PROJECT_DIR": str(project)})

    assert result.returncode == 2, result.stdout
    assert GIT_MV in result.stderr
