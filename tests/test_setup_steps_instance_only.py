"""The setup steps and the project-setup recipe offer the instance form only:
the tracker host goes to the user-local credentials file, never to
`ccpr.config.yml`. Each changed rule sentence is pinned on its own paragraph
(the slice from its start marker to the next blank line, the next list bullet
or an explicit end marker), so a sentence cannot drift away unseen.
"""

import re

import yaml

from ccpr.paths import data_root

ASK = data_root() / "phases" / "setup" / "ask.md"
WRITE = data_root() / "phases" / "setup" / "write.md"
RECIPE = data_root() / "recipes" / "project-setup.md"

_PARAGRAPH_END = re.compile(r"\n\n|\n- \*\*")


def _slice(path, start, end=None):
    """The whitespace-normalised text from `start` to `end`, or to the end of
    its paragraph or list bullet when no `end` is given.
    """
    text = path.read_text(encoding="utf-8")
    assert text.count(start) == 1, f"{path.name}: marker {start!r} must occur exactly once"
    begin = text.index(start)
    if end is not None:
        stop = text.index(end, begin)
    else:
        match = _PARAGRAPH_END.search(text, begin + len(start))
        stop = match.start() if match else len(text)
    return " ".join(text[begin:stop].split())


def test_ask_names_an_instance_and_keeps_the_base_url_out_of_the_config():
    paragraph = _slice(ASK, "**Part 2: `youtrack` only, one free-text block.**")

    assert "an instance name of the human's choosing" in paragraph
    assert "which goes only to the user-local credentials file, never to `ccpr.config.yml`" in paragraph
    assert "tracker hosts are usually not public" in paragraph
    assert "public repository" not in paragraph


def test_ask_says_the_repo_config_holds_the_instance_not_a_base_url():
    paragraph = _slice(ASK, "**Part 2: `youtrack` only, one free-text block.**")

    assert "the repo config holds `instance`, `project`, the maps" in paragraph
    assert "`base_url` (or `instance`)" not in paragraph


def test_ask_records_the_instance_and_the_credentials_base_url():
    paragraph = _slice(ASK, "`youtrack` needs a `type_map`")

    assert "record `instance`, the base URL for the credentials file, `project`, the token source" in paragraph
    assert "(or `instance`" not in paragraph


def test_write_names_the_tracker_by_instance_and_puts_the_host_in_the_credentials_answer():
    paragraph = _slice(WRITE, "**Instance only.**")

    assert "The tracker is named by `instance: <name>`" in paragraph
    assert "`youtrack_credentials` carries `base_url: <url>` next to its token source" in paragraph
    assert "writes only the name into `ccpr.config.yml`" in paragraph


def test_write_says_a_base_url_in_the_config_and_a_url_keyed_credentials_entry_are_refused():
    paragraph = _slice(WRITE, "**No `base_url` in the config.**")

    assert "A `base_url` in the `youtrack` block is refused" in paragraph
    assert "a user-local credentials file with an entry keyed by a URL" in paragraph
    assert "delete that entry, then write again with `instance`" in paragraph


def test_write_credentials_step_files_the_base_url_with_the_credentials():
    item = _slice(WRITE, "a. Write the answers without the maps", end="b. Run `ccpr config propose-mappings")

    assert "with `youtrack_credentials` (its `base_url` too)" in item
    assert "instance form" not in item


def test_write_example_has_an_instance_in_the_config_and_the_base_url_in_the_credentials():
    fences = re.findall(r"```yaml\n(.*?)```", WRITE.read_text(encoding="utf-8"), re.S)
    example = yaml.safe_load(fences[0])

    assert example["work_items"]["youtrack"]["instance"] == "tracker-1"
    assert "base_url" not in example["work_items"]["youtrack"]
    assert example["youtrack_credentials"]["base_url"] == "https://youtrack.example.com"


def test_recipe_rule_says_the_config_carries_the_instance_and_refuses_a_base_url():
    bullet = _slice(RECIPE, "- **A youtrack token source never goes into `ccpr.config.yml`.**")

    assert "`youtrack` block carries `instance`, `project`" in bullet
    assert "under the `instance` name together with the `base_url` the answers give" in bullet
    assert (
        "A `base_url` in the `youtrack` block is refused, so the committed config never names the tracker host."
        in bullet
    )
    assert "(or `instance`)" not in bullet


def test_no_step_text_offers_a_second_form():
    for path in (ASK, WRITE, RECIPE):
        text = " ".join(path.read_text(encoding="utf-8").split()).lower()
        assert "instance form" not in text, path.name
        assert "(or `instance`" not in text, path.name
