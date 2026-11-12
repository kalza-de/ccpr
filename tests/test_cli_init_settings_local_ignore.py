"""`ccpr init` makes git ignore `.claude/settings.local.json` before it writes the worktrees path into it."""

import subprocess
from pathlib import Path

from ccpr.install import run as install_run
from ccpr.install.run import run_init
from ccpr.paths import data_root

from _cli_engine_test_helpers import ccpr_argv, ccpr_env, git, init_repo

REPO_ROOT = Path(__file__).resolve().parent.parent
CCPR_ENV = ccpr_env(REPO_ROOT / "src")
LINE = ".claude/settings.local.json"
ADDED_MESSAGE = f"gitignore: added {LINE}"


def _init(project):
    return subprocess.run(
        ccpr_argv("init", "--project", str(project), "--non-interactive"),
        capture_output=True,
        text=True,
        env=CCPR_ENV,
    )


def _project(tmp_path):
    return init_repo(tmp_path / "project")


def _gitignore(project):
    return (project / ".gitignore").read_bytes()


def _staged(project):
    git(project, "add", "-A")
    return git(project, "diff", "--cached", "--name-only").split()


def _is_ignored(project, rel=LINE):
    return subprocess.run(["git", "-C", str(project), "check-ignore", "-q", rel]).returncode == 0


def test_a_project_without_a_rule_gets_the_line_and_git_add_stages_nothing_of_the_file(tmp_path):
    project = _project(tmp_path)

    result = _init(project)

    assert result.returncode == 0, result.stderr
    assert (project / LINE).is_file()
    assert LINE.encode() in _gitignore(project).split(b"\n")
    assert LINE not in _staged(project)
    assert ADDED_MESSAGE in result.stdout.splitlines()


def test_a_rule_in_gitignore_is_enough_and_adds_nothing(tmp_path):
    project = _project(tmp_path)
    (project / ".gitignore").write_bytes(b"settings.local.json\n")

    result = _init(project)

    assert result.returncode == 0, result.stderr
    assert LINE.encode() not in _gitignore(project).split(b"\n")
    assert ADDED_MESSAGE not in result.stdout


def test_a_rule_in_git_info_exclude_is_enough_and_adds_nothing(tmp_path):
    project = _project(tmp_path)
    (project / ".git" / "info").mkdir(exist_ok=True)
    (project / ".git" / "info" / "exclude").write_text(f"{LINE}\n", encoding="utf-8")

    result = _init(project)

    assert result.returncode == 0, result.stderr
    assert LINE.encode() not in _gitignore(project).split(b"\n")
    assert ADDED_MESSAGE not in result.stdout


def test_a_rule_in_a_global_excludes_file_is_enough_and_adds_nothing(tmp_path):
    project = _project(tmp_path)
    excludes = tmp_path / "global-excludes"
    excludes.write_text(f"{LINE}\n", encoding="utf-8")
    git(project, "config", "core.excludesFile", str(excludes))

    result = _init(project)

    assert result.returncode == 0, result.stderr
    assert LINE.encode() not in _gitignore(project).split(b"\n")
    assert ADDED_MESSAGE not in result.stdout


def test_the_line_gets_the_ending_of_the_gitignore_it_joins(tmp_path):
    project = _project(tmp_path)
    (project / ".gitignore").write_bytes(b"build\r\nnode_modules\r\n")

    _init(project)

    assert _gitignore(project).startswith(b"build\r\nnode_modules\r\n" + LINE.encode() + b"\r\n")


def test_a_gitignore_without_a_final_newline_gets_a_separator_and_the_line(tmp_path):
    project = _project(tmp_path)
    (project / ".gitignore").write_bytes(b"build")

    _init(project)

    assert _gitignore(project).startswith(b"build\n" + LINE.encode() + b"\n")


def test_a_blanket_claude_ignore_is_still_replaced_and_no_second_line_is_added(tmp_path):
    project = _project(tmp_path)
    (project / ".gitignore").write_bytes(b"build\n.claude/\n")

    result = _init(project)

    assert result.returncode == 0, result.stderr
    assert _gitignore(project).split(b"\n").count(LINE.encode()) == 1
    assert f"gitignore: replaced the blanket ignore .claude/ by {LINE}" in result.stdout.splitlines()
    assert ADDED_MESSAGE not in result.stdout
    assert not _is_ignored(project, ".claude/settings.json")


def test_a_second_init_adds_nothing_and_says_nothing(tmp_path):
    project = _project(tmp_path)
    _init(project)
    after_first = _gitignore(project)

    result = _init(project)

    assert _gitignore(project) == after_first
    assert ADDED_MESSAGE not in result.stdout


def test_the_line_is_in_gitignore_before_init_writes_the_path_into_the_file(tmp_path, monkeypatch):
    project = _project(tmp_path)
    seen = []
    real = install_run.settings_mod.add_additional_directory

    def spy(project_root, directory):
        seen.append(_is_ignored(project_root))
        return real(project_root, directory)

    monkeypatch.setattr(install_run.settings_mod, "add_additional_directory", spy)

    outcome = run_init(project=project, data_root=data_root(), non_interactive=True)

    assert outcome.exit_code == 0, outcome.errors
    assert seen == [True]


def _init_section():
    text = (REPO_ROOT / "docs" / "handbook" / "commands.md").read_text(encoding="utf-8")
    start = text.index("### `ccpr init`")
    return " ".join(text[start : text.index("### `ccpr check`", start)].split())


def test_the_handbook_says_init_adds_the_ignore_line_when_no_rule_covers_the_file_and_before_step_7():
    step_4 = _init_section()
    step_4 = step_4[step_4.index(" 4. Replaces") : step_4.index(" 5. Copies")]

    assert (
        "Unless git already ignores `.claude/settings.local.json` (by `.gitignore`, `.git/info/exclude` or a "
        "global excludes file), it then appends that line to `.gitignore` in the file's own line ending and "
        "reports `gitignore: added .claude/settings.local.json`; where a rule already ignores the file it adds "
        "nothing. This happens before step 7 writes an absolute path into that file." in step_4
    )
