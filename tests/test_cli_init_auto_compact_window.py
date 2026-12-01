"""`ccpr init` sets `autoCompactWindow` (500000) in the user-local `.claude/settings.local.json` when
the key is missing, keeps an existing value and says so, and writes it into no committed file.
"""

import json
import subprocess
from pathlib import Path

from _cli_engine_test_helpers import ccpr_argv, ccpr_env, commit_all, git, init_repo

CCPR_ENV = ccpr_env(Path(__file__).resolve().parent.parent / "src")
LINE = ".claude/settings.local.json"


def _project(tmp_path):
    return init_repo(tmp_path / "project")


def _local(project):
    return project / LINE


def _data(project):
    return json.loads(_local(project).read_text(encoding="utf-8"))


def _init(project):
    return subprocess.run(
        ccpr_argv("init", "--project", str(project), "--non-interactive"),
        capture_output=True,
        text=True,
        env=CCPR_ENV,
    )


def test_init_writes_autoCompactWindow_and_says_so(tmp_path):
    project = _project(tmp_path)

    result = _init(project)

    assert result.returncode == 0, result.stderr
    assert _data(project)["autoCompactWindow"] == 500000
    assert "settings.local.json: set autoCompactWindow to 500000" in result.stdout


def test_init_keeps_an_existing_different_value_and_says_so(tmp_path):
    project = _project(tmp_path)
    _local(project).parent.mkdir()
    _local(project).write_text('{"autoCompactWindow": 300000}', encoding="utf-8")

    result = _init(project)

    assert result.returncode == 0, result.stderr
    assert _data(project)["autoCompactWindow"] == 300000
    assert "settings.local.json: autoCompactWindow is already set (300000), left as it is" in result.stdout
    assert "set autoCompactWindow to" not in result.stdout


def test_rerun_leaves_the_file_unchanged(tmp_path):
    project = _project(tmp_path)
    _init(project)
    before = _local(project).read_bytes()

    result = _init(project)

    assert result.returncode == 0, result.stderr
    assert _local(project).read_bytes() == before
    assert "settings.local.json: autoCompactWindow is already set (500000), left as it is" in result.stdout


def test_tracked_settings_local_gets_no_key(tmp_path):
    project = _project(tmp_path)
    _local(project).parent.mkdir()
    tracked = '{"permissions": {"allow": ["Bash(ls)"]}}\n'
    _local(project).write_text(tracked, encoding="utf-8")
    git(project, "add", "-f", LINE)
    commit_all(project, "track the local settings")

    result = _init(project)

    assert result.returncode == 0, result.stderr
    assert "autoCompactWindow" not in _local(project).read_text(encoding="utf-8")
    assert "autoCompactWindow" not in result.stdout


def test_invalid_settings_local_exits_one_and_writes_no_key(tmp_path):
    project = _project(tmp_path)
    _local(project).parent.mkdir()
    _local(project).write_bytes(b"{not json")

    result = _init(project)

    assert result.returncode == 1
    assert str(_local(project)) in result.stderr
    assert _local(project).read_bytes() == b"{not json"


def test_the_key_is_in_no_committed_file(tmp_path):
    project = _project(tmp_path)
    _init(project)
    git(project, "add", "-A")

    committed = [name for name in git(project, "ls-files").split() if name != LINE]
    assert ".claude/settings.json" in committed
    for name in committed:
        text = (project / name).read_text(encoding="utf-8", errors="replace")
        assert "autoCompactWindow" not in text, name
