"""Neutralise terminal control sequences in tracker-sourced text before
it reaches a human-readable (non-JSON) print.

Work-item fields (title, body, source, milestone/parent names, error
text echoed from the tracker) are controlled by whoever can edit the
tracker, not by the CLI operator. Raw ANSI/OSC/CSI sequences (e.g.
`"\\x1b]0;pwned\\x07"` spoofing the terminal title, `"\\x1b[2K"` erasing a
line) must not reach the terminal verbatim.

Lives at package top level because both `ccpr.commands` (printing) and
`ccpr.engine.workitems.http` (tracker error text) need it, and `engine`
must not import from `commands`.

`--json` output needs no sanitising: `json.dumps()` with the default
`ensure_ascii=True` escapes every control character as `\\uXXXX`.

Control bytes are replaced by a visible escape (`\\x1b`) rather than
`?`: equally safe, but the neutralised byte stays visible for debugging.
"""

# C0, DEL and C1 controls, plus the format/separator characters that hide or
# reorder text: zero-width marks and directional marks (U+200B-U+200F), line and
# paragraph separators and bidi embeddings/overrides (U+2028-U+202E), bidi
# isolates (U+2066-U+2069), the BOM (U+FEFF) and the Unicode tag characters.
# The single definition: `ccpr.hooks.context` builds its stripping regex from it.
_UNSAFE_RANGES = (
    (0x00, 0x1F),
    (0x7F, 0x9F),
    (0x200B, 0x200F),
    (0x2028, 0x202E),
    (0x2066, 0x2069),
    (0xFEFF, 0xFEFF),
    (0xE0000, 0xE007F),
)
INVISIBLE_CODEPOINTS = frozenset(cp for low, high in _UNSAFE_RANGES for cp in range(low, high + 1))


def _escape(codepoint):
    if codepoint <= 0xFF:
        return f"\\x{codepoint:02x}"
    if codepoint <= 0xFFFF:
        return f"\\u{codepoint:04x}"
    return f"\\U{codepoint:08x}"


def _is_surrogate(codepoint):
    return 0xD800 <= codepoint <= 0xDFFF


def _escape_surrogate(codepoint):
    """A surrogateescape code point (U+DC80-U+DCFF) stands for one raw byte of
    a name that is not UTF-8 and shows as that byte, `\\xHH`; any other lone
    surrogate shows as `\\uXXXX`. Neither can be encoded to UTF-8 as it is.
    """
    if 0xDC80 <= codepoint <= 0xDCFF:
        return f"\\x{codepoint - 0xDC00:02x}"
    return f"\\u{codepoint:04x}"


def sanitize_for_terminal(text, *, multiline=False):
    """`text` with every C0 control character, DEL (0x7F) and C1 control
    character (0x80-0x9F) replaced by a visible `\\xHH` escape.

    A lone surrogate never passes through (see `_escape_surrogate`).

    Single-line fields (`multiline=False`, the default) also lose
    `"\\n"`: an embedded newline would let a title spoof extra lines.
    With `multiline=True` (a Markdown body) `"\\t"` and `"\\n"` stay.
    `"\\r"` is never kept: it is a line-overwrite primitive.

    `None` passes through unchanged.
    """
    if text is None:
        return text

    keep = {"\t", "\n"} if multiline else set()
    out = []
    for ch in text:
        codepoint = ord(ch)
        if ch in keep:
            out.append(ch)
        elif codepoint in INVISIBLE_CODEPOINTS:
            out.append(_escape(codepoint))
        elif _is_surrogate(codepoint):
            out.append(_escape_surrogate(codepoint))
        else:
            out.append(ch)
    return "".join(out)
