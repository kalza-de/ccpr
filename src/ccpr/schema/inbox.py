"""Inbox entry schema: a finding outside an agent's own assignment."""

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Annotated, Literal

from .jsonschema_annotations import MaxLength

# Filing limit. Not enforced by validate(): `ccpr.engine.inbox.ingest` truncates a longer summary.
SUMMARY_MAX_LENGTH = 200

# The id form of an entry: its file name stem, which `ccpr inbox resolve` accepts.
FINGERPRINT_LENGTH = 16
ENTRY_ID_RE = re.compile(rf"^[0-9a-f]{{{FINGERPRINT_LENGTH}}}$")


def parse_iso8601(timestamp):
    """`datetime.fromisoformat()` accepting the `Z` UTC shorthand: native support
    only arrived in 3.11; the replace stays harmless on newer versions. A quoted
    `timestamp` reaches here as text (unquoted ones are coerced by
    `ccpr.schema.loader`), so both forms must parse alike.
    """
    return datetime.fromisoformat(timestamp.replace("Z", "+00:00"))


def invalid_timestamp_reason(timestamp):
    """Why `timestamp` is not an ISO 8601 timestamp with a UTC offset, or `None`."""
    try:
        parsed = parse_iso8601(timestamp)
    except (TypeError, ValueError, AttributeError):
        return f"timestamp: {timestamp!r} is not a valid ISO 8601 timestamp"
    if parsed.tzinfo is None:
        return f"timestamp: {timestamp!r} must include a UTC offset"
    return None


@dataclass
class Source:
    """Where an inbox entry came from."""

    agent: str  # agent that filed this entry
    phase: str | None = None  # phase id the agent was working in, if any
    run: str | None = None  # run id the agent was working in, if any


@dataclass
class InboxEntry:
    """One finding filed outside its discovering agent's assignment."""

    timestamp: str | None = field(default=None, kw_only=True)  # ISO 8601 with offset, set by ingest
    source: Source
    kind: Literal["bug", "security", "docs", "test-gap", "tech-debt", "other"]  # category of this finding
    severity: Literal["low", "medium", "high"]  # how urgent this finding is
    location: str  # where the finding was made, e.g. a file:line
    summary: Annotated[str, MaxLength(SUMMARY_MAX_LENGTH)]  # one sentence, no newline
    high_condition: Literal["security_vulnerability", "data_loss", "production_outage"] | None = None
    fingerprint: str | None = None  # filled in later by the engine, ignores/overwrites an agent-supplied value
    status: Literal["open", "converted", "rejected"] = "open"
    occurrences: int = 1  # how many times this fingerprint was filed; bumped by ingest on a duplicate
    reference: str | None = None  # required once status is 'converted', e.g. the work-item id it became
    reason: str | None = None  # required once status is 'rejected' during later triage

    def validate(self):
        errors = []
        if self.severity == "high":
            if self.high_condition is None:
                errors.append("high_condition: required when severity is 'high'")
        elif self.high_condition is not None:
            errors.append("high_condition: must not be set unless severity is 'high'")

        if "\n" in self.summary:
            errors.append("summary: must be a single sentence without a newline")

        if self.occurrences < 1:
            errors.append(f"occurrences: must be >= 1, got {self.occurrences}")

        if self.status == "converted":
            if self.reference is None:
                errors.append("reference: required when status is 'converted'")
        elif self.reference is not None:
            errors.append("reference: must not be set unless status is 'converted'")

        if self.status == "rejected":
            if self.reason is None:
                errors.append("reason: required when status is 'rejected'")
        elif self.reason is not None:
            errors.append("reason: must not be set unless status is 'rejected'")

        return errors
