"""What the storage handbook says about engine state that git ignores."""

import re
from pathlib import Path

STORAGE = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "storage.md"


def _written_and_committed_section():
    text = STORAGE.read_text(encoding="utf-8")
    heading = "### Written and committed by the engine"
    start = text.index(heading)
    body = start + len(heading)
    end = body + re.search(r"^#{1,3} ", text[body:], re.MULTILINE).start()
    return " ".join(text[start:end].split())


def _ignored_sentence():
    section = _written_and_committed_section()
    start = section.index("If git ignores")
    return section[start : section.index(".", section.index("commits nothing", start)) + 1]


def test_the_sentence_says_which_ignored_paths_it_is_about():
    assert "If git ignores a path ccpr is about to commit under `.ccpr-state/`" in _ignored_sentence()


def test_the_sentence_names_the_git_info_exclude_file_as_a_source_of_the_rule():
    assert "also through `.git/info/exclude`" in _ignored_sentence()


def test_the_sentence_names_a_global_excludes_file_as_a_source_of_the_rule():
    assert "or a global excludes file" in _ignored_sentence()


def test_the_sentence_says_the_command_stops_with_exit_1():
    assert "the command stops with exit `1`" in _ignored_sentence()


def test_the_sentence_says_the_path_and_the_ignore_rule_are_named():
    assert "names the path and the ignore rule" in _ignored_sentence()


def test_the_sentence_says_nothing_is_committed():
    assert _ignored_sentence().endswith("and commits nothing.")


def test_the_section_says_the_refusal_holds_also_when_there_is_nothing_new_to_commit():
    section = _written_and_committed_section()
    sentence = _ignored_sentence()

    assert (
        section.index(sentence) + len(sentence)
        == section.index("This holds also when the command has nothing new to commit.") - 1
    )
