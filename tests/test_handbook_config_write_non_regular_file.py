from pathlib import Path

COMMANDS = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"


def _config_write_result_bullet():
    text = COMMANDS.read_text(encoding="utf-8")
    start = text.index("- The result is validated (including the shipped regulatory packs)")
    end = text.index("\n- A raw `token` in the answers is rejected.", start)
    return " ".join(text[start:end].split())


def test_the_handbook_says_config_write_refuses_a_config_that_is_not_a_regular_file():
    assert "A config that is not a regular file (for example a directory) is refused" in _config_write_result_bullet()


def test_the_handbook_says_nothing_is_written_when_the_config_is_not_a_regular_file():
    assert "is refused and nothing is written, also with `--dry-run`." in _config_write_result_bullet()


def test_the_handbook_still_says_a_symlinked_config_is_refused():
    assert "A symlinked config is refused." in _config_write_result_bullet()
