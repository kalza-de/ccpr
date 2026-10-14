"""Tests for `ccpr.commands.context`: `build_context()` (the shared
project-root/config/resolution lookup every engine CLI subcommand
(`status`, `next`, `runs`, `step`, `outcome`, `gate`, `decide`,
`inbox`) goes through) and `print_error()`/`print_notice()`/
`print_warning()` (the shared, sanitizing stderr printers every
command's error/warning path should go through -- pentest MEDIUM-002
round 3, see IC-58 commit history).

The project-root branches are exercised directly here, in-process,
rather than through one of the subcommands that happen to wrap them --
they live in this one shared function, not in any subcommand.
"""

from pathlib import Path

import pytest

from ccpr.commands import context
from ccpr.engine import gitops

from _cli_engine_test_helpers import init_repo

REPO_ROOT = Path(__file__).resolve().parent.parent


def _git_project(root):
    return init_repo(root).resolve()


def test_build_context_rejects_a_project_flag_that_is_not_a_directory(tmp_path):
    not_a_dir = tmp_path / "does-not-exist"

    with pytest.raises(gitops.ProjectRootError, match="does not exist") as excinfo:
        context.build_context(REPO_ROOT, project=not_a_dir)

    assert "does-not-exist" in str(excinfo.value)


def test_build_context_rejects_a_project_flag_pointing_at_a_file(tmp_path):
    a_file = tmp_path / "some-file.txt"
    a_file.write_text("x", encoding="utf-8")

    with pytest.raises(gitops.ProjectRootError, match="not a directory"):
        context.build_context(REPO_ROOT, project=a_file)


def test_build_context_without_project_flag_and_outside_a_git_repository_is_an_error_naming_the_directory(tmp_path):
    with pytest.raises(gitops.ProjectRootError, match="not inside a git repository") as excinfo:
        context.build_context(REPO_ROOT, project=None, env={})

    assert str(tmp_path) in str(excinfo.value)


def test_build_context_without_project_flag_uses_the_working_directory_resolved_to_the_main_checkout(
    tmp_path, monkeypatch
):
    project = _git_project(tmp_path / "project")
    (project / "sub").mkdir()
    monkeypatch.chdir(project / "sub")

    ctx = context.build_context(REPO_ROOT, project=None, env={})

    assert ctx.project_root == project


def test_build_context_prefers_claude_project_dir_over_the_working_directory(tmp_path):
    project = _git_project(tmp_path / "project")

    ctx = context.build_context(REPO_ROOT, project=None, env={"CLAUDE_PROJECT_DIR": str(project)})

    assert ctx.project_root == project


def test_build_context_resolves_a_project_flag_to_the_main_checkout(tmp_path):
    project = _git_project(tmp_path / "project")
    (project / "sub").mkdir()

    ctx = context.build_context(REPO_ROOT, project=project / "sub")

    assert ctx.project_root == project


def test_build_context_succeeds_with_an_explicit_project_directory(tmp_path):
    project = _git_project(tmp_path / "project")

    ctx = context.build_context(REPO_ROOT, project=project)

    assert ctx.project_root == project


def test_a_project_root_error_is_a_usage_error_exit_code_with_the_message_on_stderr(tmp_path, capsys):
    exit_code = context.failure_exit_code("ccpr fixture", gitops.ProjectRootError(f"{tmp_path} is not inside a git repository"))

    assert exit_code == context.EXIT_USAGE_ERROR
    err = capsys.readouterr().err
    assert err.startswith("ccpr fixture: error: ")
    assert str(tmp_path) in err


# -- print_error / print_notice / print_warning ---------------------------
#
# Round 3 HIGH finding: round 1 wired sanitize_for_terminal() into the
# field-printing functions only -- every command's error print still
# interpolated str(exc) raw. An exception raised while consulting a
# work-item provider can embed tracker-sourced free text verbatim (see
# ccpr.engine.workitems.youtrack._read_milestone(), which joins raw
# Fix-version names into a WorkItemValidationError with no `!r`), so a
# hostile value there reached the terminal unescaped via any of the
# ~40 `print(f"...: error: {exc}", file=sys.stderr)`-shaped sites
# across src/ccpr/commands/*.py. These three shared printers are
# the one place every such site now goes through.

_HOSTILE = "boom\x1b]0;pwned\x07\x1b[2K"


def test_print_error_sanitizes_a_hostile_exception_message(capsys):
    context.print_error("ccpr fixture", ValueError(_HOSTILE))

    err = capsys.readouterr().err
    assert "\x1b" not in err
    assert "\x07" not in err
    assert "\\x1b" in err
    assert err.startswith("ccpr fixture: error: ")


def test_print_notice_sanitizes_a_hostile_exception_message(capsys):
    context.print_notice("ccpr fixture", context.NothingToDoError(_HOSTILE))

    err = capsys.readouterr().err
    assert "\x1b" not in err
    assert "\x07" not in err
    assert "\\x1b" in err
    assert err.startswith("ccpr fixture: ")
    assert "error:" not in err


def test_print_warning_sanitizes_a_hostile_message(capsys):
    context.print_warning("ccpr fixture", _HOSTILE)

    err = capsys.readouterr().err
    assert "\x1b" not in err
    assert "\x07" not in err
    assert "\\x1b" in err
    assert err.startswith("ccpr fixture: warning: ")
