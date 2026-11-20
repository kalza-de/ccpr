"""The handbook and the setup `write` step on the command gaps `config write`
prints, pinned claim by claim. The behaviour is pinned in
test_commands_config_cmd.py.
"""

from pathlib import Path

import pytest

from ccpr.paths import data_root

WRITE = data_root() / "phases" / "setup" / "write.md"
COMMANDS_HANDBOOK = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"


def _fold(text):
    return " ".join(text.split())


def _handbook_bullet():
    text = COMMANDS_HANDBOOK.read_text(encoding="utf-8")
    start = text.index("- `config write` prints a `command gaps:` block")
    return _fold(text[start : text.index("\n- ", start)])


def _write_item_2():
    text = WRITE.read_text(encoding="utf-8")
    start = text.index("2. Once the answers are complete")
    return _fold(text[start : text.index("\n3. ", start)])


HANDBOOK_CLAIMS = [
    pytest.param("`config write` prints a `command gaps:` block", id="prints-block"),
    pytest.param("(`command_gaps` in `--json`, only when there is one)", id="json-key-only-when-set"),
    pytest.param("for each command `config detect` could not find", id="detect-could-not-find"),
    pytest.param("that the written config does not carry;", id="written-config-does-not-carry"),
    pytest.param("a command given in the answers or already in the config is not listed.", id="not-listed-when-set"),
    pytest.param("It is a notice, not an error: the exit code stays `0`.", id="not-an-error"),
]


@pytest.mark.parametrize("claim", HANDBOOK_CLAIMS)
def test_handbook_config_write_states_the_command_gaps(claim):
    assert claim in _handbook_bullet()


WRITE_CLAIMS = [
    pytest.param("A `command gaps:` block in this output", id="block-in-output"),
    pytest.param("names a command the config will not carry;", id="config-will-not-carry"),
    pytest.param("put it into the closing summary.", id="goes-into-summary"),
]


@pytest.mark.parametrize("claim", WRITE_CLAIMS)
def test_write_step_item_2_states_the_command_gaps(claim):
    assert claim in _write_item_2()
