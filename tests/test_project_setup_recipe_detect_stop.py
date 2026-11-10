"""The `project-setup` recipe's description of the detect step names the stop
before `ask` while `config detect` reports `config_issues`. The behaviour is
pinned in test_commands_config_cmd.py and the step text in
test_setup_detect_config_issues_texts.py.
"""

from ccpr.paths import data_root

RECIPE = data_root() / "recipes" / "project-setup.md"


def _detect_item():
    text = " ".join(RECIPE.read_text(encoding="utf-8").split())
    start = text.index("1. **detect**")
    return text[start : text.index("2. **ask**", start)]


def test_the_detect_item_says_detect_stops_before_ask_while_config_issues_are_reported():
    assert (
        "While `config detect` reports `config_issues`, the run stops before `ask`."
        in _detect_item()
    )
