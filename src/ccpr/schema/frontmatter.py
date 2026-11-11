"""Frontmatter (`--- YAML ---`) extraction for Markdown documents.

Every Markdown file kind ccpr validates carries YAML frontmatter
followed by a Markdown body. This module only extracts the raw YAML
text and the body; parsing the YAML and mapping it onto a dataclass
happens in `ccpr.schema.loader` / `ccpr.schema.document`.
"""

import dataclasses

_DELIMITER = "---"


class FrontmatterError(Exception):
    """Raised when a document has no well-formed frontmatter block."""


@dataclasses.dataclass
class Frontmatter:
    text: str  # raw YAML source between the fences, not yet parsed
    start_line: int  # 1-based line number of the first YAML line
    body: str  # Markdown content after the closing fence
    body_start_line: int  # 1-based line number of the first body line


def extract_frontmatter(content):
    """Split `content` into its YAML frontmatter and Markdown body.

    Normalises CRLF/CR line endings to LF first: a `---\\r` delimiter
    line must still be recognised as a fence rather than silently
    read as "frontmatter absent", which is what a naive exact-match
    on `"---"` against un-normalised content would do.
    """
    normalised = content.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalised.split("\n")

    if not lines or lines[0] != _DELIMITER:
        raise FrontmatterError("no opening '---' frontmatter fence found on line 1")

    closing_index = None
    for i in range(1, len(lines)):
        if lines[i] == _DELIMITER:
            closing_index = i
            break

    if closing_index is None:
        raise FrontmatterError("no closing '---' frontmatter fence found")

    yaml_text = "\n".join(lines[1:closing_index])
    body = "\n".join(lines[closing_index + 1 :])

    return Frontmatter(
        text=yaml_text,
        start_line=2,
        body=body,
        body_start_line=closing_index + 2,
    )
