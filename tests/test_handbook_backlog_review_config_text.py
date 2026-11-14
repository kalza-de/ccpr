"""What the storage handbook says about the `backlog_review` config section.

Each claim names the behaviour test that backs it:

- default `true`, key and section unset:
  test_schema_config.py::test_backlog_review_asks_without_milestone_when_the_section_is_unset
  test_schema_config.py::test_backlog_review_asks_without_milestone_when_the_key_is_unset
- "In a released milestone" is still checked with the switch off: the `assign` text row
  "The cases **In a released milestone**, **Without an epic** and **Under a closed epic** are checked as before."
  in test_texts_backlog_review_recipe.py::test_backlog_review_text_claim
- non-boolean value and another key make the config invalid:
  test_schema_config.py::test_backlog_review_rejects_a_non_bool_ask_without_milestone
  test_schema_config.py::test_backlog_review_rejects_an_unknown_key
- left out while default, written as `false`:
  test_commands_config_cmd.py::test_render_config_yaml_leaves_backlog_review_out_while_it_has_its_default
  test_commands_config_cmd.py::test_render_config_yaml_writes_backlog_review_when_ask_without_milestone_is_false
"""

from pathlib import Path

STORAGE = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "storage.md"


def _paragraph():
    text = " ".join(STORAGE.read_text(encoding="utf-8").split())
    start = text.index("`ccpr.config.yml` takes one optional section")
    end = text.index("they do not know.", start) + len("they do not know.")
    return text[start:end]


def test_the_paragraph_names_the_section_the_key_and_its_default():
    assert (
        "one optional section for the `backlog-review` recipe, `backlog_review`, with one key, "
        "`ask_without_milestone` (a boolean, default `true`)."
    ) in _paragraph()


def test_the_paragraph_says_false_switches_off_only_the_without_a_milestone_question():
    assert (
        'Set to `false`, it switches off the "Without a milestone" question of the `assign` step, '
        'while "In a released milestone" is still checked.'
    ) in _paragraph()


def test_the_paragraph_says_a_wrong_value_or_key_makes_the_config_invalid():
    assert ("A non-boolean value or another key under `backlog_review` makes the config invalid.") in _paragraph()


def test_the_paragraph_says_the_default_is_not_written_and_why():
    assert (
        "`ccpr config write` leaves the section out while the key has its default and writes "
        "`backlog_review:` with `ask_without_milestone: false` otherwise, because older ccpr versions "
        "reject a key they do not know."
    ) in _paragraph()
