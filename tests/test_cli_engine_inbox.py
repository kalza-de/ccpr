"""Tests for `ccpr inbox` (read-only), `ccpr inbox ingest` and `ccpr inbox mark-seen`."""

import json

from _cli_engine_test_helpers import make_project, run_ccpr

_ENTRY = """\
---
timestamp: "2026-01-01T00:00:00+00:00"
source:
  agent: dev
kind: bug
severity: low
location: some/file.py:10
summary: a small finding outside the assignment
---
Details go here.
"""


def _write_incoming(project_root, name, content=_ENTRY):
    path = project_root / ".ccpr-state" / "inbox" / "incoming" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_inbox_with_nothing_incoming_shows_zero_counts(tmp_path):
    project_root = make_project(tmp_path)

    result = run_ccpr(project_root, "inbox", "--json")

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["counts"] == {"open": 0, "high": 0, "new": 0, "incoming": 0}
    assert payload["entries"] == []


def test_inbox_does_not_touch_incoming(tmp_path):
    project_root = make_project(tmp_path)
    _write_incoming(project_root, "finding-1.md")
    _write_incoming(project_root, "bad.md", content="---\nkind: bug\n---\nbad\n")
    state = project_root / ".ccpr-state" / "inbox"

    for args in (("inbox",), ("inbox", "--json"), ("inbox", "--all")):
        result = run_ccpr(project_root, *args)
        assert result.returncode == 0

    assert sorted(p.name for p in (state / "incoming").iterdir()) == ["bad.md", "finding-1.md"]
    assert not (state / "entries").exists()
    assert not (state / "rejected").exists()


def test_inbox_counts_pending_incoming_md_files_without_touching_them(tmp_path):
    project_root = make_project(tmp_path)
    _write_incoming(project_root, "finding-1.md")
    _write_incoming(project_root, "finding-2.md")
    _write_incoming(project_root, "notes.txt", content="not a finding")
    incoming = project_root / ".ccpr-state" / "inbox" / "incoming"
    before = {p.name: p.read_bytes() for p in incoming.iterdir()}

    as_json = run_ccpr(project_root, "inbox", "--json")
    as_text = run_ccpr(project_root, "inbox")
    assert run_ccpr(project_root, "runs", "start", "bugfix").returncode == 0
    status = run_ccpr(project_root, "status")

    assert json.loads(as_json.stdout)["counts"]["incoming"] == 2
    assert "2 incoming, not yet ingested -- run `ccpr inbox ingest`" in as_text.stdout
    assert "2 incoming, not yet ingested" in status.stdout
    assert {p.name: p.read_bytes() for p in incoming.iterdir()} == before


def test_inbox_says_nothing_about_incoming_when_there_is_none(tmp_path):
    project_root = make_project(tmp_path)

    assert "incoming" not in run_ccpr(project_root, "inbox").stdout


def test_inbox_ingest_ingests_incoming_findings_and_reports_the_outcome(tmp_path):
    project_root = make_project(tmp_path)
    _write_incoming(project_root, "finding-1.md")

    result = run_ccpr(project_root, "inbox", "ingest", "--json")

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert len(payload["created"]) == 1
    assert not (project_root / ".ccpr-state" / "inbox" / "incoming" / "finding-1.md").exists()
    shown = json.loads(run_ccpr(project_root, "inbox", "--json").stdout)
    assert shown["counts"]["open"] == 1
    assert shown["entries"][0]["summary"] == "a small finding outside the assignment"


def test_inbox_ingest_with_nothing_incoming_succeeds(tmp_path):
    project_root = make_project(tmp_path)

    result = run_ccpr(project_root, "inbox", "ingest")

    assert result.returncode == 0


def test_inbox_default_only_shows_open_entries(tmp_path):
    project_root = make_project(tmp_path)
    _write_incoming(project_root, "finding-1.md")
    run_ccpr(project_root, "inbox", "ingest")

    result = run_ccpr(project_root, "inbox", "--json")

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert all(e["status"] == "open" for e in payload["entries"])


def test_inbox_mark_seen_resets_the_new_count(tmp_path):
    project_root = make_project(tmp_path)
    _write_incoming(project_root, "finding-1.md")
    run_ccpr(project_root, "inbox", "ingest")  # "new" becomes 1

    seen = run_ccpr(project_root, "inbox", "mark-seen")
    assert seen.returncode == 0

    result = run_ccpr(project_root, "inbox", "--json")
    assert json.loads(result.stdout)["counts"]["new"] == 0


def test_inbox_ingest_rejects_an_entry_missing_required_fields(tmp_path):
    project_root = make_project(tmp_path)
    _write_incoming(project_root, "bad.md", content="---\nkind: bug\n---\nbad\n")

    result = run_ccpr(project_root, "inbox", "ingest", "--json")

    assert result.returncode == 1
    rejected = json.loads(result.stdout)["rejected"]
    assert [r["name"] for r in rejected] == ["bad.md"]
    assert "summary" in rejected[0]["reason"]
    assert json.loads(run_ccpr(project_root, "inbox", "--json").stdout)["counts"]["open"] == 0


def test_inbox_ingest_with_a_rejected_file_exits_non_zero_and_names_file_and_reason(tmp_path):
    project_root = make_project(tmp_path)
    _write_incoming(project_root, "good.md")
    _write_incoming(project_root, "bad.md", content="---\nkind: bug\n---\nbad\n")

    result = run_ccpr(project_root, "inbox", "ingest")

    assert result.returncode == 1
    assert "bad.md: rejected" in result.stdout
    assert "summary" in result.stdout
    assert "good.md: created" in result.stdout
    assert (project_root / ".ccpr-state" / "inbox" / "rejected" / "bad.md").exists()


def test_inbox_ingest_without_rejects_exits_zero(tmp_path):
    project_root = make_project(tmp_path)
    _write_incoming(project_root, "good.md")

    assert run_ccpr(project_root, "inbox", "ingest").returncode == 0


def test_inbox_with_a_corrupted_last_seen_marker_is_a_clean_engine_error(tmp_path):
    # inbox.counts() raises ValueError for a malformed last-seen marker
    # (no UTC offset, not ISO 8601) -- must surface as exit 1 + message,
    # never an uncaught traceback.
    project_root = make_project(tmp_path)
    marker_path = project_root / ".git" / "ccpr" / "inbox-last-seen"
    marker_path.parent.mkdir(parents=True, exist_ok=True)
    marker_path.write_text("not-a-timestamp", encoding="utf-8")

    result = run_ccpr(project_root, "inbox", "--json")

    assert result.returncode == 1
    assert "Traceback" not in result.stderr


def _ingest_one_entry(project_root):
    _write_incoming(project_root, "finding-1.md")
    run_ccpr(project_root, "inbox", "ingest")
    [entry] = json.loads(run_ccpr(project_root, "inbox", "--json").stdout)["entries"]
    return entry["fingerprint"]


def test_inbox_resolve_with_ref_converts_the_entry(tmp_path):
    project_root = make_project(tmp_path)
    entry_id = _ingest_one_entry(project_root)

    result = run_ccpr(project_root, "inbox", "resolve", entry_id, "--ref", "IC-99", "--json")

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert (payload["entry"], payload["status"], payload["reference"]) == (entry_id, "converted", "IC-99")
    [entry] = json.loads(run_ccpr(project_root, "inbox", "--all", "--json").stdout)["entries"]
    assert (entry["status"], entry["reference"]) == ("converted", "IC-99")
    assert json.loads(run_ccpr(project_root, "inbox", "--json").stdout)["counts"]["open"] == 0


def test_inbox_resolve_with_reject_rejects_the_entry(tmp_path):
    project_root = make_project(tmp_path)
    entry_id = _ingest_one_entry(project_root)

    result = run_ccpr(project_root, "inbox", "resolve", entry_id, "--reject", "not a real problem")

    assert result.returncode == 0
    [entry] = json.loads(run_ccpr(project_root, "inbox", "--all", "--json").stdout)["entries"]
    assert (entry["status"], entry["reason"]) == ("rejected", "not a real problem")


def test_inbox_resolve_needs_exactly_one_of_ref_and_reject(tmp_path):
    project_root = make_project(tmp_path)
    entry_id = _ingest_one_entry(project_root)

    neither = run_ccpr(project_root, "inbox", "resolve", entry_id)
    both = run_ccpr(project_root, "inbox", "resolve", entry_id, "--ref", "IC-1", "--reject", "x")
    blank = run_ccpr(project_root, "inbox", "resolve", entry_id, "--ref", "  ")

    assert neither.returncode == both.returncode == blank.returncode == 2
    [entry] = json.loads(run_ccpr(project_root, "inbox", "--json").stdout)["entries"]
    assert entry["status"] == "open"


def test_inbox_resolve_of_a_resolved_or_unknown_entry_is_an_engine_error(tmp_path):
    project_root = make_project(tmp_path)
    entry_id = _ingest_one_entry(project_root)
    run_ccpr(project_root, "inbox", "resolve", entry_id, "--ref", "IC-1")

    again = run_ccpr(project_root, "inbox", "resolve", entry_id, "--reject", "no")
    unknown = run_ccpr(project_root, "inbox", "resolve", "0" * 16, "--ref", "IC-1")

    assert again.returncode == unknown.returncode == 1
    assert "already converted" in again.stderr
    [entry] = json.loads(run_ccpr(project_root, "inbox", "--all", "--json").stdout)["entries"]
    assert (entry["status"], entry["reference"]) == ("converted", "IC-1")


def test_inbox_output_escapes_control_and_bidi_characters_in_the_summary(tmp_path):
    project_root = make_project(tmp_path)
    hostile = _ENTRY.replace(
        "summary: a small finding outside the assignment", 'summary: "spoof \\x1b[2J bell \\a bidi \\u202e end"'
    )
    _write_incoming(project_root, "hostile.md", content=hostile)
    run_ccpr(project_root, "inbox", "ingest")

    shown = run_ccpr(project_root, "inbox")

    assert shown.returncode == 0
    assert "\x1b" not in shown.stdout and "\x07" not in shown.stdout and "‮" not in shown.stdout
    assert "\\x1b" in shown.stdout
    as_json = json.loads(run_ccpr(project_root, "inbox", "--json").stdout)
    assert "\x1b" in as_json["entries"][0]["summary"]


def test_inbox_resolve_output_escapes_control_characters_in_the_reason(tmp_path):
    project_root = make_project(tmp_path)
    entry_id = _ingest_one_entry(project_root)

    result = run_ccpr(project_root, "inbox", "resolve", entry_id, "--reject", "gone \x1b[2J ‮")

    assert result.returncode == 0
    assert "\x1b" not in result.stdout and "‮" not in result.stdout
    assert "\\x1b" in result.stdout
