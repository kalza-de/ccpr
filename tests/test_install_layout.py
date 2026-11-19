"""Tests for `ccpr.install.layout` -- state directory scaffolding."""

import subprocess

import pytest

from ccpr.install.layout import DIRECTORIES, ensure_layout
from ccpr.paths import UnsafeStatePathError


def test_fresh_project_creates_all_directories_with_gitkeep(tmp_path):
    result = ensure_layout(tmp_path)

    for rel in DIRECTORIES:
        dir_path = tmp_path / rel
        assert dir_path.is_dir()
        assert (dir_path / ".gitkeep").is_file()

    assert sorted(result.created) == sorted(DIRECTORIES)
    assert result.unchanged == []


def test_second_run_is_idempotent_and_reports_unchanged(tmp_path):
    ensure_layout(tmp_path)

    result = ensure_layout(tmp_path)

    assert result.created == []
    assert sorted(result.unchanged) == sorted(DIRECTORIES)


def test_existing_directory_without_gitkeep_gets_one_added(tmp_path):
    partial = tmp_path / DIRECTORIES[0]
    partial.mkdir(parents=True)

    result = ensure_layout(tmp_path)

    assert (partial / ".gitkeep").is_file()
    assert DIRECTORIES[0] in result.created


# -- symlinked .ccpr-state entry (IC-61) -------------------------------------


def test_a_symlinked_ccpr_state_subdir_raises_instead_of_creating_outside(tmp_path):
    """A hostile clone/merge can deliver `.ccpr-state/runs` as a symlink
    pointing outside the project -- plain `mkdir(exist_ok=True)` cannot
    tell that apart from an already-real directory, so `ccpr init`
    would happily write `.gitkeep` at whatever the symlink points to.
    """
    outside_target = tmp_path.parent / f"{tmp_path.name}-outside"
    outside_target.mkdir()
    (tmp_path / ".ccpr-state").mkdir()
    (tmp_path / ".ccpr-state" / "runs").symlink_to(outside_target)

    with pytest.raises(UnsafeStatePathError, match="symlink"):
        ensure_layout(tmp_path)

    assert list(outside_target.iterdir()) == []


# -- symlinked .gitkeep leaf / .ccpr-custom (IC-61 residual) ------------------


def test_a_dangling_gitkeep_symlink_is_refused_not_created_through(tmp_path):
    """`.ccpr-state/runs/.gitkeep` itself can be a symlink a hostile
    clone/merge delivers -- `verify_state_dir()`/`_target_dir()` only
    pins the *directory* ancestors, the previous `gitkeep.touch(
    exist_ok=True)` still transparently followed (or created through)
    a symlinked leaf.
    """
    outside_target = tmp_path.parent / f"{tmp_path.name}-outside"
    (tmp_path / ".ccpr-state" / "runs").mkdir(parents=True)
    (tmp_path / ".ccpr-state" / "runs" / ".gitkeep").symlink_to(outside_target / "pwned")

    with pytest.raises(UnsafeStatePathError, match="symlink"):
        ensure_layout(tmp_path)

    assert not outside_target.exists()


def test_a_gitkeep_symlink_to_an_existing_outside_file_is_refused_not_unchanged(tmp_path):
    outside_target = tmp_path.parent / f"{tmp_path.name}-outside"
    outside_target.mkdir()
    (outside_target / "existing").write_text("x\n", encoding="utf-8")
    (tmp_path / ".ccpr-state" / "runs").mkdir(parents=True)
    (tmp_path / ".ccpr-state" / "runs" / ".gitkeep").symlink_to(outside_target / "existing")

    with pytest.raises(UnsafeStatePathError, match="symlink"):
        ensure_layout(tmp_path)


def test_a_symlinked_ccpr_local_raises_instead_of_creating_outside(tmp_path):
    outside_target = tmp_path.parent / f"{tmp_path.name}-outside"
    outside_target.mkdir()
    (tmp_path / ".ccpr-custom").symlink_to(outside_target)

    with pytest.raises(UnsafeStatePathError, match="symlink"):
        ensure_layout(tmp_path)

    assert list(outside_target.iterdir()) == []


def test_a_symlinked_ccpr_local_recipes_raises_instead_of_creating_outside(tmp_path):
    outside_target = tmp_path.parent / f"{tmp_path.name}-outside"
    outside_target.mkdir()
    (tmp_path / ".ccpr-custom").mkdir()
    (tmp_path / ".ccpr-custom" / "recipes").symlink_to(outside_target)

    with pytest.raises(UnsafeStatePathError, match="symlink"):
        ensure_layout(tmp_path)

    assert list(outside_target.iterdir()) == []


def test_state_gitignore_keeps_the_lock_sentinel_and_temp_files_out_of_git_and_is_reported_as_created(tmp_path):
    result = ensure_layout(tmp_path)

    assert (tmp_path / ".ccpr-state" / ".gitignore").read_text() == "*.lock\n*.tmp\n"
    assert ".ccpr-state/.gitignore" in result.files
    assert ensure_layout(tmp_path).files == []


# -- incoming/.gitignore: agent-written findings stay out of `git status` -----


def _init_git(root):
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True, capture_output=True)


def test_incoming_gitignore_ignores_agent_findings_but_not_the_layout_files(tmp_path):
    result = ensure_layout(tmp_path)
    _init_git(tmp_path)
    incoming = tmp_path / ".ccpr-state" / "inbox" / "incoming"
    (incoming / "finding.md").write_text("x", encoding="utf-8")

    status = subprocess.run(
        ["git", "-C", str(tmp_path), "status", "--porcelain", "--untracked-files=all"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout

    assert ".ccpr-state/inbox/incoming/.gitignore" in result.files
    assert "finding.md" not in status
    assert ".ccpr-state/inbox/incoming/.gitkeep" in status
    assert ".ccpr-state/inbox/incoming/.gitignore" in status


def test_an_existing_incoming_gitignore_is_left_alone(tmp_path):
    incoming = tmp_path / ".ccpr-state" / "inbox" / "incoming"
    incoming.mkdir(parents=True)
    (incoming / ".gitignore").write_text("custom\n", encoding="utf-8")

    result = ensure_layout(tmp_path)

    assert (incoming / ".gitignore").read_text() == "custom\n"
    assert ".ccpr-state/inbox/incoming/.gitignore" not in result.files


def test_a_symlinked_incoming_gitignore_is_refused(tmp_path):
    outside = tmp_path.parent / f"{tmp_path.name}-outside"
    incoming = tmp_path / ".ccpr-state" / "inbox" / "incoming"
    incoming.mkdir(parents=True)
    (incoming / ".gitignore").symlink_to(outside / "pwned")

    with pytest.raises(UnsafeStatePathError, match="symlink"):
        ensure_layout(tmp_path)

    assert not outside.exists()
