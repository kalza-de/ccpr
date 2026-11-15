"""`ccpr init` leaves a `.claude/settings.local.json` that git tracks alone: no path written, no ignore
line, and a message with the way out.
"""

import json
import os
import re
import shlex
import subprocess
from pathlib import Path

from ccpr.engine.worktrees import worktrees_dir
from ccpr.paths import data_root

from _cli_engine_test_helpers import ccpr_argv, ccpr_env, commit_all, git, init_repo

REPO_ROOT = Path(__file__).resolve().parent.parent
CCPR_ENV = ccpr_env(REPO_ROOT / "src")
LINE = ".claude/settings.local.json"
TRACKED_TEXT = '{"permissions": {"allow": ["Bash(ls)"]}}\n'


def _init(project):
    return subprocess.run(
        ccpr_argv("init", "--project", str(project), "--non-interactive"),
        capture_output=True,
        text=True,
        env=CCPR_ENV,
    )


def _tracked_project(tmp_path):
    project = init_repo(tmp_path / "project")
    (project / ".claude").mkdir()
    (project / LINE).write_text(TRACKED_TEXT, encoding="utf-8")
    git(project, "add", "-f", LINE)
    commit_all(project, "track the local settings")
    return project


def _gitignore_lines(project):
    path = project / ".gitignore"
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def _directories(project):
    return json.loads((project / LINE).read_text(encoding="utf-8"))["permissions"].get("additionalDirectories")


def _allow(project):
    return json.loads((project / LINE).read_text(encoding="utf-8"))["permissions"]["allow"]


def _data_rule():
    return f"Read(/{os.path.realpath(data_root())}/**)"


def test_a_tracked_settings_local_file_gets_no_path_and_no_ignore_line_and_init_says_so(tmp_path):
    project = _tracked_project(tmp_path)

    result = _init(project)

    assert result.returncode == 0, result.stderr
    assert (project / LINE).read_text(encoding="utf-8") == TRACKED_TEXT
    assert git(project, "status", "--porcelain", "--", LINE) == ""
    assert LINE not in _gitignore_lines(project)
    assert f"gitignore: added {LINE}" not in result.stdout
    assert "is tracked by git" in result.stdout
    assert "wrote no path or rule into it" in result.stdout
    assert str(worktrees_dir(project)) not in result.stdout
    assert "permissions.allow" not in result.stdout


def test_the_way_out_the_message_names_run_from_its_text_lets_init_add_the_path(tmp_path):
    project = _tracked_project(tmp_path)
    message = next(line for line in _init(project).stdout.splitlines() if "is tracked by git" in line)

    commands = re.findall(r"`([^`]+)`", message)
    assert [shlex.split(command)[:2] for command in commands] == [["git", "rm"], ["ccpr", "init"]]
    for command in commands:
        argv = shlex.split(command)
        if argv[0] == "git":
            subprocess.run(["git", "-C", str(project), *argv[1:]], check=True, capture_output=True)
        else:
            result = _init(project)
            assert result.returncode == 0, result.stderr

    assert _directories(project) == [str(worktrees_dir(project))]
    assert _allow(project) == ["Bash(ls)", _data_rule()]
    assert LINE in _gitignore_lines(project)
    assert "is tracked by git" not in result.stdout


def test_an_untracked_settings_local_file_still_gets_the_path_and_the_ignore_line(tmp_path):
    project = init_repo(tmp_path / "project")

    result = _init(project)

    assert result.returncode == 0, result.stderr
    assert _directories(project) == [str(worktrees_dir(project))]
    assert _allow(project) == [_data_rule()]
    assert LINE in _gitignore_lines(project)
    assert "is tracked by git" not in result.stdout


def _step_7():
    text = (REPO_ROOT / "docs" / "handbook" / "commands.md").read_text(encoding="utf-8")
    start = text.index("### `ccpr init`")
    section = " ".join(text[start : text.index("### `ccpr check`", start)].split())
    return section[section.index(" 7. ") : section.index(" 8. ")]


def test_the_handbook_says_init_leaves_a_tracked_settings_local_file_alone_and_names_the_way_out():
    step_7 = _step_7()

    assert (
        "If git tracks `.claude/settings.local.json`, step 4 adds no ignore line for it and this step writes "
        "no path or rule into it;" in step_7
    )
    assert "`init` then says `settings.local.json: .claude/settings.local.json is tracked by git`" in step_7
    assert (
        "and names the way out: run `git rm --cached .claude/settings.local.json`, then `ccpr init` again, "
        "which adds them." in step_7
    )
