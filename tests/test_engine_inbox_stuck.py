"""`incoming/` files that `ingest` can never consume are told apart from files
that wait for it: read-only, by `os.lstat` and a read-only open, nothing moved.
"""

import os
import stat

import pytest

from ccpr.engine import inbox

from _engine_test_helpers import commit_all, init_repo

NEEDS_ROOT_SKIP = pytest.mark.skipif(os.geteuid() == 0, reason="root can open a chmod 000 file")


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    (root / inbox.INCOMING_SUBDIR).mkdir(parents=True)
    return root


def _incoming(project):
    return project / inbox.INCOMING_SUBDIR


def _regular(project, name="x.md", mode=0o644):
    path = _incoming(project) / name
    path.write_text("text\n", encoding="utf-8")
    path.chmod(mode)
    return path


def _stuck_state(project):
    counts = inbox.counts(project)
    return counts["incoming"], counts.get("stuck", [])


def test_a_readable_regular_file_waits_and_a_healthy_inbox_has_no_stuck_key(project):
    _regular(project)

    assert inbox.counts(project)["incoming"] == 1
    assert "stuck" not in inbox.counts(project)


def test_a_directory_named_md_is_stuck_as_not_a_regular_file(project):
    (_incoming(project) / "x.md").mkdir()

    assert _stuck_state(project) == (0, ["incoming/x.md (not a regular file)"])


def test_a_symlink_to_a_regular_file_is_stuck_as_a_symlink(project, tmp_path):
    target = tmp_path / "outside.md"
    target.write_text("text\n", encoding="utf-8")
    (_incoming(project) / "x.md").symlink_to(target)

    assert _stuck_state(project) == (0, ["incoming/x.md (a symlink)"])


def test_a_dangling_symlink_is_stuck_as_a_symlink(project, tmp_path):
    (_incoming(project) / "x.md").symlink_to(tmp_path / "missing.md")

    assert _stuck_state(project) == (0, ["incoming/x.md (a symlink)"])


def test_a_fifo_is_stuck_as_not_a_regular_file(project):
    os.mkfifo(_incoming(project) / "x.md")

    assert _stuck_state(project) == (0, ["incoming/x.md (not a regular file)"])


@NEEDS_ROOT_SKIP
@pytest.mark.parametrize("mode", [0o000, 0o200])
def test_a_file_that_cannot_be_opened_for_reading_is_stuck(project, mode):
    _regular(project, mode=mode)

    assert _stuck_state(project) == (0, ["incoming/x.md (cannot be read)"])


def test_a_read_only_file_mode_444_still_waits(project):
    _regular(project, mode=0o444)

    assert _stuck_state(project) == (1, [])


def test_names_without_the_md_suffix_are_neither_waiting_nor_stuck(project):
    (_incoming(project) / "notes.txt").mkdir()

    assert _stuck_state(project) == (0, [])


def test_one_waiting_and_one_stuck_file_are_counted_apart(project):
    _regular(project, "a.md")
    (_incoming(project) / "b.md").mkdir()

    assert _stuck_state(project) == (1, ["incoming/b.md (not a regular file)"])


def test_open_backlog_returns_the_stuck_files_as_its_fifth_value(project):
    (_incoming(project) / "x.md").mkdir()

    assert inbox.open_backlog(project) == ([], 0, [], [], ["incoming/x.md (not a regular file)"])


def test_classifying_moves_and_changes_nothing(project):
    directory = _incoming(project) / "x.md"
    directory.mkdir()
    before = os.lstat(directory)

    inbox.counts(project)

    assert stat.S_ISDIR(os.lstat(directory).st_mode)
    assert os.lstat(directory).st_mtime_ns == before.st_mtime_ns


# --- the shared message ----------------------------------------------------


def test_incoming_message_joins_the_waiting_line_and_the_stuck_part(project):
    message = inbox.incoming_message("1 waiting", ["incoming/b.md (a symlink)"])

    assert message == (
        "1 waiting; 1 stuck in incoming/: incoming/b.md (a symlink) "
        "-- repair or remove it by hand -- ingest cannot read it"
    )


def test_incoming_message_for_two_stuck_files_says_them(project):
    message = inbox.incoming_message(None, ["incoming/a.md (a symlink)", "incoming/b.md (cannot be read)"])

    assert message == (
        "2 stuck in incoming/: incoming/a.md (a symlink), incoming/b.md (cannot be read) "
        "-- repair or remove them by hand -- ingest cannot read them"
    )


def test_incoming_message_is_none_when_nothing_waits_and_nothing_is_stuck(project):
    assert inbox.incoming_message(None, []) is None


@NEEDS_ROOT_SKIP
def test_files_in_an_unsearchable_incoming_directory_count_as_waiting_and_none_is_stuck(project):
    _regular(project)
    directory = _incoming(project)
    directory.chmod(0o444)
    try:
        counts = inbox.counts(project)
    finally:
        directory.chmod(0o755)

    assert counts["incoming"] == 1
    assert "stuck" not in counts
    assert counts["unreadable"] == [inbox.INCOMING_SUBDIR.as_posix()]
