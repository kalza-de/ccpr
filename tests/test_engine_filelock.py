"""Tests for `ccpr.engine.filelock`: a blocking, timeout-bounded
exclusive lock -- the primitive `ccpr.engine.workitems.files` uses to
serialize every write against the flat-file work-item store (IC-57,
fix for the lost-write race in `create_milestone()`/`create_item()`
under concurrent CLI invocations).
"""

import multiprocessing
import time

import pytest

from ccpr.engine import filelock


def test_exclusive_lock_creates_the_sentinel_file(tmp_path):
    path = tmp_path / "sub" / "workitems.lock"

    with filelock.exclusive_lock(path):
        pass

    assert path.is_file()


def test_exclusive_lock_can_be_acquired_again_after_release(tmp_path):
    path = tmp_path / "workitems.lock"

    with filelock.exclusive_lock(path):
        pass
    # Would hang (or, with a short timeout, raise) if the first
    # acquisition were still held.
    with filelock.exclusive_lock(path, timeout=2):
        pass


def test_exclusive_lock_is_released_even_when_the_body_raises(tmp_path):
    path = tmp_path / "workitems.lock"

    with pytest.raises(ValueError):
        with filelock.exclusive_lock(path):
            raise ValueError("boom")

    with filelock.exclusive_lock(path, timeout=2):
        pass


def _hold_lock(path, ready, release):
    with filelock.exclusive_lock(path):
        ready.set()
        release.wait(timeout=10)


def test_exclusive_lock_times_out_cleanly_while_another_process_holds_it(tmp_path):
    path = tmp_path / "workitems.lock"
    ctx = multiprocessing.get_context("forkserver")
    ready = ctx.Event()
    release = ctx.Event()
    holder = ctx.Process(target=_hold_lock, args=(path, ready, release))
    holder.start()
    try:
        assert ready.wait(timeout=5), "the holder process never acquired the lock"

        started = time.monotonic()
        with pytest.raises(filelock.LockTimeoutError):
            with filelock.exclusive_lock(path, timeout=0.3):
                pass
        elapsed = time.monotonic() - started

        # A clean, bounded raise -- not a hang, not an unbounded retry.
        assert elapsed < 2
    finally:
        release.set()
        holder.join(timeout=5)
        assert not holder.is_alive()


def _append_under_lock(path, log_path, barrier, label, hold_seconds):
    barrier.wait()
    with filelock.exclusive_lock(path):
        with open(log_path, "a", encoding="utf-8") as handle:
            handle.write(f"start {label}\n")
        time.sleep(hold_seconds)
        with open(log_path, "a", encoding="utf-8") as handle:
            handle.write(f"end {label}\n")


def test_exclusive_lock_serializes_two_racing_processes(tmp_path):
    """Two processes racing for the same lock never run their critical
    sections concurrently -- whichever one starts first always finishes
    (releases the lock) before the other one starts.
    """
    path = tmp_path / "workitems.lock"
    log_path = tmp_path / "order.log"
    ctx = multiprocessing.get_context("forkserver")
    barrier = ctx.Barrier(2)
    procs = [
        ctx.Process(target=_append_under_lock, args=(path, log_path, barrier, "A", 0.2)),
        ctx.Process(target=_append_under_lock, args=(path, log_path, barrier, "B", 0.0)),
    ]
    for p in procs:
        p.start()
    for p in procs:
        p.join(timeout=10)
        assert not p.is_alive()

    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 4
    starts = {line.split()[1]: i for i, line in enumerate(lines) if line.startswith("start")}
    ends = {line.split()[1]: i for i, line in enumerate(lines) if line.startswith("end")}
    first, second = sorted(starts, key=lambda name: starts[name])

    assert ends[first] < starts[second]


# -- hardened sentinel open (IC-57 pentest MEDIUM-1) ------------------------


def test_exclusive_lock_refuses_a_dangling_symlink_without_creating_the_target(tmp_path):
    path = tmp_path / "workitems.lock"
    target = tmp_path / "does-not-exist"
    path.symlink_to(target)

    with pytest.raises(OSError):
        with filelock.exclusive_lock(path):
            pass

    assert not target.exists()


def test_exclusive_lock_refuses_a_symlink_to_an_existing_file(tmp_path):
    path = tmp_path / "workitems.lock"
    real = tmp_path / "real-lock"
    real.write_bytes(b"0")
    path.symlink_to(real)

    with pytest.raises(OSError):
        with filelock.exclusive_lock(path):
            pass


def test_exclusive_lock_refuses_a_directory(tmp_path):
    """Regression insurance, not proof of the `S_ISREG` check: POSIX's
    `open()` already raises `IsADirectoryError` for `O_RDWR` against a
    directory, before this function's own `stat.S_ISREG` check ever
    runs. This still guards against a future flag change (e.g. dropping
    `O_RDWR`) silently losing that protection.
    """
    path = tmp_path / "workitems.lock"
    path.mkdir()

    with pytest.raises(OSError):
        with filelock.exclusive_lock(path):
            pass


def test_exclusive_lock_still_works_on_a_regular_file_that_already_has_content(tmp_path):
    path = tmp_path / "workitems.lock"
    path.write_bytes(b"0")

    with filelock.exclusive_lock(path):
        pass
