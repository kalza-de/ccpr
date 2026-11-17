"""Narrow work-item transitions: each changes one thing, by rule, so a role that
may only ask, resolve, accept or reject is not handed the free setter `item set`.

    ask      any state but done/wont-do -> open, question appended (dated) under `## Open Questions`
    resolve  in-progress -> resolved
    accept   resolved -> done
    reject   resolved -> in-progress, reason appended (dated) under `## Acceptance Log`

Which role may run which is a request in the agent and step texts, not enforced here.
Text only ever goes in as one dated list line at the end of its section, so a
question can neither rewrite the item nor start a heading. The body is read and
written back in two steps; `ask`, `note` and `reject` read the item again before
the write and, if its text changed, append to the fresh text, up to three attempts.
`ask` and `reject` also check the state (and for `ask` the sprint) again on every
read and refuse as on the first read. The run-close note goes through the same
re-read. A change landing between that last read and the write is still lost (a
small window).
"""

import re
from datetime import date

from ..schema.workitem import TERMINAL_STATES
from .workitems import WorkItemKeptChangingError, WorkItemValidationError
from ..schema.sections import (  # noqa: F401 -- re-exported: the section helpers live in `schema.sections`
    ANSWERED_HEADING,
    QUESTIONS_HEADING,
    heading_lines,
    section_bounds,
    section_entries,
)

MAX_TEXT_LENGTH = 2000
WRITE_ATTEMPTS = 3

# Not `## Acceptance`: item bodies use that for the acceptance criteria, and a
# rejection reason must not read as one.
ACCEPTANCE_HEADING = "## Acceptance Log"
NOTES_HEADING = "## Notes"
_OPEN_BOX_RE = re.compile(r"^([ \t]*[-*] )\[ \]", re.MULTILINE)
_MANAGED_HEADINGS = (QUESTIONS_HEADING, ANSWERED_HEADING, ACCEPTANCE_HEADING)


def _clean_text(text, what):
    """`text` as one line; rejects an empty or over-long one."""
    one_line = " ".join(text.split())
    if not one_line:
        raise WorkItemValidationError(f"{what} must not be empty")
    if len(one_line) > MAX_TEXT_LENGTH:
        raise WorkItemValidationError(f"{what} is {len(one_line)} characters long, the limit is {MAX_TEXT_LENGTH}")
    return one_line


def _append_to_section(body, heading, entry):
    """`body` with `entry` at the end of the `heading` section (created at the
    end of the body if missing). Nothing outside that section changes; the
    body's line ending and its trailing-newline state are kept.
    """
    eol = "\r\n" if "\r\n" in body else "\n"
    lines = body.split(eol)
    bounds = section_bounds(lines, heading)
    if bounds is None:
        ends_with_newline = body == "" or body.endswith(eol)
        text = body if ends_with_newline else body + eol
        separator = eol if text.strip() else ""
        tail = eol if ends_with_newline else ""
        return f"{text}{separator}{heading}{eol}{eol}{entry}{tail}"

    start, end = bounds
    last = next((i for i in range(end - 1, start, -1) if lines[i].strip()), start)
    if last == start:
        lines[last + 1 : last + 1] = ["", entry, ""] if end < len(lines) else ["", entry]
    else:
        lines.insert(last + 1, entry)
    return eol.join(lines)


def _entry(text, what, today):
    return f"- {today or date.today().isoformat()}: {_clean_text(text, what)}"


def _check_state(item, item_id, expected, action):
    if item.fields.state != expected:
        raise WorkItemValidationError(
            f"cannot {action} {item_id!r}: it is {item.fields.state!r}, {action} needs {expected!r}"
        )


def _require_state(provider, item_id, expected, action):
    item = provider.get_item(item_id)
    _check_state(item, item_id, expected, action)
    return item


def write_from_fresh_body(provider, item, item_id, build_update, *, check=None, retry_hint="run the command again"):
    """Write `build_update(body)` (keyword arguments of `update_item`) only if the item's text is still the
    one it was built from; otherwise rebuild from the fresh text, at most `WRITE_ATTEMPTS` times.

    `check(item)`, if given, runs on `item` and on every fresh read before anything is written, and
    raises to refuse; it also sees a fresh item whose text did not change. `retry_hint` ends the error
    for an item that kept changing; `None` leaves it out.
    """
    if check is not None:
        check(item)
    for _ in range(WRITE_ATTEMPTS):
        update = build_update(item.body)
        fresh = provider.get_item(item_id)
        if check is not None:
            check(fresh)
        if fresh.body == item.body:
            return provider.update_item(item_id, **update)
        item = fresh
    hint = f"; {retry_hint}" if retry_hint else ""
    raise WorkItemKeptChangingError(
        f"{item_id!r} kept changing during the write ({WRITE_ATTEMPTS} attempts), nothing was written{hint}"
    )


def ask(provider, item_id, text, *, today=None):
    """Record a question on a sprint item and put it back to `open`."""
    entry = _entry(text, "the question", today)
    return write_from_fresh_body(
        provider,
        provider.get_item(item_id),
        item_id,
        lambda body: {"body": _append_to_section(body, QUESTIONS_HEADING, entry), "state": "open"},
        check=lambda item: _check_can_ask(item, item_id),
    )


def _check_can_ask(item, item_id):
    if item.fields.state in TERMINAL_STATES:
        raise WorkItemValidationError(
            f"cannot ask on {item_id!r}: it is {item.fields.state!r}, a finished item takes no more questions"
        )
    if item.fields.sprint is None:
        raise WorkItemValidationError(
            f"cannot ask on {item_id!r}: it is in no sprint, questions belong to sprint items"
        )


def _ends_in_managed_section(body):
    """True if the last heading outside a fence is one whose section ccpr reads."""
    last = None
    for _, line in heading_lines(body.split("\n")):
        if line.startswith(("# ", "## ")):
            last = line.rstrip()
    return last in _MANAGED_HEADINGS


def with_note(body, text, *, today=None):
    """`body` with the dated note appended as `note()` places it."""
    entry = _entry(text, "the note", today)
    old = body.rstrip("\n")
    if old and _ends_in_managed_section(old):
        return f"{old}\n\n{NOTES_HEADING}\n\n{entry}\n"
    return f"{old}\n\n{entry}\n" if old else f"{entry}\n"


def with_ticked_boxes(body):
    """`body` with every line that starts (after blanks) with `- [ ]` or `* [ ]` ticked; nothing else changes."""
    return _OPEN_BOX_RE.sub(r"\1[x]", body)


def note(provider, item_id, text, *, today=None):
    """Append a dated note at the very end of the body, in any state.

    The old body stays in front unchanged except that its trailing newlines
    become exactly one; no field changes. If the body's last heading is
    `## Open Questions`, `## Answered Questions` or `## Acceptance Log`, the
    note would become an entry of that section, so it goes under a new
    `## Notes` heading: the old body, a blank line, `## Notes`, a blank line,
    the entry and a final newline.
    """
    item = provider.get_item(item_id)
    return write_from_fresh_body(provider, item, item_id, lambda body: {"body": with_note(body, text, today=today)})


def resolve(provider, item_id):
    """`in-progress` -> `resolved`: built, reviewed, waiting for acceptance."""
    _require_state(provider, item_id, "in-progress", "resolve")
    return provider.set_state(item_id, "resolved")


def accept(provider, item_id):
    """`resolved` -> `done`."""
    _require_state(provider, item_id, "resolved", "accept")
    return provider.set_state(item_id, "done")


def reject(provider, item_id, reason, *, today=None):
    """`resolved` -> `in-progress`, with the reason recorded under `## Acceptance`."""
    entry = _entry(reason, "the reason", today)
    return write_from_fresh_body(
        provider,
        _require_state(provider, item_id, "resolved", "reject"),
        item_id,
        lambda body: {"body": _append_to_section(body, ACCEPTANCE_HEADING, entry), "state": "in-progress"},
        check=lambda item: _check_state(item, item_id, "resolved", "reject"),
    )
