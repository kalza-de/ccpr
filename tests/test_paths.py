"""Tests for `ccpr.paths` -- shared project-root detection and
`.ccpr-state` symlink-ancestor pinning (IC-61).
"""

import importlib.resources
import zipfile
from pathlib import Path

import pytest

from ccpr.errors import EngineError
from ccpr.paths import STATE_DIRNAME, UnsafeStatePathError, data_root, detect_project_root, verify_state_dir


def test_parent_of_dot_ccpr_is_the_project_root():
    ccpr_root = Path("/some/project/.ccpr")

    assert detect_project_root(ccpr_root) == Path("/some/project")


def test_non_dot_ccpr_directory_name_has_no_detected_project_root():
    ccpr_root = Path("/checkouts/ccpr-dev")

    assert detect_project_root(ccpr_root) is None


def test_data_root_is_the_packaged_data_directory():
    root = data_root()

    assert root.is_dir()
    assert root == Path(__file__).resolve().parent.parent / "src" / "ccpr" / "data"
    for name in ("agents", "recipes", "phases", "orchestrator", "hooks"):
        assert (root / name).is_dir()


def test_data_root_fails_loudly_when_the_package_data_is_not_a_filesystem_directory(monkeypatch, tmp_path):
    # The zipped package root has a `data` directory, so only the
    # "is a real filesystem path" check can refuse it.
    package_root = zipfile.Path(_zip_with_a_data_directory(tmp_path), at="ccpr/")
    assert (package_root / "data").is_dir()
    monkeypatch.setattr(importlib.resources, "files", lambda package: package_root)

    with pytest.raises(EngineError, match="not a directory on the filesystem"):
        data_root()


def _zip_with_a_data_directory(tmp_path):
    archive = tmp_path / "ccpr.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("ccpr/data/x", "")
    return archive


# -- verify_state_dir(): read mode (create=False) --------------------------


def test_verify_state_dir_on_a_project_with_no_state_yet_returns_the_path(tmp_path):
    result = verify_state_dir(tmp_path, "runs")

    assert result == tmp_path / STATE_DIRNAME / "runs"


def test_verify_state_dir_returns_the_path_when_everything_is_real(tmp_path):
    (tmp_path / STATE_DIRNAME / "runs").mkdir(parents=True)

    result = verify_state_dir(tmp_path, "runs")

    assert result == tmp_path / STATE_DIRNAME / "runs"


def test_verify_state_dir_refuses_a_symlinked_state_dir(tmp_path):
    real = tmp_path / "elsewhere"
    real.mkdir()
    (tmp_path / STATE_DIRNAME).symlink_to(real)

    with pytest.raises(UnsafeStatePathError, match="symlink"):
        verify_state_dir(tmp_path, "runs")


def test_verify_state_dir_refuses_a_symlinked_subdirectory(tmp_path):
    (tmp_path / STATE_DIRNAME).mkdir()
    real = tmp_path / "elsewhere"
    real.mkdir()
    (tmp_path / STATE_DIRNAME / "runs").symlink_to(real)

    with pytest.raises(UnsafeStatePathError, match="symlink"):
        verify_state_dir(tmp_path, "runs")


def test_verify_state_dir_refuses_a_symlinked_nested_subdirectory(tmp_path):
    (tmp_path / STATE_DIRNAME / "inbox").mkdir(parents=True)
    real = tmp_path / "elsewhere"
    real.mkdir()
    (tmp_path / STATE_DIRNAME / "inbox" / "incoming").symlink_to(real)

    with pytest.raises(UnsafeStatePathError, match="symlink"):
        verify_state_dir(tmp_path, "inbox", "incoming")


def test_verify_state_dir_refuses_a_dangling_symlink(tmp_path):
    (tmp_path / STATE_DIRNAME).symlink_to(tmp_path / "does-not-exist")

    with pytest.raises(UnsafeStatePathError):
        verify_state_dir(tmp_path, "runs")


def test_verify_state_dir_refuses_a_plain_file_where_a_directory_is_expected(tmp_path):
    (tmp_path / STATE_DIRNAME).mkdir()
    (tmp_path / STATE_DIRNAME / "runs").write_text("not a directory\n", encoding="utf-8")

    with pytest.raises(UnsafeStatePathError):
        verify_state_dir(tmp_path, "runs")


def test_verify_state_dir_allows_a_symlinked_project_root(tmp_path):
    # The project root itself is never checked -- a symlinked workspace
    # directory is a normal, legitimate setup and must keep working.
    real_root = tmp_path / "real-root"
    (real_root / STATE_DIRNAME / "runs").mkdir(parents=True)
    linked_root = tmp_path / "linked-root"
    linked_root.symlink_to(real_root)

    result = verify_state_dir(linked_root, "runs")

    assert result == linked_root / STATE_DIRNAME / "runs"


# -- verify_state_dir(): create mode (create=True) --------------------------


def test_verify_state_dir_create_makes_missing_directories(tmp_path):
    result = verify_state_dir(tmp_path, "workitems", create=True)

    assert result.is_dir()
    assert not result.is_symlink()
    assert result == tmp_path / STATE_DIRNAME / "workitems"


def test_verify_state_dir_create_is_idempotent_on_existing_real_directories(tmp_path):
    (tmp_path / STATE_DIRNAME / "workitems").mkdir(parents=True)

    result = verify_state_dir(tmp_path, "workitems", create=True)

    assert result == tmp_path / STATE_DIRNAME / "workitems"


def test_verify_state_dir_create_still_refuses_a_preexisting_symlinked_state_dir(tmp_path):
    real = tmp_path / "elsewhere"
    real.mkdir()
    (tmp_path / STATE_DIRNAME).symlink_to(real)

    with pytest.raises(UnsafeStatePathError):
        verify_state_dir(tmp_path, "workitems", create=True)

    # Nothing was created inside the symlink target -- the attempt was
    # refused before ever descending into it.
    assert list(real.iterdir()) == []


def test_verify_state_dir_create_still_refuses_a_dangling_symlinked_subdirectory(tmp_path):
    (tmp_path / STATE_DIRNAME).mkdir()
    (tmp_path / STATE_DIRNAME / "workitems").symlink_to(tmp_path / "does-not-exist")

    with pytest.raises(UnsafeStatePathError):
        verify_state_dir(tmp_path, "workitems", create=True)


def test_verify_state_dir_create_with_no_parts_creates_just_the_state_dir(tmp_path):
    result = verify_state_dir(tmp_path, create=True)

    assert result == tmp_path / STATE_DIRNAME
    assert result.is_dir()


def test_verify_state_dir_create_tolerates_a_concurrent_creator(tmp_path, monkeypatch):
    # Two callers racing to create the same missing directory for the
    # first time must not crash the loser with FileExistsError -- a
    # concurrent creator winning the race is not itself unsafe, only a
    # symlink or non-directory landing there would be.
    import pathlib

    real_mkdir = pathlib.Path.mkdir

    def racy_mkdir(self, *args, **kwargs):
        # Simulate another process having just created this exact
        # directory between our lstat() and our own mkdir() call.
        real_mkdir(self, *args, **kwargs)
        raise FileExistsError(17, "File exists")

    monkeypatch.setattr(pathlib.Path, "mkdir", racy_mkdir)

    result = verify_state_dir(tmp_path, "workitems", create=True)

    assert result.is_dir()
    assert not result.is_symlink()


def test_unsafe_state_path_error_carries_path_and_reason_separately(tmp_path):
    real = tmp_path / "elsewhere"
    real.mkdir()
    (tmp_path / STATE_DIRNAME).symlink_to(real)

    with pytest.raises(UnsafeStatePathError) as exc_info:
        verify_state_dir(tmp_path, "runs")

    assert exc_info.value.path == tmp_path / STATE_DIRNAME
    assert "symlink" in exc_info.value.reason
