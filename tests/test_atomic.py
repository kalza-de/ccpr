"""Tests for `ccpr.atomic.write_atomic()`, the one crash-safe file writer:
unique sibling temp file, fsync, `os.replace`, so a reader never sees a
partial file, a crash leaves the original intact, and concurrent writers
(parallel `ccpr` processes on one project) cannot clobber each other's
temp file.
"""

import multiprocessing
import os
import sys

import pytest

from ccpr import atomic
from ccpr.atomic import write_atomic


def _hammer(path, marker, rounds):
    for i in range(rounds):
        write_atomic(path, f"{marker}-{i}\n")


def test_creates_the_file_with_the_given_content(tmp_path):
    target = tmp_path / "run.md"

    write_atomic(target, "hello\n")

    assert target.read_text(encoding="utf-8") == "hello\n"


def test_creates_missing_parent_directories(tmp_path):
    target = tmp_path / "a" / "b" / "run.md"

    write_atomic(target, "hello\n")

    assert target.read_text(encoding="utf-8") == "hello\n"


def test_overwrites_existing_content_and_leaves_no_temp_file(tmp_path):
    target = tmp_path / "run.md"
    target.write_text("old\n", encoding="utf-8")

    write_atomic(target, "new\n")
    write_atomic(target, "newer\n")

    assert target.read_text(encoding="utf-8") == "newer\n"
    assert [p.name for p in tmp_path.iterdir()] == ["run.md"]


def test_failing_write_keeps_the_previous_file_and_removes_the_temp_file(tmp_path, monkeypatch):
    target = tmp_path / "run.md"
    target.write_text("previous\n", encoding="utf-8")

    def _boom(*args, **kwargs):
        raise OSError("simulated disk failure")

    monkeypatch.setattr(os, "fsync", _boom)

    with pytest.raises(OSError):
        write_atomic(target, "new\n")

    assert target.read_text(encoding="utf-8") == "previous\n"
    assert [p.name for p in tmp_path.iterdir()] == ["run.md"]


def test_temp_files_are_unique_per_call_and_keep_the_tmp_suffix(tmp_path, monkeypatch):
    # `runs` skips `*.tmp` when listing run state, so the suffix is load-bearing.
    seen = []
    real_replace = os.replace

    def spying_replace(src, dst):
        seen.append(os.path.basename(src))
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", spying_replace)

    write_atomic(tmp_path / "out.txt", "a\n")
    write_atomic(tmp_path / "out.txt", "b\n")

    assert len(set(seen)) == 2
    assert all(name.endswith(".tmp") for name in seen)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX rename semantics")
def test_parallel_processes_writing_one_path_never_fail_or_tear_the_file(tmp_path):
    target = tmp_path / "run.md"
    ctx = multiprocessing.get_context("spawn")
    procs = [ctx.Process(target=_hammer, args=(target, f"p{n}", 200)) for n in range(4)]

    for proc in procs:
        proc.start()
    for proc in procs:
        proc.join(timeout=60)

    assert [proc.exitcode for proc in procs] == [0, 0, 0, 0]
    assert target.read_text(encoding="utf-8") in {f"p{n}-{i}\n" for n in range(4) for i in range(200)}
    assert [p.name for p in tmp_path.iterdir()] == ["run.md"]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file mode bits, not meaningful on Windows")
def test_mode_is_applied_at_creation_not_via_a_later_chmod(tmp_path, monkeypatch):
    # A secrets file must never exist on disk with looser permissions, even briefly.
    def _forbidden_chmod(*args, **kwargs):
        raise AssertionError("write_atomic(mode=...) must not call os.chmod()")

    monkeypatch.setattr(os, "chmod", _forbidden_chmod)
    target = tmp_path / "secret.yml"

    write_atomic(target, "content\n", mode=0o600)

    assert target.read_text(encoding="utf-8") == "content\n"
    assert (target.stat().st_mode & 0o777) == 0o600


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file mode bits, not meaningful on Windows")
def test_without_mode_the_umask_governs_permissions(tmp_path):
    target = tmp_path / "out.txt"
    previous_umask = os.umask(0o022)
    try:
        write_atomic(target, "hello\n")
    finally:
        os.umask(previous_umask)

    assert (target.stat().st_mode & 0o777) == 0o644


def test_write_atomic_writes_raw_bytes_unchanged(tmp_path):
    target = tmp_path / "sub" / "blob.md"
    data = b"line\r\nsecond \xff\xfe\n"

    atomic.write_atomic(target, data)

    assert target.read_bytes() == data


def test_create_exclusive_creates_a_missing_file_and_leaves_an_existing_one_alone(tmp_path):
    target = tmp_path / "entry.md"

    assert atomic.create_exclusive(target, "first") is True
    assert atomic.create_exclusive(target, "second") is False

    assert target.read_text() == "first"
    assert [p.name for p in tmp_path.iterdir()] == ["entry.md"]
