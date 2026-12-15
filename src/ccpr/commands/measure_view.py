"""The text rendering of `ccpr runs measure`: three tables and the list of what is not measured. Every value
from outside (a phase name from a commit, an agent type from a transcript's meta file, a session id) is
sanitised for the terminal."""

from ..engine.measure import NOT_MEASURED
from ..text_safety import sanitize_for_terminal

_FIGURE_HEADERS = ("active", "input", "output", "cache read", "cache creation", "tool calls")


def duration(milliseconds):
    seconds = round(milliseconds / 1000)
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def _figures(row):
    return (
        duration(row.active_ms),
        str(row.input_tokens),
        str(row.output_tokens),
        str(row.cache_read_tokens),
        str(row.cache_creation_tokens),
        str(row.tool_calls),
    )


def _table(headers, rows):
    widths = [max(len(cell) for cell in column) for column in zip(headers, *rows)]
    lines = ["  ".join(cell.ljust(width) for cell, width in zip(line, widths)).rstrip() for line in (headers, *rows)]
    return lines


def render_text(measurement):
    """The report as lines: header, a warning when incomplete, per phase, per agent, total, not measured."""
    lines = [
        f"Run {sanitize_for_terminal(measurement.run)}",
        "Sessions: "
        + ", ".join(
            f"{sanitize_for_terminal(s['id'])} ({s['source']}{'' if s['found'] else ', transcript missing'})"
            for s in measurement.sessions
        ),
    ]
    lines += [f"Incomplete: {sanitize_for_terminal(warning)}" for warning in measurement.warnings]
    lines += ["", "Per phase"]
    lines += _table(
        ("phase", "wall", *_FIGURE_HEADERS),
        [(sanitize_for_terminal(r.name), duration(r.wall_ms), *_figures(r)) for r in measurement.phases],
    )
    lines += ["", "Per agent (active time only; agents overlap)"]
    lines += _table(
        ("agent", "starts", *_FIGURE_HEADERS),
        [(sanitize_for_terminal(r.name), str(r.starts), *_figures(r)) for r in measurement.agents],
    )
    total = measurement.total
    lines += ["", "Total"]
    lines += _table(("", "wall", *_FIGURE_HEADERS), [("run", duration(total.wall_ms), *_figures(total))])
    lines += ["", "Not measured"]
    lines += [f"- {item}" for item in NOT_MEASURED]
    return lines
