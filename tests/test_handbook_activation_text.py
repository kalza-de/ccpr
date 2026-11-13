"""The handbook sentences added when worktree runs were activated in the shipped `bugfix` recipe, each pinned as
written to the behaviour that makes it true (the tests named beside it). `test_nothing_but_the_pinned_sentences_remains`
strips every pinned sentence from each changed paragraph and expects nothing but markup to be left."""

import re
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
COMMANDS = TESTS.parent / "docs" / "handbook" / "commands.md"

WARN = "test_cli_runs_start_setup_warning.py"

# name -> (paragraph start, paragraph end, [(sentence, behaviour tests joined by " + ")])
PARAGRAPHS = {
    "setup-warning": (
        "- A recipe with `worktree: true` in a project without `commands.setup`",
        "- A work item is validated first",
        [
            (
                "- A recipe with `worktree: true` in a project without `commands.setup` starts all the same.",
                f"{WARN}::test_a_worktree_start_without_commands_setup_starts_and_warns_on_stderr",
            ),
            (
                'The command then prints the warning "the worktree <path> has no environment of its own: this project has no '
                "commands.setup -- if its tests need one (e.g. a virtual environment), add commands.setup with `ccpr config "
                'write`" on stderr,',
                f"{WARN}::test_a_worktree_start_without_commands_setup_starts_and_warns_on_stderr"
                f" + {WARN}::test_the_way_out_of_the_warning_works_through_the_cli_from_the_message_text",
            ),
            (
                "and `--json` has the same text in `warning` instead; the field is left out when there is no warning.",
                f"{WARN}::test_json_carries_the_warning_in_a_field_and_prints_nothing_on_stderr"
                f" + {WARN}::test_with_commands_setup_there_is_no_warning_in_text_or_json",
            ),
            (
                "A recipe without `worktree: true` and a project with `commands.setup` get no warning.",
                f"{WARN}::test_a_recipe_without_a_worktree_has_no_warning_in_text_or_json"
                f" + {WARN}::test_with_commands_setup_there_is_no_warning_in_text_or_json",
            ),
        ],
    ),
}


def _flat(start, end):
    text = COMMANDS.read_text(encoding="utf-8")
    begin = text.index(start)
    return " ".join(text[begin : text.index(end, begin)].split())


def _all_pins():
    return [(name, sentence, refs) for name, (*_rest, pins) in PARAGRAPHS.items() for sentence, refs in pins]


@pytest.mark.parametrize("name, sentence, _refs", _all_pins(), ids=[f"{n}:{s[:32]}" for n, s, _r in _all_pins()])
def test_the_text_says(name, sentence, _refs):
    start, end, _pins = PARAGRAPHS[name]
    assert sentence in _flat(start, end)


def test_nothing_but_the_pinned_sentences_remains():
    left = {}
    for name, (start, end, pins) in PARAGRAPHS.items():
        text = _flat(start, end)
        for sentence, _refs in pins:
            text = text.replace(sentence, " ")
        left[name] = " ".join(re.sub(r"[#`>*-]+", " ", text).split())
    assert left == {name: "" for name in PARAGRAPHS}


def test_every_named_behaviour_test_exists():
    missing = []
    for _name, _sentence, refs in _all_pins():
        for part in (refs or "").split(" + "):
            file_name, _, test_name = part.partition("::")
            if part and not re.search(rf"^def {re.escape(test_name)}\(", (TESTS / file_name).read_text("utf-8"), re.M):
                missing.append(part)
    assert missing == []
