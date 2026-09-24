"""Tests for `ccpr.commands.context.build_context()` -- the shared
project-root/config/resolution lookup every engine CLI subcommand
(`status`, `next`, `runs`, `step`, `outcome`, `gate`, `decide`,
`inbox`) goes through via `ccpr.commands.context`.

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
