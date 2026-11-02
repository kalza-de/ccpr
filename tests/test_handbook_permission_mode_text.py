from pathlib import Path

COMMANDS_HANDBOOK = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"


def _normalised_text() -> str:
    return " ".join(COMMANDS_HANDBOOK.read_text(encoding="utf-8").split())


def test_permission_mode_bullet_records_the_live_check_result():
    text = _normalised_text()

    assert "Claude Code 2.1.316 accepted both values" in text
    assert "not verified here" not in text
