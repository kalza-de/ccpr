"""The inbox texts name the output that shows `reference` and `reason`."""


import json
import re

from _cli_engine_test_helpers import make_project, run_ccpr

from ccpr.paths import data_root

SIGHT_MANIFEST = data_root() / "phases" / "inbox-sight" / "manifest.md"
INBOX_TRIAGE = data_root() / "recipes" / "inbox-triage.md"

_PARAGRAPH_END = re.compile(r"\n\n|\n- \*\*")


def _slice(path, start, end=None):
    """The whitespace-normalised text from `start` to `end`, or to the end of
    its paragraph or list bullet when no `end` is given.
    """
    text = open(path, encoding="utf-8").read()
    assert text.count(start) == 1, f"{path}: marker {start!r} must occur exactly once"
    begin = text.index(start)
    if end is not None:
        stop = text.index(end, begin)
    else:
        match = _PARAGRAPH_END.search(text, begin + len(start))
        stop = match.start() if match else len(text)
    return " ".join(text[begin:stop].split())


def _flat(path):
    return " ".join(open(path, encoding="utf-8").read().split())


# -- inbox texts: reference and reason are in the JSON output only ----------------------------

_FINDING = """\
---
timestamp: "2026-01-01T00:00:00+00:00"
source:
  agent: dev
kind: bug
severity: low
location: some/file.py:10
summary: a small finding outside the assignment
---
Details.
"""


def test_inbox_all_shows_reference_and_reason_in_json_and_not_in_the_text_output(tmp_path):
    project_root = make_project(tmp_path)
    incoming = project_root / ".ccpr-state" / "inbox" / "incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    (incoming / "finding-1.md").write_text(_FINDING, encoding="utf-8")
    (incoming / "finding-2.md").write_text(_FINDING.replace("file.py:10", "other.py:20"), encoding="utf-8")
    run_ccpr(project_root, "inbox", "ingest")
    first, second = json.loads(run_ccpr(project_root, "inbox", "--json").stdout)["entries"]
    resolve_ref = run_ccpr(project_root, "inbox", "resolve", first["fingerprint"], "--ref", "REFMARK-77")
    resolve_reject = run_ccpr(project_root, "inbox", "resolve", second["fingerprint"], "--reject", "REASONMARK")
    assert resolve_ref.returncode == resolve_reject.returncode == 0

    as_text = run_ccpr(project_root, "inbox", "--all").stdout
    as_json = json.loads(run_ccpr(project_root, "inbox", "--all", "--json").stdout)["entries"]

    assert "REFMARK-77" not in as_text
    assert "REASONMARK" not in as_text
    assert {entry["reference"] for entry in as_json} == {"REFMARK-77", None}
    assert {entry["reason"] for entry in as_json} == {"REASONMARK", None}


def test_sight_manifest_names_the_json_output_for_reference_and_reason():
    paragraph = _slice(SIGHT_MANIFEST, "No report:")

    assert (
        "each decision lives in its entry's `reference` or `reason`, "
        "which `ccpr inbox --all --json` shows (the text output shows neither)." in paragraph
    )
    assert "(`ccpr inbox --all`)" not in _flat(SIGHT_MANIFEST)


def test_inbox_triage_recipe_names_the_json_output_for_reference_and_reason():
    bullet = _slice(INBOX_TRIAGE, "- **No report.**")

    assert (
        "Each decision is recorded in its entry (`reference` or `reason`, read back with "
        "`ccpr inbox --all --json`; the text output shows neither)." in bullet
    )
    assert "see `ccpr inbox --all`" not in _flat(INBOX_TRIAGE)
