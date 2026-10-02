"""Tests for `ccpr.saferead`: the one O_NOFOLLOW/O_NONBLOCK-pinned file read
(symlinks refused, FIFOs/devices refused without hanging, optional size cap)
behind `--body-file`, gate artifacts, inbox ingestion and document loading.
"""

import os
import signal

import pytest

from ccpr import saferead


@pytest.fixture
def no_hang():
    """Fail instead of hanging forever if an open() on a FIFO blocks."""

    def _raise(signum, frame):
        raise AssertionError("open() blocked on a FIFO")

    previous = signal.signal(signal.SIGALRM, _raise)
    signal.alarm(10)
    yield
    signal.alarm(0)
    signal.signal(signal.SIGALRM, previous)


def test_read_text_returns_the_files_content(tmp_path):
    path = tmp_path / "body.md"
    path.write_text("Steps to reproduce.\n", encoding="utf-8")

    assert saferead.read_text(path, 1024) == "Steps to reproduce.\n"


def test_read_text_without_a_cap_reads_any_size(tmp_path):
    path = tmp_path / "big.md"
    path.write_bytes(b"x" * 5000)

    assert saferead.read_text(path) == "x" * 5000


def test_read_text_flags_a_missing_file(tmp_path):
    with pytest.raises(saferead.UnsafeFileReadError) as exc_info:
        saferead.read_text(tmp_path / "missing.md", 1024)

    assert exc_info.value.missing


def test_read_text_refuses_a_symlink(tmp_path):
    real = tmp_path / "real.md"
    real.write_text("hello\n", encoding="utf-8")
    link = tmp_path / "link.md"
    link.symlink_to(real)

    with pytest.raises(saferead.UnsafeFileReadError, match="symlink") as exc_info:
        saferead.read_text(link, 1024)

    assert not exc_info.value.missing


def test_read_text_refuses_a_fifo_without_hanging(tmp_path, no_hang):
    fifo_path = tmp_path / "body.fifo"
    os.mkfifo(fifo_path)

    with pytest.raises(saferead.UnsafeFileReadError, match="not a regular file"):
        saferead.read_text(fifo_path, 1024)


def test_read_text_refuses_a_file_over_the_cap_and_reports_its_size(tmp_path):
    path = tmp_path / "body.md"
    path.write_bytes(b"x" * 11)

    with pytest.raises(saferead.UnsafeFileReadError, match="cap") as exc_info:
        saferead.read_text(path, 10)

    assert exc_info.value.size == 11


def test_read_text_accepts_a_file_at_exactly_the_cap(tmp_path):
    path = tmp_path / "body.md"
    path.write_bytes(b"x" * 10)

    assert saferead.read_text(path, 10) == "x" * 10


def test_read_text_raises_for_invalid_utf8(tmp_path):
    path = tmp_path / "body.md"
    path.write_bytes(b"\xff\xfe")

    with pytest.raises(saferead.UnsafeFileReadError):
        saferead.read_text(path, 1024)


def test_ensure_regular_file_accepts_a_regular_file_of_any_size(tmp_path):
    path = tmp_path / "big.md"
    path.write_bytes(b"\xff" * 5000)

    saferead.ensure_regular_file(path)


def test_ensure_regular_file_refuses_a_fifo_without_hanging(tmp_path, no_hang):
    fifo_path = tmp_path / "pipe"
    os.mkfifo(fifo_path)

    with pytest.raises(saferead.UnsafeFileReadError, match="not a regular file"):
        saferead.ensure_regular_file(fifo_path)
