"""Tests for `ccpr.engine.saferead.read_capped()`: the O_NOFOLLOW/
O_NONBLOCK-pinned, size-capped read `ccpr.commands.workitem_cmd` uses
for `--body-file` (IC-57, pentest finding L1).
"""

import os

import pytest

from ccpr.engine import saferead


def test_read_capped_returns_the_files_content(tmp_path):
    path = tmp_path / "body.md"
    path.write_text("Steps to reproduce.\n", encoding="utf-8")

    assert saferead.read_capped(str(path), 1024) == "Steps to reproduce.\n"


def test_read_capped_raises_for_a_missing_file(tmp_path):
    with pytest.raises(saferead.UnsafeFileReadError):
        saferead.read_capped(str(tmp_path / "missing.md"), 1024)


def test_read_capped_refuses_a_symlink(tmp_path):
    real = tmp_path / "real.md"
    real.write_text("hello\n", encoding="utf-8")
    link = tmp_path / "link.md"
    link.symlink_to(real)

    with pytest.raises(saferead.UnsafeFileReadError):
        saferead.read_capped(str(link), 1024)


def test_read_capped_refuses_a_fifo(tmp_path):
    fifo_path = tmp_path / "body.fifo"
    os.mkfifo(fifo_path)

    with pytest.raises(saferead.UnsafeFileReadError, match="not a regular file"):
        saferead.read_capped(str(fifo_path), 1024)


def test_read_capped_refuses_a_file_over_the_cap(tmp_path):
    path = tmp_path / "body.md"
    path.write_bytes(b"x" * 11)

    with pytest.raises(saferead.UnsafeFileReadError, match="cap"):
        saferead.read_capped(str(path), 10)


def test_read_capped_accepts_a_file_at_exactly_the_cap(tmp_path):
    path = tmp_path / "body.md"
    path.write_bytes(b"x" * 10)

    assert saferead.read_capped(str(path), 10) == "x" * 10


def test_read_capped_raises_for_invalid_utf8(tmp_path):
    path = tmp_path / "body.md"
    path.write_bytes(b"\xff\xfe")

    with pytest.raises(saferead.UnsafeFileReadError):
        saferead.read_capped(str(path), 1024)
