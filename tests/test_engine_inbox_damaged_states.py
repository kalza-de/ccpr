"""Every damaged inbox state, run once through the shared classifier and the public
message builders, in process.

The command entry points (`ccpr inbox`, `status`, `gate`, `runs start`, the
session-start hook, `inbox ingest`) all read the same three lists from
`ccpr.engine.inbox`: the unreadable directories, the invalid files in `entries/` and
the open backlog. So each state of `tests/_inbox_entry_states.py` and each way to break
an inbox directory is asserted here against that one source, alone and next to a healthy
entry. The subprocess files `test_cli_engine_inbox_invalid.py` and
`test_cli_engine_inbox_unreadable.py` keep one representative state per entry point.
"""

import shutil

import pytest
from _engine_test_helpers import git
from _inbox_entry_states import (
    ENTRIES,
    NAME,
    NEEDS_ROOT_SKIP,
    STATE_PARAMS,
    damage,
    restore_permissions,
    state_by_id,
    valid_text,
)
from ccpr.engine import inbox
from ccpr.hooks import context

INBOX = ".ccpr-state/inbox"
INCOMING = f"{INBOX}/incoming"
REJECTED = f"{INBOX}/rejected"
HEALTHY = "cccccccccccccccc"
VALID_TARGET = "ffffffffffffffff"  # the valid entry a symlink-before-its-target state leaves open
CHECK = f"`ccpr check {ENTRIES}`"

TOGETHER = pytest.mark.parametrize("together", [False, True], ids=["alone", "next-to-a-healthy-entry"])


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    git(root, "init", "-q")  # the last-seen marker the classifier reads lives in the git directory
    yield root
    for directory in (root / INBOX, root / ENTRIES, root / INCOMING, root / REJECTED):
        if directory.is_dir():
            directory.chmod(0o755)
    restore_permissions(root / ENTRIES)


def _write_entry(project, fingerprint):
    entries = project / ENTRIES
    entries.mkdir(parents=True, exist_ok=True)
    (entries / f"{fingerprint}.md").write_text(valid_text(fingerprint), encoding="utf-8")


def _damaged(project, state, together, scratch):
    """Damage the inbox with `state`; returns the damaged path and the ids of the open entries left."""
    healthy = []
    if together:
        _write_entry(project, HEALTHY)
        healthy.append(HEALTHY)
    entries = project / ENTRIES
    entries.mkdir(parents=True, exist_ok=True)
    path = damage(entries, state, scratch)
    if state.opens:
        healthy.append(VALID_TARGET)
    return path, sorted(healthy)


def _invalid_notice(paths):
    return f"inbox: invalid entry {paths} -- see why with {CHECK}, then repair or delete it; the counts above may be too low"


# --- a damaged entry file ---------------------------------------------------------


@TOGETHER
@pytest.mark.parametrize("state", STATE_PARAMS)
def test_a_damaged_entry_is_named_by_every_reader(project, tmp_path, state, together):
    path, open_ids = _damaged(project, state, together, tmp_path)

    counts = inbox.counts(project)
    backlog_open, _, unreadable, invalid, _ = inbox.open_backlog(project)

    assert counts["invalid"] == [path]
    assert counts["open"] == len(open_ids)
    assert (sorted(backlog_open), unreadable, invalid) == (open_ids, [], [path])
    assert sorted(entry.fingerprint for entry in inbox.list_entries(project)) == open_ids
    assert inbox.invalid_notice(counts) == _invalid_notice(path)
    assert inbox.invalid_problem([path]) == f"invalid entry {path} -- see why with {CHECK}"
    assert str(project) not in inbox.invalid_notice(counts)
    assert "Errno" not in inbox.invalid_notice(counts)


@TOGETHER
@pytest.mark.parametrize("state", STATE_PARAMS)
def test_the_session_start_line_names_a_damaged_entry_after_the_counts(project, tmp_path, state, together):
    path, open_ids = _damaged(project, state, together, tmp_path)
    parts = []
    if open_ids:
        parts.append(f"Inbox: {len(open_ids)} open (0 high), {len(open_ids)} new since last time")
    parts.append(f"inbox invalid entry: {path} -- see why with {CHECK}")

    assert context.inbox_summary_line(project) == " | ".join(parts)


@pytest.mark.parametrize("state", STATE_PARAMS)
def test_deleting_a_damaged_entry_reads_clean(project, tmp_path, state):
    path, open_ids = _damaged(project, state, False, tmp_path)
    damaged = project / path
    if damaged.is_dir() and not damaged.is_symlink():
        damaged.rmdir()
    else:
        damaged.unlink()

    counts = inbox.counts(project)
    backlog_open, _, unreadable, invalid, _ = inbox.open_backlog(project)

    assert "invalid" not in counts
    assert counts["open"] == len(open_ids)
    assert (sorted(backlog_open), unreadable, invalid) == (open_ids, [], [])
    assert inbox.invalid_notice(counts) is None


@NEEDS_ROOT_SKIP
@pytest.mark.parametrize(
    "state_id",
    [
        "invalid-yaml",
        "no-frontmatter",
        "missing-field",
        "no-fingerprint",
        "fingerprint-differs-from-the-name",
        "mode-000",
    ],
)
def test_repairing_a_damaged_entry_reads_it_as_an_open_entry(project, tmp_path, state_id):
    path, _ = _damaged(project, state_by_id(state_id), False, tmp_path)
    (project / path).chmod(0o644)
    (project / path).write_text(valid_text(), encoding="utf-8")

    counts = inbox.counts(project)

    assert counts == {"open": 1, "high": 0, "new": 1, "incoming": 0}
    assert [entry.fingerprint for entry in inbox.list_entries(project)] == [NAME]


# --- what stays valid or ignored --------------------------------------------------


def test_a_healthy_inbox_has_exactly_the_four_keys(project):
    _write_entry(project, HEALTHY)

    assert inbox.counts(project) == {"open": 1, "high": 0, "new": 1, "incoming": 0}


@NEEDS_ROOT_SKIP
@pytest.mark.parametrize("mode", [0o444, 0o644])
def test_a_valid_entry_stays_valid_whatever_its_write_permission(project, mode):
    _write_entry(project, HEALTHY)
    (project / ENTRIES / f"{HEALTHY}.md").chmod(mode)

    assert inbox.counts(project) == {"open": 1, "high": 0, "new": 1, "incoming": 0}


@pytest.mark.parametrize("name", [".gitkeep", "notes.txt", f"{NAME}.md.reason"])
def test_a_name_that_is_not_an_md_file_stays_ignored(project, name):
    _write_entry(project, HEALTHY)
    (project / ENTRIES / name).write_text("not an entry", encoding="utf-8")

    assert inbox.counts(project) == {"open": 1, "high": 0, "new": 1, "incoming": 0}


@pytest.mark.parametrize("how", ["empty", "missing"])
def test_an_empty_or_missing_entries_directory_means_empty_without_a_key(project, how):
    if how == "empty":
        (project / ENTRIES).mkdir(parents=True)

    assert inbox.counts(project) == {"open": 0, "high": 0, "new": 0, "incoming": 0}


def test_a_high_entry_with_the_wrong_fingerprint_is_not_counted_high_or_new(project):
    entries = project / ENTRIES
    entries.mkdir(parents=True)
    high = valid_text("aaaaaaaaaaaaaaaa").replace("severity: low", "severity: high\nhigh_condition: data_loss")
    (entries / f"{NAME}.md").write_text(high, encoding="utf-8")

    assert inbox.counts(project) == {"open": 0, "high": 0, "new": 0, "incoming": 0, "invalid": [f"{ENTRIES}/{NAME}.md"]}


def test_several_invalid_files_are_listed_in_name_order_and_joined_by_a_comma(project):
    entries = project / ENTRIES
    entries.mkdir(parents=True)
    (entries / "bbbbbbbbbbbbbbbb.md").write_text("", encoding="utf-8")
    (entries / "aaaaaaaaaaaaaaaa.md").write_text("", encoding="utf-8")

    counts = inbox.counts(project)

    paths = [f"{ENTRIES}/aaaaaaaaaaaaaaaa.md", f"{ENTRIES}/bbbbbbbbbbbbbbbb.md"]
    assert counts["invalid"] == paths
    assert inbox.invalid_notice(counts) == _invalid_notice(", ".join(paths))


@NEEDS_ROOT_SKIP
def test_an_unreadable_entries_directory_does_not_also_list_its_files_as_invalid(project):
    entries = project / ENTRIES
    entries.mkdir(parents=True)
    (entries / f"{NAME}.md").write_text("", encoding="utf-8")
    entries.chmod(0o444)

    counts = inbox.counts(project)

    assert counts["unreadable"] == [ENTRIES]
    assert "invalid" not in counts


# --- an inbox directory that cannot be read ------------------------------------------

# (directory, how it is broken) -> the unreadable paths in the order entries, incoming.
# "chmod444": can be listed, but not searched, so the files behind it cannot be opened.
CASES = [
    pytest.param("entries", "symlink", [ENTRIES], id="entries-symlink"),
    pytest.param("entries", "file", [ENTRIES], id="entries-file"),
    pytest.param("entries", "chmod", [ENTRIES], id="entries-chmod", marks=NEEDS_ROOT_SKIP),
    pytest.param("incoming", "symlink", [INCOMING], id="incoming-symlink"),
    pytest.param("incoming", "file", [INCOMING], id="incoming-file"),
    pytest.param("incoming", "chmod", [INCOMING], id="incoming-chmod", marks=NEEDS_ROOT_SKIP),
    pytest.param("inbox", "symlink", [ENTRIES, INCOMING], id="inbox-symlink"),
    pytest.param("inbox", "chmod", [ENTRIES, INCOMING], id="inbox-chmod", marks=NEEDS_ROOT_SKIP),
    pytest.param("entries", "chmod444", [ENTRIES], id="entries-chmod444", marks=NEEDS_ROOT_SKIP),
    pytest.param("incoming", "chmod444", [INCOMING], id="incoming-chmod444", marks=NEEDS_ROOT_SKIP),
]


def _seed_inbox(project):
    _write_entry(project, HEALTHY)
    incoming = project / INCOMING
    incoming.mkdir(parents=True, exist_ok=True)
    (incoming / "pending.md").write_text("pending\n", encoding="utf-8")


def _break(project, name, how, scratch):
    target = project / INBOX if name == "inbox" else project / INBOX / name
    if how == "symlink":
        outside = scratch / "outside" / name
        outside.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(target, outside)
        target.symlink_to(outside)
    elif how == "file":
        shutil.rmtree(target)
        target.write_text("not a directory", encoding="utf-8")
    else:
        target.chmod(0o444 if how == "chmod444" else 0)


def _warning(paths):
    return f"inbox: cannot read {', '.join(paths)} -- repair it; the counts above may be too low"


@pytest.mark.parametrize("name, how, paths", CASES)
def test_an_unreadable_directory_is_named_by_every_reader(project, tmp_path, name, how, paths):
    _seed_inbox(project)
    _break(project, name, how, tmp_path)

    counts = inbox.counts(project)
    _, _, unreadable, invalid, _ = inbox.open_backlog(project)

    assert inbox.unreadable_paths(project) == paths
    assert counts["unreadable"] == paths
    assert (unreadable, invalid) == (paths, [])
    assert inbox.unreadable_notice(counts) == _warning(paths)
    assert str(project) not in inbox.unreadable_notice(counts)
    assert "Errno" not in inbox.unreadable_notice(counts)
    assert f"inbox unavailable: cannot read {', '.join(paths)} -- repair it" in context.inbox_summary_line(project)


@pytest.mark.parametrize("name, how, paths", CASES)
def test_ingest_refuses_an_unreadable_directory_naming_it_before_it_writes(project, tmp_path, name, how, paths):
    _seed_inbox(project)
    _break(project, name, how, tmp_path)
    named = [*paths, REJECTED] if name == "inbox" else paths  # a broken inbox also makes rejected/ unusable

    with pytest.raises(inbox.InboxUnreadableError) as raised:
        inbox.ingest(project)

    assert str(raised.value) == f"cannot read {', '.join(named)} -- repair it; nothing was ingested"
    if name == "entries":
        assert (project / INCOMING / "pending.md").exists()
        assert not (project / REJECTED / "pending.md").exists()


def test_an_incoming_directory_that_dangles_is_named_by_ingest(project, tmp_path):
    _write_entry(project, HEALTHY)
    (project / INCOMING).symlink_to(tmp_path / "nowhere")

    with pytest.raises(inbox.InboxUnreadableError) as raised:
        inbox.ingest(project)

    assert str(raised.value) == f"cannot read {INCOMING} -- repair it; nothing was ingested"


def test_a_missing_inbox_means_empty_without_a_key(project):
    assert inbox.counts(project) == {"open": 0, "high": 0, "new": 0, "incoming": 0}
    assert inbox.unreadable_paths(project) == []
    assert inbox.open_backlog(project)[2] == []


def test_a_missing_incoming_alone_means_empty_without_a_key(project):
    _write_entry(project, HEALTHY)

    assert inbox.counts(project) == {"open": 1, "high": 0, "new": 1, "incoming": 0}
    assert inbox.unreadable_paths(project) == []


@NEEDS_ROOT_SKIP
@pytest.mark.parametrize("name", ["entries", "incoming"])
@pytest.mark.parametrize("mode", [0o555, 0o755])
def test_a_directory_with_read_and_search_permission_stays_readable(project, name, mode):
    _seed_inbox(project)
    (project / INBOX / name).chmod(mode)

    counts = inbox.counts(project)

    assert "unreadable" not in counts
    assert counts["open" if name == "entries" else "incoming"] == 1
