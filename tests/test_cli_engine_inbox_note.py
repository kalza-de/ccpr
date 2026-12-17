"""`ccpr inbox note <id> <text>`: a dated note appended to an open entry's body."""

import json
import re
from datetime import date, timedelta

import pytest
from _cli_engine_test_helpers import git, make_project, run_ccpr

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
_NOTE_DATE = re.compile(r"^([ \t]*- )(\S+)(: )", re.MULTILINE)
_DATE_PLACEHOLDER = "<DATE>"


def _normalise_note_dates(text, started, finished):
    """Replace each note line's date by a placeholder after checking it lies in [started, finished]."""
    found = []

    def check(match):
        try:
            noted = date.fromisoformat(match.group(2))
        except ValueError:
            raise AssertionError(f"note line has no valid YYYY-MM-DD date: {match.group(0)!r}") from None
        assert match.group(2) == noted.isoformat(), f"note date is not spelled YYYY-MM-DD: {match.group(0)!r}"
        assert started <= noted <= finished, f"note date {noted} outside {started}..{finished}"
        found.append(noted)
        return match.group(1) + _DATE_PLACEHOLDER + match.group(3)

    normalised = _NOTE_DATE.sub(check, text)
    assert found, f"no note date found in {text!r}"
    return normalised


def _dates_normalised(text, started):
    return _normalise_note_dates(text, started, date.today())


_DAY = timedelta(days=1)
_D = date(2026, 6, 15)


def test_the_note_date_check_accepts_the_start_date_and_the_end_date():
    text = f"- {_D}: a\n- {_D + _DAY}: b\n"

    assert _normalise_note_dates(text, _D, _D + _DAY) == "- <DATE>: a\n- <DATE>: b\n"


@pytest.mark.parametrize("noted", [_D - _DAY, _D + 2 * _DAY, "2026-13-45", "tomorrow", "20260615", "2026-W25-1"])
def test_the_note_date_check_fails_for_a_date_outside_the_range_or_malformed(noted):
    with pytest.raises(AssertionError):
        _normalise_note_dates(f"- {noted}: a\n", _D, _D + _DAY)


def test_the_note_date_check_fails_for_a_text_without_a_note_date():
    with pytest.raises(AssertionError):
        _normalise_note_dates("Details go here.\n", _D, _D + _DAY)


def _ingest_one_entry(project_root, content=_ENTRY):
    incoming = project_root / ".ccpr-state" / "inbox" / "incoming" / "finding-1.md"
    incoming.parent.mkdir(parents=True, exist_ok=True)
    incoming.write_text(content, encoding="utf-8")
    run_ccpr(project_root, "inbox", "ingest")
    [entry] = json.loads(run_ccpr(project_root, "inbox", "--json").stdout)["entries"]
    return entry["fingerprint"]


def _entry_path(project_root, entry_id):
    return project_root / ".ccpr-state" / "inbox" / "entries" / f"{entry_id}.md"


def test_a_note_is_appended_under_a_notes_heading_and_the_rest_stays_byte_for_byte(tmp_path):
    started = date.today()
    project_root = make_project(tmp_path)
    entry_id = _ingest_one_entry(project_root)
    before = _entry_path(project_root, entry_id).read_text(encoding="utf-8")

    result = run_ccpr(project_root, "inbox", "note", entry_id, "location is\n  really  other/file.py")

    assert result.returncode == 0, result.stderr
    after = _entry_path(project_root, entry_id).read_text(encoding="utf-8")
    assert _dates_normalised(after, started) == before + "\n## Notes\n\n- <DATE>: location is really other/file.py\n"


def test_a_second_note_goes_under_the_same_heading(tmp_path):
    started = date.today()
    project_root = make_project(tmp_path)
    entry_id = _ingest_one_entry(project_root)

    run_ccpr(project_root, "inbox", "note", entry_id, "first")
    run_ccpr(project_root, "inbox", "note", entry_id, "second")

    after = _entry_path(project_root, entry_id).read_text(encoding="utf-8")
    assert _dates_normalised(after, started).endswith(
        "Details go here.\n\n## Notes\n\n- <DATE>: first\n- <DATE>: second\n"
    )
    assert after.count("## Notes") == 1


def test_a_crlf_entry_keeps_its_frontmatter_and_body_bytes(tmp_path):
    started = date.today()
    project_root = make_project(tmp_path)
    entry_id = _ingest_one_entry(project_root)
    path = _entry_path(project_root, entry_id)
    crlf = path.read_bytes().replace(b"\n", b"\r\n")
    path.write_bytes(crlf)

    result = run_ccpr(project_root, "inbox", "note", entry_id, "hello")

    assert result.returncode == 0, result.stderr
    after = _dates_normalised(path.read_bytes().decode("utf-8"), started)
    assert after.encode("utf-8") == crlf + b"\r\n## Notes\r\n\r\n- <DATE>: hello\r\n"


def test_the_note_is_committed_by_the_engine_and_changes_no_state(tmp_path):
    project_root = make_project(tmp_path)
    entry_id = _ingest_one_entry(project_root)
    listed = run_ccpr(project_root, "inbox", "--all", "--json").stdout
    before = json.loads(listed)["entries"][0]

    result = run_ccpr(project_root, "inbox", "note", entry_id, "a note")

    assert result.returncode == 0, result.stderr
    assert git(project_root, "log", "-1", "--format=%s").strip() == f"chore(ccpr): inbox {entry_id} note"
    assert git(project_root, "status", "--porcelain").strip() == ""
    after = json.loads(run_ccpr(project_root, "inbox", "--all", "--json").stdout)["entries"][0]
    assert {k: v for k, v in after.items() if k != "notes"} == {k: v for k, v in before.items() if k != "notes"}
    check = run_ccpr(project_root, "check", f".ccpr-state/inbox/entries/{entry_id}.md")
    assert check.returncode == 0, check.stdout + check.stderr


def test_a_new_finding_with_the_same_kind_location_and_summary_is_still_a_duplicate(tmp_path):
    started = date.today()
    project_root = make_project(tmp_path)
    entry_id = _ingest_one_entry(project_root)
    run_ccpr(project_root, "inbox", "note", entry_id, "a note")

    entry_id_again = _ingest_one_entry(project_root)

    assert entry_id_again == entry_id
    text = _entry_path(project_root, entry_id).read_text(encoding="utf-8")
    assert "occurrences: 2" in text
    assert _dates_normalised(text, started).endswith("## Notes\n\n- <DATE>: a note\n")


def test_a_note_on_an_unknown_id_is_refused_naming_the_listing_and_writes_nothing(tmp_path):
    project_root = make_project(tmp_path)
    _ingest_one_entry(project_root)
    head = git(project_root, "rev-parse", "HEAD")

    result = run_ccpr(project_root, "inbox", "note", "0" * 16, "text")

    assert result.returncode == 1
    assert "no inbox entry" in result.stderr
    assert "`ccpr inbox`" in result.stderr
    assert git(project_root, "rev-parse", "HEAD") == head


def test_a_note_on_a_resolved_entry_is_refused_naming_a_new_entry_and_writes_nothing(tmp_path):
    project_root = make_project(tmp_path)
    entry_id = _ingest_one_entry(project_root)
    run_ccpr(project_root, "inbox", "resolve", entry_id, "--ref", "IC-1")
    before = _entry_path(project_root, entry_id).read_bytes()
    head = git(project_root, "rev-parse", "HEAD")

    result = run_ccpr(project_root, "inbox", "note", entry_id, "text")

    assert result.returncode == 1
    assert "resolved entries are final" in result.stderr
    assert "incoming/" in result.stderr
    assert _entry_path(project_root, entry_id).read_bytes() == before
    assert git(project_root, "rev-parse", "HEAD") == head


def test_an_empty_note_is_a_usage_error_and_an_over_long_one_an_engine_error(tmp_path):
    project_root = make_project(tmp_path)
    entry_id = _ingest_one_entry(project_root)
    before = _entry_path(project_root, entry_id).read_bytes()

    empty = run_ccpr(project_root, "inbox", "note", entry_id, "  \n ")
    too_long = run_ccpr(project_root, "inbox", "note", entry_id, "x" * 2001)

    assert empty.returncode == 2
    assert too_long.returncode == 1
    assert "2001 characters" in too_long.stderr
    assert _entry_path(project_root, entry_id).read_bytes() == before


def test_the_listing_shows_the_notes_plain_and_in_json_and_an_entry_without_notes_is_unchanged(tmp_path):
    started = date.today()
    project_root = make_project(tmp_path)
    entry_id = _ingest_one_entry(project_root)
    plain_before = run_ccpr(project_root, "inbox").stdout
    json_before = json.loads(run_ccpr(project_root, "inbox", "--json").stdout)
    assert "notes" not in json_before["entries"][0]

    run_ccpr(project_root, "inbox", "note", entry_id, "first")
    run_ccpr(project_root, "inbox", "note", entry_id, "second")

    plain = run_ccpr(project_root, "inbox").stdout
    assert plain.startswith(plain_before.rstrip("\n") + "\n")
    assert re.search(r"^    - <DATE>: first\n    - <DATE>: second\n$", _dates_normalised(plain, started), re.MULTILINE)
    notes = json.loads(run_ccpr(project_root, "inbox", "--json").stdout)["entries"][0]["notes"]
    assert _dates_normalised("\n".join(notes), started).split("\n") == ["- <DATE>: first", "- <DATE>: second"]


def test_an_entry_with_no_body_and_no_final_newline_gets_its_heading_on_a_line_of_its_own(tmp_path):
    started = date.today()
    project_root = make_project(tmp_path)
    entry_id = _ingest_one_entry(project_root)
    path = _entry_path(project_root, entry_id)
    frontmatter_only = path.read_text(encoding="utf-8").split("Details go here.")[0].rstrip("\n")
    path.write_text(frontmatter_only, encoding="utf-8")

    result = run_ccpr(project_root, "inbox", "note", entry_id, "hello")

    assert result.returncode == 0, result.stderr
    after = _dates_normalised(path.read_text(encoding="utf-8"), started)
    assert after == f"{frontmatter_only}\n## Notes\n\n- <DATE>: hello\n"


def _assert_note_refused_and_nothing_written(project_root, entry_id, note, expected_text):
    path = _entry_path(project_root, entry_id)
    bytes_before = path.read_bytes()
    head_before = git(project_root, "rev-parse", "HEAD").strip()

    result = run_ccpr(project_root, "inbox", "note", entry_id, note)

    assert result.returncode == 1, result.stdout + result.stderr
    assert expected_text in result.stderr
    assert path.read_bytes() == bytes_before
    assert git(project_root, "rev-parse", "HEAD").strip() == head_before


def test_a_note_with_a_zero_width_space_is_refused_and_nothing_is_written(tmp_path):
    project_root = make_project(tmp_path)
    entry_id = _ingest_one_entry(project_root)

    _assert_note_refused_and_nothing_written(
        project_root, entry_id, "hidden" + chr(0x200B) + "word", "invisible or control character"
    )


def test_a_note_with_an_escape_character_is_refused_and_nothing_is_written(tmp_path):
    project_root = make_project(tmp_path)
    entry_id = _ingest_one_entry(project_root)

    _assert_note_refused_and_nothing_written(
        project_root, entry_id, "colour \x1b[31mred", "invisible or control character"
    )


def test_a_note_on_an_entry_with_an_unclosed_code_fence_is_refused_and_nothing_is_written(tmp_path):
    project_root = make_project(tmp_path)
    entry_id = _ingest_one_entry(project_root, _ENTRY + "```\nunfinished code\n")

    _assert_note_refused_and_nothing_written(project_root, entry_id, "a note", "unclosed code fence")
