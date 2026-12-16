"""When a run began and ended, and which phase it was in when, from the commits the engine made for it.

Every engine write is a commit with the subject `chore(ccpr): <run> <event>`, so the run's history is in git
whichever branch the commits ended up on (`--all`: an abandoned run's branch stays, a landed run's commits are
also reachable through the merge). The window is the `start` commit to the last `close` or `abandon` commit.
A phase is entered by a commit whose body has the line `phase: A -> B` (a `gate-pass`, or a `decision` that
advances); the phase before the first of them is the `A` of the first `phase:` line of any event. A failed gate, a step or a
decision that stays in the phase moves nothing. Times are the committer times, in milliseconds since the epoch.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from . import gitops
from .transcripts import MeasureError

NO_PHASE = "(no gate passed)"
_FIELD_SEPARATOR = "\x00"  # the `%x00` and `%x01` of the log format; `str.strip()` leaves them, it eats \x1e and \x1f
_RECORD_SEPARATOR = "\x01"
_PHASE_LINE = re.compile(r"^phase: (\S+)(?: -> (\S+)| \(final\))?$", re.MULTILINE)
_START_SUBJECT = re.compile(r"chore\(ccpr\): (\S+) start")
_ENDING_EVENTS = {"close", "abandon"}
_MILLISECOND = timedelta(milliseconds=1)


@dataclass(frozen=True)
class Segment:
    name: str
    start_ms: int
    end_ms: int


@dataclass(frozen=True)
class RunTimeline:
    run: str
    start_ms: int
    end_ms: int
    segments: list  # Segment, in time order; a phase entered twice has two


@dataclass(frozen=True)
class _Event:
    ts_ms: int
    name: str
    body: str


def run_timeline(project_root, run_id):
    """The `RunTimeline` of a run that has ended; `MeasureError` when its start or its end is not in the history."""
    events = _run_events(project_root, run_id)
    starts = [event for event in events if event.name == "start"]
    ends = [event for event in events if event.name in _ENDING_EVENTS]
    if not starts:
        raise MeasureError(f"no start commit of run {run_id} found in the git history")
    if not ends:
        raise MeasureError(f"no close or abandon commit of run {run_id} found in the git history")
    start_ms, end_ms = starts[0].ts_ms, ends[-1].ts_ms
    if end_ms < start_ms:
        raise MeasureError(f"the end commit of run {run_id} is older than its start commit")
    inside = [event for event in events if start_ms <= event.ts_ms <= end_ms]
    return RunTimeline(run_id, start_ms, end_ms, _segments(inside, start_ms, end_ms))


def _run_events(project_root, run_id):
    prefix = f"chore(ccpr): {run_id} "
    output = gitops.run(
        project_root,
        [
            "log",
            "--all",
            # pinned against the user's git configuration (grep.patternType, log.showSignature, i18n.*Encoding)
            "--fixed-strings",
            "--no-show-signature",
            "--encoding=UTF-8",
            f"--grep={prefix}",
            "--format=%cI%x00%s%x00%b%x01",
        ],
    )
    events = []  # newest first: git lists a parent after its child when their times are equal
    for record in output.split(_RECORD_SEPARATOR):
        if not record.strip():
            continue
        committed, subject, body = record.lstrip("\n").split(_FIELD_SEPARATOR, 2)
        if subject.startswith(prefix):
            events.append(_Event(_to_ms(committed), subject[len(prefix) :], body))
    return sorted(reversed(events), key=lambda event: event.ts_ms)


def started_run_ids(project_root):
    """The id of every run that has a start commit (`chore(ccpr): <run> start`) in the history of any ref,
    whether or not its run file still exists. A shallow clone knows only the history it has; a repository
    without commits knows none, and neither does one whose history git cannot read (a ref to a missing
    object): no id counts as taken then, so a broken ref never stops `runs start`.
    """
    try:
        output = gitops.run(
            project_root,
            [
                "log",
                "--all",
                # pinned against the user's git configuration, like `_run_events`
                "--fixed-strings",
                "--no-show-signature",
                "--encoding=UTF-8",
                "--grep=chore(ccpr): ",
                "--format=%s",
            ],
        )
    except gitops.GitError:
        return set()
    return {match.group(1) for subject in output.split("\n") if (match := _START_SUBJECT.fullmatch(subject))}


def _to_ms(iso_time):
    return (datetime.fromisoformat(iso_time) - datetime.fromisoformat("1970-01-01T00:00:00+00:00")) // _MILLISECOND


def _segments(events, start_ms, end_ms):
    phase_lines = [(event, _PHASE_LINE.search(event.body)) for event in events]
    first = next((match.group(1) for _event, match in phase_lines if match), NO_PHASE)
    boundaries = [(event.ts_ms, match.group(2)) for event, match in phase_lines if match and match.group(2)]
    segments, name, began = [], first, start_ms
    for at_ms, entered in boundaries:
        segments.append(Segment(name, began, at_ms))
        name, began = entered, at_ms
    segments.append(Segment(name, began, end_ms))
    return segments
