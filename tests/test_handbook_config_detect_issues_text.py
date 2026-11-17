"""The handbook's `ccpr config detect` clause on `config_issues`, pinned claim
by claim. The behaviour is pinned in test_commands_config_cmd.py.
"""

from pathlib import Path

import pytest

COMMANDS_HANDBOOK = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "commands.md"


def _clause():
    text = " ".join(COMMANDS_HANDBOOK.read_text(encoding="utf-8").split())
    start = text.index("symlink; ")
    return text[start : text.index("### `ccpr config write`", start)]


HANDBOOK_CLAIMS = [
    pytest.param("if it is not a valid config,", id="not-a-valid-config"),
    pytest.param("`--json` lists each problem under `config_issues`", id="json-lists-each-problem"),
    pytest.param("(left out when there is none)", id="left-out-when-none"),
    pytest.param("the text output prints one `config issue:` line per problem.", id="text-line-per-problem"),
    pytest.param("A symlinked `ccpr.config.yml` is always reported as a config issue,", id="symlink-always-an-issue"),
    pytest.param("also when its target is a valid config,", id="also-for-a-valid-target"),
    pytest.param(
        "because `config show`, `config write`, `config propose-mappings` and `config pin-version` refuse a symlink.",
        id="four-config-commands-refuse-a-symlink",
    ),
]


@pytest.mark.parametrize("claim", HANDBOOK_CLAIMS)
def test_handbook_config_detect_states(claim):
    assert claim in _clause()


def test_handbook_config_detect_no_longer_says_validity_is_unchecked():
    assert "is not checked here" not in _clause()
