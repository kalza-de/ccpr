"""What the handbook says `ccpr config detect` counts as an existing config."""

from pathlib import Path

COMMANDS = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"


def _detect_section():
    text = COMMANDS.read_text(encoding="utf-8")
    start = text.index("### `ccpr config detect`")
    end = text.index("### `ccpr config write`", start)
    return " ".join(text[start:end].split())


def test_config_detect_entry_says_anything_under_the_config_name_counts_as_existing():
    assert (
        "Anything under the name `ccpr.config.yml` counts as an existing config, "
        "also a directory or a dangling symlink; whether it is valid is not checked here."
    ) in _detect_section()
