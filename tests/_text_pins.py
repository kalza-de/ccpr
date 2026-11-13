"""Find the block of a document that a pin covers (not collected by pytest itself): the block is a table row, the
`check:` text of a manifest criterion, or the paragraph or list item that holds a line. A pin test lists every
sentence of the block, so a sentence that is added or changed without its pin fails the test.
"""

import re
from pathlib import Path

_LIST_ITEM = re.compile(r"^\s*(?:[-*]|\d+\.)\s+")


def _indent(line):
    return len(line) - len(line.lstrip())


def block_lines(lines, n):
    """The lines of the block that holds line index `n`."""
    line = lines[n]
    if line.lstrip().startswith("|"):
        return [line]
    if lines[0] == "---":
        closing = lines.index("---", 1)
        if n < closing:
            start = n
            while start > 0 and not lines[start].lstrip().startswith("check:"):
                start -= 1
            end = start
            while end + 1 < closing and _indent(lines[end + 1]) >= 6 and lines[end + 1].strip():
                end += 1
            return lines[start + 1 : end + 1]
    start = n
    while start > 0 and lines[start - 1].strip() and lines[start - 1] != "---":
        start -= 1
    end = n
    while end + 1 < len(lines) and lines[end + 1].strip():
        end += 1
    item_starts = [i for i in range(start, end + 1) if _LIST_ITEM.match(lines[i])]
    if not item_starts:
        return lines[start : end + 1]
    before = [i for i in item_starts if i <= n]
    first = before[-1] if before else start
    after = [i for i in item_starts if i > n]
    last = (after[0] - 1) if after else end
    if not before:
        last = item_starts[0] - 1
    return lines[first : last + 1]


def flat_block(lines):
    text = " ".join(" ".join(line.split()) for line in lines)
    return _LIST_ITEM.sub("", text, count=1).strip()


def first_line(lines):
    return _LIST_ITEM.sub("", lines[0], count=1).strip()


def find_block(path, first, nth=0):
    """The flattened block whose first line (list marker removed) is `first`; the `nth` such line."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    hits = [i for i, line in enumerate(lines) if _LIST_ITEM.sub("", line, count=1).strip() == first]
    assert len(hits) > nth, f"{first!r} is not in {path}"
    return flat_block(block_lines(lines, hits[nth]))
