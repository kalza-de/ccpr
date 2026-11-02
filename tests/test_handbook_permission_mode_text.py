import re
from pathlib import Path

COMMANDS_HANDBOOK = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"
SECTION_HEADING = "### `ccpr config permission-mode`"


def _permission_mode_section() -> str:
    text = COMMANDS_HANDBOOK.read_text(encoding="utf-8")
    start = text.find(SECTION_HEADING)
    assert start != -1, f"section heading {SECTION_HEADING!r} not found"
    next_heading = re.search(r"^##+ ", text[start + len(SECTION_HEADING) :], re.MULTILINE)
    end = len(text) if next_heading is None else start + len(SECTION_HEADING) + next_heading.start()
    section = text[start:end]
    return " ".join(section.split())


def test_permission_mode_bullet_records_the_live_check_result():
    section = _permission_mode_section()

    assert "Claude Code 2.1.316 accepted both values" in section
    assert "in auto mode the `ask` rule for `ccpr decide` still raised the permission prompt" in section
    assert "2026-11-02" in section
    assert "The `ask` rule for `ccpr config permission-mode` itself was not part of this check" in section
    assert "not verified here" not in section
