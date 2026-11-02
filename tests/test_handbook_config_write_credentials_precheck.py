from pathlib import Path

COMMANDS = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"


def _config_write_credentials_bullet():
    text = COMMANDS.read_text(encoding="utf-8")
    start = text.index("- A raw `token` in the answers is rejected.")
    end = text.index("\n- `--dry-run` writes nothing", start)
    return " ".join(text[start:end].split())


def test_the_handbook_says_an_invalid_credentials_file_stops_config_write_before_anything_is_written():
    bullet = _config_write_credentials_bullet()

    assert "delete that entry, then write again." in bullet
    assert (
        "With the `youtrack` provider an invalid credentials file stops `config write` "
        "before anything is written (a dry run too); with the `files` provider it is not read."
    ) in bullet
