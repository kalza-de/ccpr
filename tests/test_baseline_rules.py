"""The baseline rules ccpr ships: `data/baseline/rules.md`, read by the SubagentStart hook."""

import re

from ccpr import saferead
from ccpr.paths import data_root

RULE_RE = re.compile(r"^- (\S+?): (.+)$")


def _rules():
    text = saferead.read_text(data_root() / "baseline" / "rules.md")
    return [m.groups() for line in text.split("\n") if (m := RULE_RE.match(line))]


def test_the_package_ships_exactly_the_baseline_rules_b1_and_b2():
    assert [rule_id for rule_id, _ in _rules()] == ["B1", "B2"]


def test_each_baseline_rule_is_one_sentence_of_at_most_200_characters():
    for rule_id, sentence in _rules():
        assert len(sentence) <= 200, rule_id
        assert sentence.endswith("."), rule_id
        assert ". " not in sentence, rule_id


def test_baseline_rules_are_listed_under_a_must_heading_and_use_no_constitution_ids():
    text = saferead.read_text(data_root() / "baseline" / "rules.md")

    assert "\n## Must\n" in text
    assert not re.search(r"^- C\d+:", text, re.MULTILINE)


def test_b1_forbids_secrets_in_committed_files_and_b2_keeps_personal_data_user_local():
    rules = dict(_rules())

    assert rules["B1"] == "No token, token source or other secret appears in a committed file or commit message."
    assert (
        rules["B2"]
        == "Personal data such as tracker logins stays in user-local files, never in committed config or state."
    )
