"""What a run cost, from its transcripts and its engine commits: tokens, tool calls, wall time and active
time, per phase, per agent and in total, for `ccpr runs measure`.

Wall time is the run's window (start commit to close or abandon commit), and per phase the phase's part of it.
Active time is the wall time during which something was going on: the run's transcript entries (user and
assistant entries of the main sessions and all subagents) are put on one timeline, and the gap between two
neighbours counts unless the later one is human input (see `transcripts`, which also leaves out Claude Code's
own bookkeeping entries): only waiting for a human is subtracted. The gaps are clipped to the window, so an entry just outside it still ends a gap that reaches into
it. Time before the first and after the last entry is not counted: nothing shows what happened there. A phase's
active time is the part of the active gaps inside the phase's window, so the phases add up to the total and the
total never exceeds the wall time.

An agent has no window of its own: its active time is the span from its first to its last entry inside the
window, minus the time the run waited for a human, summed over its starts (the main session or one subagent
type may have several; the time between two starts is not counted). The main session's span includes its
waiting for subagents, and agents overlap, so their times do not add up to the total.

Tokens and tool calls belong to the phase containing the message's own time; entries outside the window are cut.
A phase with a time window but no counted message makes the result incomplete, with a warning that names it: its
numbers are missing, not zero.
"""

import os
from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import bindings, runs, runsessions, runtimeline, transcripts
from .transcripts import MeasureError


MAIN_SESSION = "main session"
RECORDED = "recorded"
FOUND_IN_TRANSCRIPT = "found in transcript"

NOT_MEASURED = (
    "Start-up context, and anything before the run's start commit or after its close or abandon commit: "
    "transcript entries outside that window are cut.",
    "Tool run time and waiting for a human are not measured separately: active time subtracts only the gaps "
    "that end with human input (typed text, a `!` or `/` command, the answer to a question).",
    "Waiting on a permission prompt looks like a running tool and counts as active; a machine asleep during a "
    "task counts as active; a background task that runs while the next event is human input counts as waiting.",
    "Time before the first and after the last transcript entry of the run is not counted.",
    "Per-agent active time is each agent's own span without the waiting for a human, summed over its starts; "
    "agents overlap, so they do not add up to the total, and the main session's time includes waiting for its "
    "subagents. An agent has no wall time.",
    "Another run in the same session at the same time is counted in both runs.",
    "Only transcripts on this machine are read: a run handed over between machines is measured in part on each.",
    "A run started before sessions were recorded is matched through `ccpr` calls that name it, or whose "
    "`--json` result carries its id as the `run` field, in the project's transcripts: a session that "
    "continued it without naming it and without `--json` is missed, and so are the item sessions of "
    "an older sprint run.",
    "Token counts are what Claude Code writes into its transcripts, not billing; a tool call is a tool_use "
    "block, counted whether or not it succeeded.",
    "Human input is recognised by the `origin` Claude Code writes; a version that writes none shows its "
    "waiting for a human as active time.",
)


@dataclass
class Figures:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_tokens: int = 0
    cache_read_tokens: int = 0
    tool_calls: int = 0
    active_ms: int = 0

    def add_message(self, message):
        self.input_tokens += message.usage["input_tokens"]
        self.output_tokens += message.usage["output_tokens"]
        self.cache_creation_tokens += message.usage["cache_creation_input_tokens"]
        self.cache_read_tokens += message.usage["cache_read_input_tokens"]
        self.tool_calls += len(message.tool_ids)

    def to_dict(self):
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_read_tokens": self.cache_read_tokens,
            "cache_creation_tokens": self.cache_creation_tokens,
            "tool_calls": self.tool_calls,
            "active_seconds": _seconds(self.active_ms),
        }


@dataclass
class PhaseRow(Figures):
    name: str = ""
    wall_ms: int = 0
    messages: int = 0  # counted assistant messages; not part of the report

    def add_message(self, message):
        super().add_message(message)
        self.messages += 1

    def to_dict(self):
        return {"phase": self.name, "wall_seconds": _seconds(self.wall_ms), **super().to_dict()}


@dataclass
class AgentRow(Figures):
    name: str = ""
    kind: str = "subagent"  # "main" or "subagent"
    starts: int = 0

    def to_dict(self):
        return {"agent": self.name, "kind": self.kind, "starts": self.starts, **super().to_dict()}


@dataclass
class Totals(Figures):
    wall_ms: int = 0

    def to_dict(self):
        return {"wall_seconds": _seconds(self.wall_ms), **super().to_dict()}


@dataclass
class Measurement:
    run: str
    start_ms: int
    end_ms: int
    phases: list
    agents: list
    total: Totals
    sessions: list = field(default_factory=list)  # dicts: id, source, found
    warnings: list = field(default_factory=list)

    @property
    def complete(self):
        return not self.warnings

    def to_dict(self):
        return {
            "run": self.run,
            "complete": self.complete,
            "window": {"start": _iso(self.start_ms), "end": _iso(self.end_ms)},
            "sessions": self.sessions,
            "phases": [row.to_dict() for row in self.phases],
            "agents": [row.to_dict() for row in self.agents],
            "total": self.total.to_dict(),
            "warnings": self.warnings,
            "not_measured": list(NOT_MEASURED),
        }


def _seconds(milliseconds):
    return round(milliseconds / 1000, 3)


def _iso(milliseconds):
    moment = datetime.fromtimestamp(milliseconds / 1000, tz=timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def _overlap(interval, start_ms, end_ms):
    return max(0, min(interval[1], end_ms) - max(interval[0], start_ms))


def _gaps(events, start_ms, end_ms):
    """The gaps between neighbouring entries, clipped to the window, as `(active, waiting)` interval lists."""
    ordered = sorted(events, key=lambda event: event.ts_ms)
    active, waiting = [], []
    for before, after in zip(ordered, ordered[1:]):
        interval = (max(before.ts_ms, start_ms), min(after.ts_ms, end_ms))
        if interval[0] < interval[1]:
            (waiting if after.human else active).append(interval)
    return active, waiting


def compute(run_timeline, result, sources):
    """The `Measurement` of a run's `RunTimeline` from the `Transcripts` read from `sources`."""
    start_ms, end_ms = run_timeline.start_ms, run_timeline.end_ms
    active, waiting = _gaps(result.events, start_ms, end_ms)
    messages = [message for message in result.messages.values() if start_ms <= message.ts_ms <= end_ms]
    phases = _phase_rows(run_timeline, messages, active)
    return Measurement(
        run=run_timeline.run,
        start_ms=start_ms,
        end_ms=end_ms,
        phases=phases,
        agents=_agent_rows(result, sources, messages, waiting, start_ms, end_ms),
        total=_totals(messages, active, start_ms, end_ms),
        warnings=[
            f"no transcript entry was found for phase {row.name}: its numbers are missing, not zero"
            for row in phases
            if row.messages == 0 and row.wall_ms > 0
        ],
    )


def _totals(messages, active, start_ms, end_ms):
    total = Totals(wall_ms=end_ms - start_ms, active_ms=sum(end - begin for begin, end in active))
    for message in messages:
        total.add_message(message)
    return total


def _phase_rows(run_timeline, messages, active):
    segments = run_timeline.segments
    starts = [segment.start_ms for segment in segments]
    rows = {}
    for segment in segments:
        row = rows.setdefault(segment.name, PhaseRow(name=segment.name))
        row.wall_ms += segment.end_ms - segment.start_ms
        row.active_ms += sum(_overlap(gap, segment.start_ms, segment.end_ms) for gap in active)
    for message in messages:
        rows[segments[bisect_right(starts, message.ts_ms) - 1].name].add_message(message)
    return list(rows.values())


def _agent_rows(result, sources, messages, waiting, start_ms, end_ms):
    rows = {}
    for index, source in enumerate(sources):
        times = [event.ts_ms for event in result.events if event.source == index and start_ms <= event.ts_ms <= end_ms]
        if not times:
            continue
        key = (source.kind, source.agent)
        row = rows.get(key)
        if row is None:
            main = source.kind == "main"
            row = rows[key] = AgentRow(name=MAIN_SESSION if main else source.agent, kind=source.kind)
        row.starts += 1
        span = (min(times), max(times))
        row.active_ms += (span[1] - span[0]) - sum(_overlap(gap, *span) for gap in waiting)
        for message in messages:
            if message.source == index:
                row.add_message(message)
    return sorted(rows.values(), key=lambda row: (row.kind != "main", row.name))


@dataclass
class _Session:
    id: str
    origin: str
    files: list  # the main transcript files found for it


def measure_run(project_root, run_id):
    """The `Measurement` of a run that has ended. Reads the run file (a run whose file was removed by `ccpr
    cleanup` is read from the git history alone), the git history, the session notes and the transcripts, and
    writes nothing. `MeasureError` for an open run, a run without a start or an end in the history, no
    transcript at all, or a transcript entry that cannot be counted; a recorded session whose transcript is
    missing only makes the result incomplete (a warning).
    """
    run_state = runs.load_run_or_none(project_root, run_id)
    if run_state is not None and run_state.status == "open":
        raise MeasureError(f"run {run_id} is still open -- measure it once it is closed or abandoned")
    run_timeline = runtimeline.run_timeline(project_root, run_id)
    sessions = _sessions(project_root, run_id)
    sources = _sources(sessions)
    if not sources:
        raise MeasureError(f"no transcript found for run {run_id} (sessions known: {len(sessions)})")
    measurement = compute(run_timeline, transcripts.read_sources(sources), sources)
    measurement.sessions = [{"id": s.id, "source": s.origin, "found": bool(s.files)} for s in sessions]
    measurement.warnings = [
        f"no transcript found for session {s.id} ({s.origin})" for s in sessions if not s.files
    ] + measurement.warnings
    return measurement


def _sessions(project_root, run_id):
    """The sessions of the run, recorded ones first named so; each session once, sorted by id."""
    found = {}
    for session_id in bindings.recorded_sessions(project_root, run_id):
        found[session_id] = _Session(session_id, RECORDED, transcripts.session_files(session_id))
    for path in runsessions.sessions_naming_run(project_root, run_id):
        found.setdefault(path.stem, _Session(path.stem, FOUND_IN_TRANSCRIPT, [])).files.append(path)
    for session in found.values():
        session.files = _distinct_files(session.files)
    return sorted(found.values(), key=lambda session: session.id)


def _distinct_files(paths):
    """`paths` without a second path to a file already listed (another letter case of a directory on a
    case-insensitive file system, a symlinked directory): such a file would be read twice. A file that cannot be
    examined stays, and is told apart by its path."""
    seen, distinct = set(), []
    for path in paths:
        try:
            info = os.stat(path)
            identity = (info.st_dev, info.st_ino)
        except OSError:
            identity = path
        if identity not in seen:
            seen.add(identity)
            distinct.append(path)
    return distinct


def _sources(sessions):
    sources = []
    for session in sessions:
        for path in session.files:
            sources.append(transcripts.Source(path, "main", None))
            sources.extend(transcripts.subagent_sources(path))
    return sources
