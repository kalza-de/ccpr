"""Tests for `ccpr.commands.context`: `build_context()` (the shared
project-root/config/resolution lookup every engine CLI subcommand
(`status`, `next`, `runs`, `step`, `outcome`, `gate`, `decide`,
`inbox`) goes through) and `print_error()`/`print_notice()`/
`print_warning()` (the shared, sanitizing stderr printers every
command's error/warning path should go through -- pentest MEDIUM-002
round 3, see IC-58 commit history).

Both `UsageError` branches are exercised directly here, in-process,
rather than through one of the eight subcommands that happen to wrap
them -- the branches themselves live in this one shared function, not
in any subcommand.
"""

from pathlib import Path

import pytest

from ccpr.commands import context

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_build_context_rejects_a_project_flag_that_is_not_a_directory(tmp_path):
    not_a_dir = tmp_path / "does-not-exist"

    with pytest.raises(context.UsageError, match="no such directory"):
        context.build_context(REPO_ROOT, project=not_a_dir)


def test_build_context_rejects_a_project_flag_pointing_at_a_file(tmp_path):
    a_file = tmp_path / "some-file.txt"
    a_file.write_text("x", encoding="utf-8")

    with pytest.raises(context.UsageError, match="no such directory"):
        context.build_context(REPO_ROOT, project=a_file)


def test_build_context_cannot_auto_detect_the_project_root_without_project_flag():
    # ccpr's own dev checkout (this repo) is not laid out as a `.ccpr/`
    # submodule -- REPO_ROOT.name is "ccpr", not ".ccpr" -- so
    # detect_project_root() has nothing to key on without --project.
    with pytest.raises(context.UsageError, match="could not determine the project root"):
        context.build_context(REPO_ROOT, project=None)


def test_build_context_succeeds_with_an_explicit_project_directory(tmp_path):
    project = tmp_path / "project"
    project.mkdir()

    ctx = context.build_context(REPO_ROOT, project=project)

    assert ctx.project_root == project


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
# across scripts/ccpr/commands/*.py. These three shared printers are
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
