"""Guard test: .gitattributes enforces LF line endings.

Frontmatter (YAML headers in phase/agent docs) breaks in subtle ways
when CRLF sneaks in on a Windows checkout. .gitattributes must force
eol=lf for all text files.
"""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_gitattributes_forces_lf_line_endings_for_all_text_files():
    content = (REPO_ROOT / ".gitattributes").read_text(encoding="utf-8")

    lines = [line.strip() for line in content.splitlines() if line.strip()]

    assert any(
        line.startswith("*") and "text=auto" in line and "eol=lf" in line
        for line in lines
    )
