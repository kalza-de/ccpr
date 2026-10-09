"""Invisible / non-printing character guard.

Run this on raw text *before* the YAML parser: a zero-width or
formatting character is invisible in editors and can silently change a
parse (a U+FFFC right before a `tools:` key dropped the field without
any error).

Flags:
- Unicode general category "Cf" (format characters: zero-width
  space/joiner, BOM, bidi control characters, ...).
- Unicode general categories "Cc" (control), "Co" (private use) and
  "Cs" (surrogate), except the allowed whitespace controls (tab).
- U+FFFC OBJECT REPLACEMENT CHARACTER specifically -- its Unicode
  category is "So" (symbol, other), so it is not covered by the
  category checks above and needs an explicit entry.

Text is split on "\n" only, so newlines are never inspected.
"""

import unicodedata

_FORBIDDEN_CATEGORIES = {"Cf", "Cc", "Co", "Cs"}
_EXTRA_FORBIDDEN_CODEPOINTS = {0xFFFC}
_ALLOWED = {"\t"}


def find_invisible_characters(text):
    """Return a list of (line, column, codepoint) for each disallowed char.

    `line` and `column` are 1-based.
    """
    # Not str.splitlines(): it also breaks on U+2028/U+2029, which would
    # shift line numbers relative to the rest of the pipeline ("\n" only).
    findings = []
    for line_no, line in enumerate(text.split("\n"), start=1):
        for col_no, char in enumerate(line, start=1):
            if char in _ALLOWED:
                continue
            codepoint = ord(char)
            if unicodedata.category(char) in _FORBIDDEN_CATEGORIES or codepoint in _EXTRA_FORBIDDEN_CODEPOINTS:
                findings.append((line_no, col_no, codepoint))
    return findings
