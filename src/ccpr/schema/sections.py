"""Reading the sections of a work item's Markdown body.

A ticket keeps its questions under `## Open Questions`; when a human answers one,
the entry moves to `## Answered Questions` (`- <date>: <question> -- Answer: <text>`).
Only `## Open Questions` entries count anywhere: the next-item reasons, the runner's
question count, the plan, and the refusal to set an item `ready`. Headings inside
fenced code blocks are not headings.
"""

QUESTIONS_HEADING = "## Open Questions"
ANSWERED_HEADING = "## Answered Questions"


def heading_lines(lines):
    """`(index, line)` of every line outside a fenced code block, so a heading
    written inside a fence is neither a section start nor a section end.
    """
    fence = None
    for index, line in enumerate(lines):
        stripped = line.strip()
        if fence is None and stripped.startswith(("```", "~~~")):
            fence = stripped[:3]
        elif fence is not None and stripped.startswith(fence):
            fence = None
        elif fence is None:
            yield index, line


def section_bounds(lines, heading):
    """`(start, end)` line indexes of the `heading` section (heading line, and
    the next heading or the end), or `None` if the body has no such section.
    """
    headings = [(i, line) for i, line in heading_lines(lines) if line.startswith(("# ", "## "))]
    start = next((i for i, line in headings if line.rstrip() == heading), None)
    if start is None:
        return None
    return start, next((i for i, _ in headings if i > start), len(lines))


def section_entries(body, heading):
    """The list lines (`- ...`) of the `heading` section of `body`, in order."""
    lines = body.replace("\r\n", "\n").split("\n")
    bounds = section_bounds(lines, heading)
    if bounds is None:
        return []
    start, end = bounds
    return [line for line in lines[start + 1 : end] if line.startswith("- ")]


