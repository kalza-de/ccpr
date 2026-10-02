"""Multi-process concurrency tests for the `files` work-item provider.

Real OS processes (`multiprocessing`, not threads), since the bug this
guards against is a cross-process race: two separate `ccpr milestone
add`/`ccpr item add` invocations, each with their own Python
interpreter, racing an unlocked read-modify-write of the same file. A
thread-only test would not exercise that.
"""

import multiprocessing

from ccpr.engine.workitems.files import FilesWorkItemProvider


def _create_milestone_worker(project_root, name, barrier, queue):
    barrier.wait()
    provider = FilesWorkItemProvider(project_root)
    try:
        provider.create_milestone(name)
        queue.put(("ok", name))
    except Exception as exc:  # noqa: BLE001 -- reported to the parent, not swallowed
        queue.put(("error", name, repr(exc)))


def test_concurrent_create_milestone_persists_every_reported_success(tmp_path):
    """Reproduces the reported bug: N concurrent `create_milestone()`
    calls (mirroring N concurrent `ccpr milestone add` invocations)
    must never report success for a milestone that isn't actually on
    disk afterwards -- an unlocked read-modify-write of milestones.yml
    silently drops writes under contention.
    """
    n = 25
    names = [f"Sprint {i}" for i in range(n)]
    ctx = multiprocessing.get_context("forkserver")
    barrier = ctx.Barrier(n)
    queue = ctx.Queue()
    procs = [
        ctx.Process(target=_create_milestone_worker, args=(tmp_path, name, barrier, queue)) for name in names
    ]
    for p in procs:
        p.start()
    for p in procs:
        p.join(timeout=30)
        assert not p.is_alive()

    results = [queue.get_nowait() for _ in range(n)]
    errors = [r for r in results if r[0] == "error"]
    assert errors == []
    successes = {r[1] for r in results if r[0] == "ok"}
    assert successes == set(names)

    provider = FilesWorkItemProvider(tmp_path)
    persisted = {m.name for m in provider.list_milestones()}
    assert persisted == successes


def _create_item_worker(project_root, index, barrier, queue):
    barrier.wait()
    provider = FilesWorkItemProvider(project_root)
    try:
        item = provider.create_item(title=f"Item {index}", type="task", priority="low")
        queue.put(("ok", item.fields.id))
    except Exception as exc:  # noqa: BLE001 -- reported to the parent, not swallowed
        queue.put(("error", str(index), repr(exc)))


def test_concurrent_create_item_never_reports_a_lost_write(tmp_path):
    n = 20
    ctx = multiprocessing.get_context("forkserver")
    barrier = ctx.Barrier(n)
    queue = ctx.Queue()
    procs = [ctx.Process(target=_create_item_worker, args=(tmp_path, i, barrier, queue)) for i in range(n)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(timeout=30)
        assert not p.is_alive()

    results = [queue.get_nowait() for _ in range(n)]
    errors = [r for r in results if r[0] == "error"]
    assert errors == []
    reported_ids = {r[1] for r in results if r[0] == "ok"}
    assert len(reported_ids) == n

    provider = FilesWorkItemProvider(tmp_path)
    persisted_ids = {item.fields.id for item in provider.list_items()}
    assert persisted_ids == reported_ids


def _reader_worker(project_root, stop_event, error_queue):
    provider = FilesWorkItemProvider(project_root)
    while not stop_event.is_set():
        try:
            provider.list_items()
        except Exception as exc:  # noqa: BLE001 -- reported to the parent, not swallowed
            error_queue.put(repr(exc))


def test_concurrent_create_item_never_exposes_a_half_created_item_to_a_reader(tmp_path):
    """A reader (not itself covered by the write lock, by design -- see
    `ccpr.engine.workitems.files` module docstring) must never observe
    a half-created item file while a writer is mid-`create_item()`.
    """
    n = 20
    ctx = multiprocessing.get_context("forkserver")
    barrier = ctx.Barrier(n)
    queue = ctx.Queue()
    stop_event = ctx.Event()
    error_queue = ctx.Queue()

    reader = ctx.Process(target=_reader_worker, args=(tmp_path, stop_event, error_queue))
    reader.start()

    writers = [ctx.Process(target=_create_item_worker, args=(tmp_path, i, barrier, queue)) for i in range(n)]
    for p in writers:
        p.start()
    for p in writers:
        p.join(timeout=30)
        assert not p.is_alive()

    stop_event.set()
    reader.join(timeout=10)
    assert not reader.is_alive()

    results = [queue.get_nowait() for _ in range(n)]
    errors = [r for r in results if r[0] == "error"]
    assert errors == []

    reader_errors = []
    while not error_queue.empty():
        reader_errors.append(error_queue.get_nowait())
    assert reader_errors == []

    provider = FilesWorkItemProvider(tmp_path)
    assert len(provider.list_items()) == n
