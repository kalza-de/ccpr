"""Tests for the inbox entry schema and its severity/condition rule."""

from ccpr.schema.inbox import InboxEntry, Source
from ccpr.schema.loader import load_dataclass

VALID = {
    "timestamp": "2026-09-24T10:00:00+02:00",
    "source": {"agent": "senior-developer", "phase": "p5-implementation"},
    "kind": "bug",
    "severity": "low",
    "location": "scripts/ccpr/schema/loader.py:42",
    "summary": "Edge case not covered by the current type check.",
}


def test_valid_low_severity_entry_loads_without_issues():
    instance, issues = load_dataclass(VALID, InboxEntry)

    assert issues == []
    assert instance.status == "open"


def test_high_severity_without_condition_is_rejected():
    data = {**VALID, "severity": "high"}

    instance, issues = load_dataclass(data, InboxEntry)

    assert instance is None
    assert any("high_condition" in i.reason for i in issues)


def test_medium_severity_with_condition_is_rejected():
    data = {**VALID, "severity": "medium", "high_condition": "data_loss"}

    instance, issues = load_dataclass(data, InboxEntry)

    assert instance is None
    assert any("high_condition" in i.reason for i in issues)


def test_high_severity_with_condition_passes():
    data = {**VALID, "severity": "high", "high_condition": "security_vulnerability"}

    instance, issues = load_dataclass(data, InboxEntry)

    assert issues == []
    assert instance.high_condition == "security_vulnerability"


def test_high_condition_rejects_unknown_value():
    data = {**VALID, "severity": "high", "high_condition": "annoying"}

    instance, issues = load_dataclass(data, InboxEntry)

    assert instance is None
    assert any(i.field_path == "high_condition" for i in issues)


def test_kind_rejects_unknown_value():
    data = {**VALID, "kind": "made-up-kind"}

    instance, issues = load_dataclass(data, InboxEntry)

    assert instance is None
    assert any(i.field_path == "kind" for i in issues)


def test_summary_must_not_contain_a_newline():
    data = {**VALID, "summary": "Line one.\nLine two."}

    instance, issues = load_dataclass(data, InboxEntry)

    assert instance is None
    assert any("summary" in i.reason for i in issues)


def test_summary_length_is_not_a_load_error():
    # Over-long summaries are repaired by ingest (truncated), not rejected here.
    data = {**VALID, "summary": "x" * 500}

    instance, issues = load_dataclass(data, InboxEntry)

    assert issues == []
    assert instance.summary == "x" * 500


def test_source_run_is_optional():
    source, issues = load_dataclass({"agent": "senior-developer"}, Source)

    assert issues == []
    assert source.phase is None
    assert source.run is None


def test_new_entry_defaults_occurrences_to_one_and_has_no_reference_or_reason():
    instance, issues = load_dataclass(VALID, InboxEntry)

    assert issues == []
    assert instance.occurrences == 1
    assert instance.reference is None
    assert instance.reason is None


def test_occurrences_below_one_is_rejected():
    data = {**VALID, "occurrences": 0}

    instance, issues = load_dataclass(data, InboxEntry)

    assert instance is None
    assert any("occurrences" in i.reason for i in issues)


def test_converted_status_without_reference_is_rejected():
    data = {**VALID, "status": "converted"}

    instance, issues = load_dataclass(data, InboxEntry)

    assert instance is None
    assert any("reference" in i.reason for i in issues)


def test_converted_status_with_reference_passes():
    data = {**VALID, "status": "converted", "reference": "BUG-42"}

    instance, issues = load_dataclass(data, InboxEntry)

    assert issues == []
    assert instance.reference == "BUG-42"


def test_reference_set_without_converted_status_is_rejected():
    data = {**VALID, "status": "open", "reference": "BUG-42"}

    instance, issues = load_dataclass(data, InboxEntry)

    assert instance is None
    assert any("reference" in i.reason for i in issues)


def test_rejected_status_without_reason_is_rejected():
    data = {**VALID, "status": "rejected"}

    instance, issues = load_dataclass(data, InboxEntry)

    assert instance is None
    assert any("reason" in i.reason for i in issues)


def test_rejected_status_with_reason_passes():
    data = {**VALID, "status": "rejected", "reason": "duplicate of an existing tracker item"}

    instance, issues = load_dataclass(data, InboxEntry)

    assert issues == []
    assert instance.reason == "duplicate of an existing tracker item"


def test_reason_set_without_rejected_status_is_rejected():
    data = {**VALID, "status": "open", "reason": "not applicable yet"}

    instance, issues = load_dataclass(data, InboxEntry)

    assert instance is None
    assert any("reason" in i.reason for i in issues if i.field_path == "<root>")
