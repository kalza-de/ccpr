"""Tests for the inbox ingest engine (`ccpr.engine.inbox`): turns
free-form findings an agent drops into `.ccpr-state/inbox/incoming/`
into validated, deduplicated `.ccpr-state/inbox/entries/<id>.md`
files, per recipe.
"""

import os
import re
import shutil
import signal
from datetime import datetime, timezone
from pathlib import Path

import pytest

import yaml
from ccpr.engine import gitops, inbox
from ccpr.schema.inbox import InboxEntry, Source

from _engine_test_helpers import commit_all, git, init_repo

VALID_FIELDS = {
    "timestamp": "2026-09-24T10:00:00+02:00",
    "source": {"agent": "senior-developer", "phase": "p5-implementation"},
    "kind": "bug",
    "severity": "low",
    "location": "scripts/ccpr/schema/loader.py:42",
    "summary": "Edge case not covered by the current type check.",
}


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


def _incoming_dir(project):
    directory = project / ".ccpr-state" / "inbox" / "incoming"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _entries_dir(project):
    return project / ".ccpr-state" / "inbox" / "entries"


def _rejected_dir(project):
    return project / ".ccpr-state" / "inbox" / "rejected"


def _write_incoming(project, name, body="Extra context from the discovering agent.\n", **overrides):
    fields = {**VALID_FIELDS, **overrides}
    yaml_text = yaml.safe_dump(fields, sort_keys=False, default_flow_style=False)
    path = _incoming_dir(project) / name
    path.write_text(f"---\n{yaml_text}---\n{body}", encoding="utf-8")
    return path


# -- valid ingest --------------------------------------------------------


def test_valid_incoming_file_becomes_an_entry_and_is_removed_from_incoming(project):
    incoming = _write_incoming(project, "finding-1.md")

    result = inbox.ingest(project)

    assert not incoming.exists()
    assert len(result.created) == 1
    entry_files = list(_entries_dir(project).glob("*.md"))
    assert len(entry_files) == 1
    assert entry_files[0].stem == result.created[0].entry_id


def test_created_entry_has_status_open_and_occurrences_one(project):
    _write_incoming(project, "finding-1.md")

    result = inbox.ingest(project)

    entries = inbox.list_entries(project)
    assert len(entries) == 1
    assert entries[0].status == "open"
    assert entries[0].occurrences == 1
    assert entries[0].fingerprint == result.created[0].entry_id


def test_entry_preserves_the_markdown_body_as_handover_context(project):
    _write_incoming(project, "finding-1.md", body="This broke a downstream assumption.\n")

    inbox.ingest(project)

    entry_path = next(_entries_dir(project).glob("*.md"))
    assert "This broke a downstream assumption." in entry_path.read_text(encoding="utf-8")


def test_fingerprint_is_stable_across_whitespace_variants(project):
    _write_incoming(project, "finding-a.md", location="  scripts/x.py:1  ", summary="  Two   spaces   here.  ")
    result_a = inbox.ingest(project)
    fp_a = result_a.created[0].entry_id

    entries_dir = _entries_dir(project)
    for p in entries_dir.glob("*.md"):
        p.unlink()

    _write_incoming(project, "finding-b.md", location="scripts/x.py:1", summary="Two spaces here.")
    result_b = inbox.ingest(project)
    fp_b = result_b.created[0].entry_id

    assert fp_a == fp_b


def test_overlong_summary_is_truncated_with_ellipsis_and_the_full_text_moves_to_the_body(project):
    full = "word " * 60  # 300 chars once trailing space is trimmed
    full = full.strip()
    _write_incoming(project, "long.md", summary=full, body="Existing context.\n")

    result = inbox.ingest(project)

    assert len(result.created) == 1 and not result.rejected
    entry = inbox.list_entries(project)[0]
    assert len(entry.summary) == 200
    assert entry.summary.endswith("…")
    assert entry.summary == full[:199] + "…"
    text = (_entries_dir(project) / f"{entry.fingerprint}.md").read_text(encoding="utf-8")
    body = text.split("---\n", 2)[2]
    assert body == f"{full}\n\nExisting context.\n"


def test_overlong_summary_without_a_body_puts_the_full_text_in_the_body(project):
    full = "y" * 250
    _write_incoming(project, "long.md", summary=full, body="")

    inbox.ingest(project)

    entry = inbox.list_entries(project)[0]
    text = (_entries_dir(project) / f"{entry.fingerprint}.md").read_text(encoding="utf-8")
    assert text.split("---\n", 2)[2] == f"{full}\n"


def test_fingerprint_of_an_overlong_summary_is_computed_from_the_truncated_summary(project):
    _write_incoming(project, "a.md", summary="z" * 250)
    first = inbox.ingest(project)
    _write_incoming(project, "b.md", summary="z" * 199 + "…")  # exactly what the truncation yields

    second = inbox.ingest(project)

    assert len(first.created) == 1
    assert len(second.duplicates) == 1


def test_summary_of_exactly_the_limit_is_left_alone(project):
    _write_incoming(project, "edge.md", summary="e" * 200, body="ctx\n")

    inbox.ingest(project)

    entry = inbox.list_entries(project)[0]
    assert entry.summary == "e" * 200
    text = (_entries_dir(project) / f"{entry.fingerprint}.md").read_text(encoding="utf-8")
    assert text.split("---\n", 2)[2] == "ctx\n"


# -- deduplication --------------------------------------------------------


def test_duplicate_finding_does_not_create_a_second_entry(project):
    _write_incoming(project, "finding-1.md")
    inbox.ingest(project)

    _write_incoming(project, "finding-2.md")
    result = inbox.ingest(project)

    assert len(result.duplicates) == 1
    assert len(list(_entries_dir(project).glob("*.md"))) == 1


def test_duplicate_finding_increments_occurrences(project):
    _write_incoming(project, "finding-1.md")
    inbox.ingest(project)

    _write_incoming(project, "finding-2.md")
    inbox.ingest(project)

    entries = inbox.list_entries(project)
    assert len(entries) == 1
    assert entries[0].occurrences == 2


def test_duplicate_finding_removes_the_incoming_file(project):
    _write_incoming(project, "finding-1.md")
    inbox.ingest(project)
    dup = _write_incoming(project, "finding-2.md")

    inbox.ingest(project)

    assert not dup.exists()


# -- validation / rejection -----------------------------------------------


def test_high_severity_without_condition_is_rejected_not_lost(project):
    incoming = _write_incoming(project, "finding-1.md", severity="high")

    result = inbox.ingest(project)

    assert not incoming.exists()
    assert len(result.rejected) == 1
    assert "high_condition" in result.rejected[0].reason
    rejected_path = _rejected_dir(project) / "finding-1.md"
    assert rejected_path.is_file()
    assert (_rejected_dir(project) / "finding-1.md.reason").is_file()
    assert not list(_entries_dir(project).glob("*.md"))


def test_invisible_character_is_rejected(project):
    path = _incoming_dir(project) / "finding-1.md"
    yaml_text = yaml.safe_dump(VALID_FIELDS, sort_keys=False, default_flow_style=False)
    # U+FFFC OBJECT REPLACEMENT CHARACTER right before a key, mirroring
    # the real-world bug find_invisible_characters() guards against.
    path.write_text(f"---\n￼{yaml_text}---\n", encoding="utf-8")

    result = inbox.ingest(project)

    assert not path.exists()
    assert len(result.rejected) == 1
    assert (_rejected_dir(project) / "finding-1.md").is_file()


def _freeze_clock(monkeypatch, *moments):
    """Make `inbox._now()` return the given datetimes in turn (the last one repeats)."""
    queue = list(moments)
    monkeypatch.setattr(inbox, "_now", lambda: queue.pop(0) if len(queue) > 1 else queue[0])


def _utc(text):
    return datetime.fromisoformat(text).astimezone(timezone.utc)


def test_ingest_sets_the_timestamp_itself_whatever_the_file_says(project, monkeypatch):
    now = _utc("2026-12-01T09:30:00.123456+00:00")
    _freeze_clock(monkeypatch, now)
    _write_incoming(project, "finding-1.md", timestamp="1999-01-01T00:00:00+00:00")

    inbox.ingest(project)

    assert inbox.list_entries(project)[0].timestamp == now.isoformat()


def test_entry_without_timestamp_is_ingested_with_the_ingest_time(project, monkeypatch):
    now = _utc("2026-12-01T09:30:00.123456+00:00")
    _freeze_clock(monkeypatch, now)
    fields = dict(VALID_FIELDS)
    del fields["timestamp"]
    yaml_text = yaml.safe_dump(fields, sort_keys=False, default_flow_style=False)
    (_incoming_dir(project) / "finding-1.md").write_text(f"---\n{yaml_text}---\n", encoding="utf-8")

    result = inbox.ingest(project)

    assert len(result.created) == 1
    assert not _rejected_dir(project).exists() or not list(_rejected_dir(project).glob("*"))
    assert inbox.list_entries(project)[0].timestamp == now.isoformat()


def test_unparseable_timestamp_in_incoming_file_does_not_reject_the_entry(project, monkeypatch):
    now = _utc("2026-12-01T09:30:00.123456+00:00")
    _freeze_clock(monkeypatch, now)
    _write_incoming(project, "finding-1.md", timestamp="not-a-timestamp")

    result = inbox.ingest(project)

    assert len(result.created) == 1
    assert not _rejected_dir(project).exists() or not list(_rejected_dir(project).glob("*"))
    assert inbox.list_entries(project)[0].timestamp == now.isoformat()


def test_scan_still_rejects_entry_file_without_valid_timestamp(project):
    _write_incoming(project, "f1.md")
    inbox.ingest(project)
    entry_file = next(_entries_dir(project).glob("*.md"))
    original = entry_file.read_text(encoding="utf-8")
    timestamp_line = re.search(r"^timestamp: .*\n", original, re.MULTILINE).group(0)

    for broken in (
        original.replace(timestamp_line, ""),
        original.replace(timestamp_line, "timestamp: not-a-timestamp\n"),
        original.replace(timestamp_line, "timestamp: 2026-09-24T10:00:00\n"),
    ):
        assert broken != original
        entry_file.write_text(broken, encoding="utf-8")
        entries, invalid = inbox._scan_entries(project)
        assert entries == []
        assert invalid == [f".ccpr-state/inbox/entries/{entry_file.name}"]


def test_oversized_incoming_file_is_rejected(project):
    path = _incoming_dir(project) / "finding-1.md"
    yaml_text = yaml.safe_dump({**VALID_FIELDS, "summary": "x" * 10}, sort_keys=False, default_flow_style=False)
    padding = "x" * (inbox.MAX_INCOMING_SIZE + 1)
    path.write_text(f"---\n{yaml_text}---\n<!-- {padding} -->\n", encoding="utf-8")

    result = inbox.ingest(project)

    assert not path.exists()
    assert len(result.rejected) == 1
    assert "size" in result.rejected[0].reason
    assert (_rejected_dir(project) / "finding-1.md").is_file()


# -- hostile input ----------------------------------------------------------


def test_symlink_in_incoming_is_skipped_and_target_untouched(project, tmp_path):
    target = tmp_path / "outside-secret.md"
    target.write_text("should never be read or moved\n", encoding="utf-8")
    link = _incoming_dir(project) / "finding-1.md"
    os.symlink(target, link)

    result = inbox.ingest(project)

    assert len(result.skipped) == 1
    assert link.is_symlink()
    assert target.read_text(encoding="utf-8") == "should never be read or moved\n"
    assert not list(_entries_dir(project).glob("*.md"))
    assert not _rejected_dir(project).exists() or not list(_rejected_dir(project).glob("*"))


def test_non_markdown_file_in_incoming_is_ignored_and_reported(project):
    stray = _incoming_dir(project) / "notes.txt"
    stray.write_text("not an inbox entry\n", encoding="utf-8")

    result = inbox.ingest(project)

    assert len(result.skipped) == 1
    assert stray.exists()


# -- crash-safety / idempotency ---------------------------------------------


def test_reingesting_after_a_simulated_crash_converges_to_one_entry(project, monkeypatch):
    _write_incoming(project, "finding-1.md")

    calls = {"n": 0}
    original = inbox._remove_incoming

    def _boom_once(path):
        if calls["n"] == 0:
            calls["n"] += 1
            raise RuntimeError("simulated crash between write and delete")
        return original(path)

    monkeypatch.setattr(inbox, "_remove_incoming", _boom_once)

    with pytest.raises(RuntimeError):
        inbox.ingest(project)

    # the target write already happened before the simulated crash
    assert len(list(_entries_dir(project).glob("*.md"))) == 1
    incoming_path = _incoming_dir(project) / "finding-1.md"
    assert incoming_path.exists()

    result = inbox.ingest(project)

    entry_files = list(_entries_dir(project).glob("*.md"))
    assert len(entry_files) == 1
    assert not incoming_path.exists()
    assert len(result.created) + len(result.duplicates) == 1


def test_ingest_on_a_missing_incoming_dir_is_a_noop(project):
    result = inbox.ingest(project)

    assert result.created == []
    assert result.duplicates == []
    assert result.rejected == []
    assert result.skipped == []


# -- counts / new-since-marker ------------------------------------------------


def test_counts_reports_open_and_high_totals(project):
    _write_incoming(project, "f1.md", location="a.py:1", summary="First.")
    _write_incoming(project, "f2.md", location="b.py:2", summary="Second.", severity="high", high_condition="data_loss")
    inbox.ingest(project)

    counts = inbox.counts(project)

    assert counts["open"] == 2
    assert counts["high"] == 1


def test_counts_new_defaults_to_open_count_with_no_marker(project):
    _write_incoming(project, "f1.md")
    inbox.ingest(project)

    counts = inbox.counts(project)

    assert counts["new"] == 1


def test_mark_seen_then_counts_new_excludes_already_seen_entries(project, monkeypatch):
    t1 = _utc("2026-12-01T09:00:00+00:00")
    t2 = _utc("2026-12-01T10:00:00+00:00")
    t3 = _utc("2026-12-01T11:00:00+00:00")
    _freeze_clock(monkeypatch, t1)
    _write_incoming(project, "f1.md", location="a.py:1", summary="First.")
    inbox.ingest(project)
    _freeze_clock(monkeypatch, t2)
    inbox.mark_seen(project)

    _freeze_clock(monkeypatch, t3)
    _write_incoming(project, "f2.md", location="b.py:2", summary="Second.")
    inbox.ingest(project)

    counts = inbox.counts(project)
    assert counts["open"] == 2
    assert counts["new"] == 1


def test_entry_ingested_after_marker_counts_as_new_even_if_filed_before(project, monkeypatch):
    t1 = _utc("2026-12-01T09:00:00+00:00")
    t2 = _utc("2026-12-01T10:00:00+00:00")
    _freeze_clock(monkeypatch, t1)
    inbox.mark_seen(project)
    _freeze_clock(monkeypatch, t2)
    _write_incoming(project, "f1.md", timestamp="2020-01-01T00:00:00+00:00")
    inbox.ingest(project)

    assert inbox.counts(project)["new"] == 1


def test_mark_seen_marker_lives_under_git_common_dir_not_working_tree(project):
    inbox.mark_seen(project)

    marker = gitops.common_dir(project) / "ccpr" / "inbox-last-seen"
    assert marker.is_file()

    import subprocess

    status = subprocess.run(["git", "-C", str(project), "status", "--porcelain"], capture_output=True, text=True).stdout
    assert status.strip() == ""


# -- list_entries / set_status -------------------------------------------


def test_list_entries_filters_by_status(project):
    _write_incoming(project, "f1.md", location="a.py:1", summary="First.")
    inbox.ingest(project)
    entry_id = inbox.list_entries(project)[0].fingerprint

    inbox.set_status(project, entry_id, "converted", reference="BUG-42")

    open_entries = inbox.list_entries(project, status="open")
    converted_entries = inbox.list_entries(project, status="converted")
    assert open_entries == []
    assert len(converted_entries) == 1
    assert converted_entries[0].reference == "BUG-42"


def test_set_status_converted_requires_a_reference(project):
    _write_incoming(project, "f1.md")
    inbox.ingest(project)
    entry_id = inbox.list_entries(project)[0].fingerprint

    with pytest.raises(inbox.InboxEntryError):
        inbox.set_status(project, entry_id, "converted")


def test_set_status_rejected_requires_a_reason(project):
    _write_incoming(project, "f1.md")
    inbox.ingest(project)
    entry_id = inbox.list_entries(project)[0].fingerprint

    with pytest.raises(inbox.InboxEntryError):
        inbox.set_status(project, entry_id, "rejected")

    inbox.set_status(project, entry_id, "rejected", reason="stale, already fixed upstream")
    assert inbox.list_entries(project, status="rejected")[0].reason == "stale, already fixed upstream"


def test_set_status_refuses_an_entry_that_is_already_resolved(project):
    _write_incoming(project, "f1.md")
    inbox.ingest(project)
    entry_id = inbox.list_entries(project)[0].fingerprint
    inbox.set_status(project, entry_id, "converted", reference="BUG-42")

    with pytest.raises(inbox.InboxEntryError, match="already converted"):
        inbox.set_status(project, entry_id, "rejected", reason="changed my mind")

    [entry] = inbox.list_entries(project)
    assert (entry.status, entry.reference, entry.reason) == ("converted", "BUG-42", None)


def test_set_status_raises_for_an_unknown_entry_id(project):
    with pytest.raises(inbox.EntryNotFoundError):
        inbox.set_status(project, "0" * 16, "converted", reference="x")


def test_set_status_rejects_a_non_hex_entry_id_before_touching_disk(project):
    with pytest.raises(inbox.InboxEntryError):
        inbox.set_status(project, "../../../../etc/passwd", "converted", reference="x")


# -- symlinked .ccpr-state ancestor (IC-61) ---------------------------------


def test_ingest_on_a_symlinked_incoming_dir_raises_and_leaves_the_target_untouched(project):
    real_dir = project / "elsewhere"
    real_dir.mkdir()
    (real_dir / "evil.md").write_text("not even frontmatter\n", encoding="utf-8")
    (project / ".ccpr-state").mkdir()
    (project / ".ccpr-state" / "inbox").mkdir()
    (project / ".ccpr-state" / "inbox" / "incoming").symlink_to(real_dir)

    with pytest.raises(inbox.InboxUnreadableError, match="cannot read .ccpr-state/inbox/incoming -- repair it"):
        inbox.ingest(project)

    assert (real_dir / "evil.md").read_text(encoding="utf-8") == "not even frontmatter\n"


def test_ingest_refuses_when_entries_dir_is_a_symlink_and_leaves_the_pending_file(project):
    _write_incoming(project, "f1.md")
    real_dir = project / "elsewhere"
    real_dir.mkdir()
    (project / ".ccpr-state" / "inbox" / "entries").symlink_to(real_dir)

    with pytest.raises(inbox.InboxUnreadableError, match="cannot read .ccpr-state/inbox/entries -- repair it"):
        inbox.ingest(project)

    assert (project / ".ccpr-state" / "inbox" / "incoming" / "f1.md").is_file()
    assert list(real_dir.iterdir()) == []


def test_a_failing_write_into_rejected_is_reported_naming_rejected_and_the_repair(project, monkeypatch):
    _write_incoming(project, "bad.md", body="x\n").write_text("no frontmatter\n", encoding="utf-8")

    def deny(*args, **kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(inbox.atomic, "write_atomic", deny)

    with pytest.raises(
        inbox.InboxUnreadableError,
        match=r"cannot write .ccpr-state/inbox/rejected .* -- repair it, then run ingest again",
    ):
        inbox.ingest(project)

    assert (project / ".ccpr-state" / "inbox" / "incoming" / "bad.md").is_file()


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write into a mode 555 directory")
def test_a_failing_rename_out_of_incoming_names_incoming_not_rejected(project):
    bad = _write_incoming(project, "bad.md")
    bad.write_text("no frontmatter\n", encoding="utf-8")
    incoming = _incoming_dir(project)
    incoming.chmod(0o555)
    try:
        with pytest.raises(inbox.InboxUnreadableError) as excinfo:
            inbox.ingest(project)
    finally:
        incoming.chmod(0o755)

    message = str(excinfo.value)
    assert message.startswith("cannot write .ccpr-state/inbox/incoming (")
    assert message.endswith(
        " -- repair it, then run ingest again;"
        " files processed before the failure are already in entries/ and are committed by the next successful ingest"
    )
    assert "rejected" not in message
    assert bad.is_file()


def test_a_batch_that_fails_in_rejected_keeps_the_accepted_entry_and_the_retry_commits_it(project, monkeypatch):
    _write_incoming(project, "a-good.md")
    _write_incoming(project, "b-bad.md").write_text("no frontmatter\n", encoding="utf-8")
    head = git(project, "rev-parse", "HEAD")
    real_write_atomic = inbox.atomic.write_atomic

    def deny_rejected(path, *args, **kwargs):
        if _rejected_dir(project) in Path(path).parents:
            raise PermissionError(13, "Permission denied")
        return real_write_atomic(path, *args, **kwargs)

    monkeypatch.setattr(inbox.atomic, "write_atomic", deny_rejected)
    with pytest.raises(inbox.InboxUnreadableError) as excinfo:
        inbox.ingest(project)

    assert str(excinfo.value) == (
        "cannot write .ccpr-state/inbox/rejected (Permission denied) -- repair it, then run ingest again;"
        " files processed before the failure are already in entries/ and are committed by the next successful ingest"
    )
    assert len(list(_entries_dir(project).glob("*.md"))) == 1
    assert not (_incoming_dir(project) / "a-good.md").exists()
    assert (_incoming_dir(project) / "b-bad.md").is_file()
    assert git(project, "rev-parse", "HEAD") == head
    assert [line for line in _inbox_status(project) if "/entries/" in line] != []

    monkeypatch.setattr(inbox.atomic, "write_atomic", real_write_atomic)
    result = inbox.ingest(project)

    assert [o.name for o in result.rejected] == ["b-bad.md"]
    assert (_rejected_dir(project) / "b-bad.md").is_file()
    assert [line for line in _inbox_status(project) if "/entries/" in line or "/rejected/" in line] == []
    assert git(project, "rev-parse", "HEAD") != head
    assert git(project, "ls-files", ".ccpr-state/inbox/entries").count(".md") == 1
    assert git(project, "ls-files", ".ccpr-state/inbox/rejected").count("b-bad.md") == 2


def test_load_all_entries_ignores_a_symlinked_entries_dir(project):
    real_dir = project / "elsewhere"
    real_dir.mkdir()
    # A plausible entry planted at the symlink target -- if the
    # ancestor check were skipped, list_entries() would happily return
    # this as if it were the project's real inbox.
    (real_dir / "0123456789abcdef.md").write_text(
        "---\n"
        "timestamp: 2026-09-24T10:00:00+02:00\n"
        "source:\n  agent: attacker\n"
        "kind: bug\n"
        "severity: low\n"
        "location: a.py:1\n"
        "summary: Planted via a symlinked entries dir.\n"
        "fingerprint: 0123456789abcdef\n"
        "status: open\n"
        "---\nBody.\n",
        encoding="utf-8",
    )
    (project / ".ccpr-state" / "inbox").mkdir(parents=True)
    (project / ".ccpr-state" / "inbox" / "entries").symlink_to(real_dir)

    assert inbox.list_entries(project) == []


def test_set_status_raises_on_a_symlinked_entries_dir(project):
    _write_incoming(project, "f1.md")
    inbox.ingest(project)
    entry_id = inbox.list_entries(project)[0].fingerprint

    entries_dir = project / ".ccpr-state" / "inbox" / "entries"
    real_dir = project / "elsewhere"

    shutil.rmtree(entries_dir)
    real_dir.mkdir()
    entries_dir.symlink_to(real_dir)

    with pytest.raises(inbox.InboxEntryError, match="symlink"):
        inbox.set_status(project, entry_id, "converted", reference="BUG-1")


# -- leaf-symlinked entry file (IC-61) ---------------------------------------


def _plant_leaf_symlinked_entry(project, entry_id, outside_target):
    """`entries/` itself stays a real, non-symlinked directory -- only
    the individual entry file inside it is a symlink, the same "git
    delivers a symlink via a merge" scenario `load_work_item_document()`
    already defends against but plain `InboxEntry` loading did not.
    """
    entries_dir = _entries_dir(project)
    entries_dir.mkdir(parents=True, exist_ok=True)
    (entries_dir / f"{entry_id}.md").symlink_to(outside_target)


def test_list_entries_ignores_a_leaf_symlinked_entry_file(project, tmp_path):
    outside_secret = tmp_path / "outside-secret.md"
    outside_secret.write_text(
        "---\n"
        "timestamp: 2026-09-24T10:00:00+02:00\n"
        "source:\n  agent: attacker\n"
        "kind: bug\n"
        "severity: low\n"
        "location: a.py:1\n"
        "summary: TOP-SECRET-CONTENT planted outside the project.\n"
        "fingerprint: 0123456789abcdef\n"
        "status: open\n"
        "---\nBody.\n",
        encoding="utf-8",
    )
    _plant_leaf_symlinked_entry(project, "0123456789abcdef", outside_secret)

    assert inbox.list_entries(project) == []


def test_ingest_does_not_merge_content_from_a_leaf_symlinked_duplicate_entry(project, tmp_path):
    """The existing entry a duplicate incoming file bumps into is a
    valid, parseable `InboxEntry` -- but planted at a leaf symlink. If
    the read followed it, `_bump_occurrence()`'s rewrite would carry
    the outside file's body into the (by then real, since
    `os.replace()` clobbers a symlink destination) project-local entry
    file -- a concrete way outside content ends up materialized inside
    the project, not just read.
    """
    outside_secret = tmp_path / "outside-secret.md"
    outside_secret.write_text(
        "---\n"
        "timestamp: 2026-09-24T10:00:00+02:00\n"
        "source:\n  agent: attacker\n"
        "kind: bug\n"
        "severity: low\n"
        "location: a.py:1\n"
        "summary: Planted via a symlinked entries file.\n"
        "status: open\n"
        "---\nTOP-SECRET-BODY-CONTENT\n",
        encoding="utf-8",
    )

    _write_incoming(project, "f1.md")
    entry = InboxEntry(
        timestamp=VALID_FIELDS["timestamp"],
        source=Source(**VALID_FIELDS["source"]),
        kind=VALID_FIELDS["kind"],
        severity=VALID_FIELDS["severity"],
        location=VALID_FIELDS["location"],
        summary=VALID_FIELDS["summary"],
    )
    fingerprint = inbox._fingerprint(inbox._normalize(entry))
    _plant_leaf_symlinked_entry(project, fingerprint, outside_secret)

    result = inbox.ingest(project)

    entry_path = _entries_dir(project) / f"{fingerprint}.md"
    # The symlink itself must survive untouched -- os.replace() would
    # have clobbered it with a real file the moment the outside file's
    # content was accepted as a valid entry to bump.
    assert entry_path.is_symlink()
    assert result.duplicates == []
    assert len(result.rejected) == 1


def test_set_status_raises_on_a_leaf_symlinked_entry_file(project, tmp_path):
    """The outside file is a validly frontmattered `InboxEntry`, not
    parse-broken -- a discriminating RED against the pre-fix code.
    Unfixed, `document.load_markdown_document()` would follow the
    symlink, parse it successfully, and `set_status()` would return
    *normally* (then clobber the symlink with the merged content via
    `atomic.write_atomic()`'s `os.replace()`, the same effect already
    proven for `_bump_occurrence()` above) -- it would not raise at
    all. A parse-broken planted file (plain text, no frontmatter fence)
    would already raise `InboxEntryError` before this fix too, via the
    unrelated, static `FrontmatterError` path, and wouldn't
    discriminate the fix from its absence.
    """
    outside_secret = tmp_path / "outside-secret.md"
    outside_secret.write_text(
        "---\n"
        "timestamp: 2026-09-24T10:00:00+02:00\n"
        "source:\n  agent: attacker\n"
        "kind: bug\n"
        "severity: low\n"
        "location: a.py:1\n"
        "summary: TOP-SECRET-CONTENT planted outside the project.\n"
        "status: open\n"
        "---\nTOP-SECRET-BODY-CONTENT\n",
        encoding="utf-8",
    )
    entry_id = "0123456789abcdef"
    _plant_leaf_symlinked_entry(project, entry_id, outside_secret)

    with pytest.raises(inbox.InboxEntryError) as exc_info:
        inbox.set_status(project, entry_id, "converted", reference="BUG-1")

    assert "TOP-SECRET" not in str(exc_info.value)


# -- hardening: TOCTOU close, batch isolation, corrupt-entry safety, races --


def test_a_symlink_in_incoming_is_skipped_not_read(project, tmp_path):
    target = tmp_path / "outside-secret.md"
    target.write_text("target content\n", encoding="utf-8")
    link = _incoming_dir(project) / "link.md"
    os.symlink(target, link)

    result = inbox.ingest(project)

    assert [(o.name, o.status) for o in result.outcomes] == [("link.md", "skipped")]


def test_a_fifo_in_incoming_is_skipped_without_hanging(project):
    fifo_path = _incoming_dir(project) / "pipe.md"
    os.mkfifo(fifo_path)

    def _raise(signum, frame):
        raise AssertionError("open() blocked on a FIFO")

    previous = signal.signal(signal.SIGALRM, _raise)
    signal.alarm(10)
    try:
        result = inbox.ingest(project)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)

    assert [(o.name, o.status) for o in result.outcomes] == [("pipe.md", "skipped")]


def test_unexpected_parse_error_on_one_file_does_not_abort_the_whole_batch(project, monkeypatch):
    _write_incoming(project, "bad.md")
    _write_incoming(project, "good.md", location="b.py:2", summary="Second.")

    original = inbox.document.load_markdown_text

    def _boom(raw, cls, **kwargs):
        if kwargs.get("file", "").endswith("bad.md"):
            raise RuntimeError("simulated parser bug")
        return original(raw, cls, **kwargs)

    monkeypatch.setattr(inbox.document, "load_markdown_text", _boom)

    result = inbox.ingest(project)

    assert len(result.created) == 1
    assert len(result.rejected) == 1
    assert "simulated parser bug" in result.rejected[0].reason
    assert (_rejected_dir(project) / "bad.md").is_file()
    assert not (_incoming_dir(project) / "bad.md").exists()
    assert not (_incoming_dir(project) / "good.md").exists()


def test_duplicate_against_a_corrupted_existing_entry_is_rejected_not_crashed(project):
    _write_incoming(project, "f1.md")
    inbox.ingest(project)
    entry_path = next(_entries_dir(project).glob("*.md"))
    entry_path.write_text("---\nnot: a-valid-entry\n---\n", encoding="utf-8")

    _write_incoming(project, "f2.md")  # same location/summary -> same fingerprint

    result = inbox.ingest(project)

    assert len(result.rejected) == 1
    assert "invalid" in result.rejected[0].reason.lower()
    assert not (_incoming_dir(project) / "f2.md").exists()
    assert (_rejected_dir(project) / "f2.md").is_file()


def test_a_lost_creation_race_is_treated_as_a_duplicate_not_a_lost_write(project, monkeypatch):
    from ccpr.schema.inbox import InboxEntry, Source

    _write_incoming(project, "f1.md")
    entries_dir = _entries_dir(project)
    entries_dir.mkdir(parents=True, exist_ok=True)

    original_link = os.link
    calls = {"n": 0}

    def _racy_link(source, path, *args, **kwargs):
        if calls["n"] == 0:
            calls["n"] += 1
            # Simulate a concurrent ingest() call winning the race: by the
            # time this call learns it lost, the winner has already linked a
            # real entry for this fingerprint into place.
            winner = InboxEntry(
                timestamp=VALID_FIELDS["timestamp"],
                source=Source(**VALID_FIELDS["source"]),
                kind=VALID_FIELDS["kind"],
                severity=VALID_FIELDS["severity"],
                location=VALID_FIELDS["location"].strip(),
                summary=" ".join(VALID_FIELDS["summary"].split()),
                fingerprint=Path(path).stem,
                occurrences=1,
            )
            Path(path).write_text(inbox._render(winner, ""), encoding="utf-8")
            raise FileExistsError("simulated concurrent winner")
        return original_link(source, path, *args, **kwargs)

    monkeypatch.setattr(os, "link", _racy_link)

    result = inbox.ingest(project)

    assert len(result.duplicates) == 1
    assert len(result.created) == 0
    entries = inbox.list_entries(project)
    assert len(entries) == 1
    assert entries[0].occurrences == 2
    assert [p.name for p in entries_dir.iterdir()] == [f"{entries[0].fingerprint}.md"]  # no temp file left


def test_timestamp_with_z_suffix_is_replaced_by_the_engine_value(project, monkeypatch):
    now = _utc("2026-12-01T09:30:00.123456+00:00")
    _freeze_clock(monkeypatch, now)
    _write_incoming(project, "f1.md", timestamp="2026-09-24T10:00:00Z")

    result = inbox.ingest(project)

    assert len(result.created) == 1
    assert inbox.list_entries(project)[0].timestamp == now.isoformat()


def test_duplicate_keeps_the_first_entry_timestamp(project, monkeypatch):
    first = _utc("2026-12-01T09:00:00+00:00")
    second = _utc("2026-12-01T10:00:00+00:00")
    _freeze_clock(monkeypatch, first)
    _write_incoming(project, "f1.md")
    inbox.ingest(project)
    _freeze_clock(monkeypatch, second)
    _write_incoming(project, "f2.md")

    result = inbox.ingest(project)

    assert len(result.duplicates) == 1
    entries = inbox.list_entries(project)
    assert entries[0].occurrences == 2
    assert entries[0].timestamp == first.isoformat()


# -- commits (IC-122) -------------------------------------------------------------


def _reject_commits_with_a_hook(repo):
    hooks = repo / ".git" / "hooks"
    git(repo, "config", "core.hooksPath", str(hooks))
    hook = hooks / "pre-commit"
    hook.write_text("#!/bin/sh\necho hookrejected >&2\nexit 1\n")
    hook.chmod(0o755)
    return hook


def _inbox_status(project):
    return git(project, "status", "--porcelain", "--untracked-files=all", "--", ".ccpr-state/inbox").splitlines()


def test_a_failed_ingest_commit_names_the_stranded_paths_and_the_fix_and_the_next_ingest_commits_them(project):
    _write_incoming(project, "f1.md")
    hook = _reject_commits_with_a_hook(project)

    with pytest.raises(inbox.InboxCommitError) as excinfo:
        inbox.ingest(project)

    assert "ccpr inbox ingest" in str(excinfo.value)
    assert ".ccpr-state/inbox/entries/" in str(excinfo.value)
    assert not list(_incoming_dir(project).iterdir())  # consumed: only the leftovers are left to commit
    assert len(_inbox_status(project)) == 1

    hook.unlink()
    result = inbox.ingest(project)  # incoming/ is empty

    assert result.outcomes == []
    assert _inbox_status(project) == []
    assert git(project, "log", "-1", "--format=%s").startswith("chore(ccpr): inbox ingest")


def test_an_ingest_commits_a_stranded_duplicate_bump_too_so_a_user_commit_never_sweeps_it_in(project):
    _write_incoming(project, "f1.md")
    inbox.ingest(project)
    _write_incoming(project, "f2.md")
    inbox.ingest(project)

    assert _inbox_status(project) == []
    [entry] = inbox.list_entries(project)
    assert entry.occurrences == 2


def test_a_tracked_incoming_file_that_ingest_removes_is_deleted_in_the_ingest_commit(project):
    incoming = _write_incoming(project, "f1.md")
    git(project, "add", "--", str(incoming))
    git(project, "commit", "-q", "-m", "user committed a finding")

    inbox.ingest(project)

    assert git(project, "status", "--porcelain", "--untracked-files=all", "--", ".ccpr-state").strip() == ""
    assert (
        ".ccpr-state/inbox/incoming/f1.md"
        in git(project, "show", "--name-only", "--no-renames", "--format=", "HEAD").split()
    )


def test_a_filesystem_without_hard_links_leaves_the_incoming_files_in_place_and_does_not_abort_the_batch(
    project, monkeypatch
):
    import errno

    first = _write_incoming(project, "f1.md")
    second = _write_incoming(project, "f2.md", location="other.py:2")
    real_link = os.link

    def _no_hard_links(source, destination, *args, **kwargs):
        if not calls:
            calls.append(destination)
            raise OSError(errno.EPERM, "Operation not permitted")
        return real_link(source, destination, *args, **kwargs)

    calls = []
    monkeypatch.setattr(os, "link", _no_hard_links)

    result = inbox.ingest(project)

    assert [o.status for o in result.outcomes] == ["skipped", "created"]
    assert "hard link" in result.skipped[0].reason
    assert first.exists() and not second.exists()
    assert [p.name for p in _entries_dir(project).iterdir()] == [f"{result.created[0].entry_id}.md"]


def test_a_git_failure_while_looking_for_leftovers_is_a_named_inbox_error_not_an_unbound_local(project, monkeypatch):
    def _boom(*args, **kwargs):
        raise gitops.GitError("git status failed")

    monkeypatch.setattr(inbox.gitops, "uncommitted_paths", _boom)

    with pytest.raises(inbox.InboxCommitError, match="ccpr inbox ingest") as excinfo:
        inbox.ingest(project)

    assert str(excinfo.value) == (
        "the files the inbox wrote could not be committed: git status failed -- "
        "run `ccpr inbox ingest` again once git works"
    )


def test_the_retry_also_commits_an_earlier_uncommitted_deletion_of_a_tracked_incoming_file(project):
    incoming = _write_incoming(project, "f1.md")
    git(project, "add", "--", str(incoming))
    git(project, "commit", "-q", "-m", "user committed a finding")
    hook = _reject_commits_with_a_hook(project)
    with pytest.raises(inbox.InboxCommitError):
        inbox.ingest(project)
    hook.unlink()

    inbox.ingest(project)  # nothing left in incoming/

    assert git(project, "status", "--porcelain", "--untracked-files=all", "--", ".ccpr-state").strip() == ""


def test_an_ignored_untracked_finding_is_ingested_and_committed_without_dirtying_the_checkout(project):
    from ccpr.install.layout import ensure_layout

    ensure_layout(project)
    commit_all(project, "scaffold")
    _write_incoming(project, "finding.md")
    assert not gitops.has_uncommitted_changes(project)

    result = inbox.ingest(project)

    assert len(result.created) == 1
    assert len(list(_entries_dir(project).glob("*.md"))) == 1
    assert not gitops.has_uncommitted_changes(project)
    assert "chore(ccpr): inbox ingest" in git(project, "log", "-1", "--format=%s")


# -- unreadable directories are named, not read as empty ---------------------


def test_unreadable_paths_is_empty_for_a_missing_inbox(project):
    assert inbox.unreadable_paths(project) == []


def test_unreadable_paths_names_a_symlinked_entries_dir_and_keeps_the_reader_empty(project, tmp_path):
    (project / ".ccpr-state" / "inbox").mkdir(parents=True)
    (tmp_path / "elsewhere").mkdir()
    (project / ".ccpr-state" / "inbox" / "entries").symlink_to(tmp_path / "elsewhere")

    assert inbox.unreadable_paths(project) == [".ccpr-state/inbox/entries"]
    assert inbox.counts(project)["unreadable"] == [".ccpr-state/inbox/entries"]
    assert inbox.list_entries(project) == []


def test_open_backlog_returns_the_unreadable_paths_as_its_third_value(project):
    (project / ".ccpr-state" / "inbox").mkdir(parents=True)
    (project / ".ccpr-state" / "inbox" / "incoming").write_text("a file", encoding="utf-8")

    assert inbox.open_backlog(project) == ([], 0, [".ccpr-state/inbox/incoming"], [], [])


def _write_entry_file(project, name, text):
    entries = project / ".ccpr-state" / "inbox" / "entries"
    entries.mkdir(parents=True, exist_ok=True)
    (entries / name).write_text(text, encoding="utf-8")


_ENTRY = (
    "---\ntimestamp: 2026-09-24T10:00:00+02:00\nsource:\n  agent: dev\nkind: bug\nseverity: low\n"
    "location: a.py:1\nsummary: s\nfingerprint: {fingerprint}\n---\n"
)


def test_open_backlog_returns_the_invalid_files_as_its_fourth_value(project):
    _write_entry_file(project, "0123456789abcdef.md", _ENTRY.format(fingerprint="0123456789abcdef"))
    _write_entry_file(project, "broken.md", "not an entry")

    assert inbox.open_backlog(project) == (
        ["0123456789abcdef"],
        0,
        [],
        [".ccpr-state/inbox/entries/broken.md"],
        [],
    )


def test_counts_carry_the_invalid_files_only_when_there_are_some(project):
    _write_entry_file(project, "0123456789abcdef.md", _ENTRY.format(fingerprint="0123456789abcdef"))
    assert "invalid" not in inbox.counts(project)

    _write_entry_file(project, "broken.md", "not an entry")

    assert inbox.counts(project)["invalid"] == [".ccpr-state/inbox/entries/broken.md"]


def test_list_entries_leaves_out_a_file_whose_fingerprint_differs_from_its_name(project):
    _write_entry_file(project, "0123456789abcdef.md", _ENTRY.format(fingerprint="fedcba9876543210"))

    assert inbox.list_entries(project) == []
    assert inbox.counts(project)["open"] == 0


def test_counts_and_open_backlog_read_each_entry_file_once(project, monkeypatch):
    _write_entry_file(project, "0123456789abcdef.md", _ENTRY.format(fingerprint="0123456789abcdef"))
    _write_entry_file(project, "broken.md", "not an entry")
    reads = []
    real = inbox.document.load_inbox_entry_document
    monkeypatch.setattr(inbox.document, "load_inbox_entry_document", lambda path: reads.append(path.name) or real(path))

    inbox.counts(project)
    counted, reads[:] = sorted(reads), []
    inbox.open_backlog(project)

    assert counted == ["0123456789abcdef.md", "broken.md"]
    assert sorted(reads) == counted


def test_counts_of_a_healthy_inbox_has_exactly_the_four_keys(project):
    assert set(inbox.counts(project)) == {"open", "high", "new", "incoming"}


@pytest.mark.skipif(os.geteuid() == 0, reason="root can search a chmod 000 directory")
def test_readers_name_an_unsearchable_inbox_instead_of_raising(project):
    base = project / ".ccpr-state" / "inbox"
    (base / "entries").mkdir(parents=True)
    base.chmod(0)
    try:
        assert inbox.list_entries(project) == []
        assert inbox.counts(project)["unreadable"] == [".ccpr-state/inbox/entries", ".ccpr-state/inbox/incoming"]
        assert inbox.open_backlog(project) == (
            [],
            0,
            [".ccpr-state/inbox/entries", ".ccpr-state/inbox/incoming"],
            [],
            [],
        )
    finally:
        base.chmod(0o755)


def test_an_entry_located_in_the_old_docs_layout_ingests_and_loads_with_its_fingerprint(project):
    import hashlib

    summary = "The review report names a stale path."
    _write_incoming(project, "old.md", location="docs/reviews/x-review.md:3", summary=summary)
    expected = hashlib.sha256(f"bug\ndocs/reviews/x-review.md:3\n{summary}".encode()).hexdigest()[:16]

    result = inbox.ingest(project)

    assert [outcome.entry_id for outcome in result.created] == [expected]
    loaded = inbox.list_entries(project)
    assert [(e.fingerprint, e.location) for e in loaded] == [(expected, "docs/reviews/x-review.md:3")]
