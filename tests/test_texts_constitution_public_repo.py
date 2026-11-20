"""The `constitution` setup step takes the public-repo answer from `ask`, asks one optional extras question and, on
a re-run, proposes dropping rules that only repeat the baseline. Each claim is pinned by presence, flattened
whitespace, on the file that makes it.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "src" / "ccpr" / "data"
CONSTITUTION = DATA / "phases" / "setup" / "constitution.md"
ASK = DATA / "phases" / "setup" / "ask.md"
RECIPE = DATA / "recipes" / "project-setup.md"
HANDBOOK = ROOT / "docs" / "handbook" / "recipes" / "project-setup.md"

CANDIDATE = (
    "No hostname, IP address, URL or port of internal infrastructure appears in a committed file or commit message."
)


def _flat(path):
    return " ".join(path.read_text(encoding="utf-8").split())


def _between(text, start, end):
    head = text.index(start)
    return text[head : text.index(end, head)]


def _step4():
    return _between(_flat(CONSTITUTION), "4. Ask two things", " 5. Confirm each rule")


def _step2():
    return _between(_flat(CONSTITUTION), "2. Read `.claude/rules/constitution.md`", " 3. Derive candidates")


def test_front_paragraph_says_reviews_check_the_baseline_and_the_must_rules():
    assert "check that no baseline rule and no Must rule is broken" in _flat(CONSTITUTION)


def test_step_1_says_the_constitution_holds_the_public_repo_answer_and_own_rules_on_top_of_the_baseline():
    text = _flat(CONSTITUTION)

    assert (
        "The constitution holds what **this project** decides on top of the baseline: the answer to whether the "
        "repository is public, and any rules of its own."
    ) in text


def test_step_1_no_longer_lists_hosting_licence_and_security_topics():
    assert "where data may live" not in _flat(CONSTITUTION)


def test_step_2_compares_existing_must_rules_with_the_baseline_file():
    assert (
        "Compare each existing Must rule with the baseline rules B1 and B2 in the package's "
        "`src/ccpr/data/baseline/rules.md`."
    ) in _step2()


def test_step_2_shows_a_rule_that_only_repeats_the_baseline_with_a_drop_proposal():
    assert (
        'A rule that only repeats a baseline rule is shown with the proposal "drop it, the baseline already covers it".'
    ) in _step2()


def test_step_2_never_drops_a_rule_by_itself_and_leaves_the_decision_to_step_5():
    assert "This step never drops a rule by itself: the human decides in step 5." in _step2()


def test_step_2_says_a_dropped_id_is_never_reused():
    assert "A dropped id is never reused." in _step2()


def test_step_4_asks_two_things_not_three_fixed_questions():
    text = _flat(CONSTITUTION)

    assert "three fixed questions" not in text
    assert "4. Ask two things, in this order, with the matching candidates from step 3 beside them:" in text


def test_step_4_takes_the_public_repo_answer_from_the_ask_selection_round():
    assert (
        'Take the answer from the `ask` step\'s selection round (its "Public repo" answer, kept only in this '
        "conversation)."
    ) in _step4()


def test_step_4_asks_the_public_repo_question_only_when_the_conversation_has_no_answer():
    assert (
        "Only if the conversation holds none (this step run alone, or a re-run in a new conversation), ask it here as an interactive "
        "selection."
    ) in _step4()


def test_step_4_offers_the_public_repo_choice_as_resulting_states():
    assert 'with the options "Public repository" and "Not public".' in _step4()


def test_step_4_yes_proposes_exactly_the_candidate_rule_as_must():
    assert f'Yes proposes one candidate rule, as Must: "{CANDIDATE}"' in _step4()


def test_step_4_confirms_the_proposed_rule_in_step_5():
    assert "It is confirmed in step 5 like any other rule." in _step4()


def test_step_4_no_proposes_nothing_because_an_internal_project_may_use_internal_urls():
    assert "No proposes no rule: an internal project may configure internal URLs." in _step4()


def test_step_4_rerun_shows_an_existing_covering_must_rule_and_proposes_no_second_one():
    assert (
        "On a re-run, if an existing Must rule already covers internal hostnames, IP addresses, URLs or ports, "
        "show it and propose no second rule."
    ) in _step4()


def test_step_4_extras_is_one_optional_question():
    assert "**Extras.** One optional question: whether this project needs rules of its own" in _step4()


def test_step_4_extras_defaults_to_no_extra_rules_in_one_click():
    assert 'with "No extra rules" (the default, one click) and "Add a rule"' in _step4()


def test_step_4_add_a_rule_takes_the_rule_as_free_text():
    assert '"Add a rule" is followed by the rule as free text.' in _step4()


def test_step_4_shows_the_step_3_candidates_beside_the_extras_question():
    assert "Show the candidates from step 3 beside it." in _step4()


def test_step_4_sends_each_named_rule_to_step_5_and_writes_nothing_unconfirmed():
    step4 = _step4()

    assert "Each rule the human names goes into step 5." in step4
    assert "Nothing is written that the human did not confirm." in step4


def test_step_5_covers_the_proposed_rule_the_extras_and_the_drop_proposals():
    assert ("This covers the rule proposed in 4a, the rules named in 4b and the drop proposals of step 2.") in _flat(
        CONSTITUTION
    )


def test_step_5_no_longer_forbids_asking_about_secrets_and_personal_data():
    assert "Do not ask about secrets" not in _flat(CONSTITUTION)


def test_constitution_step_refers_to_the_answer_ask_keeps_only_in_the_conversation():
    ask_bullet = _between(_flat(ASK), "- **Public repo**", "- **Regulatory**")

    assert "it is kept only in this conversation" in ask_bullet
    assert "the `constitution` step uses it" in ask_bullet
    assert "kept only in this conversation" in _flat(CONSTITUTION)
    assert '"Public repo"' in _flat(CONSTITUTION)


def test_recipe_step_8_takes_the_answer_asks_one_extras_question_and_proposes_baseline_drops():
    recipe = _flat(RECIPE)

    assert (
        "takes the public-repo answer from `ask`, asks one optional extras question, and on a re-run proposes "
        "dropping rules that repeat the baseline"
    ) in recipe
    assert "three fixed questions" not in recipe


def test_handbook_step_table_names_the_public_repo_answer_extras_and_confirmation():
    assert (
        "| Answer the public-repo question (unless already answered), optionally add rules, confirm each rule |"
    ) in _flat(HANDBOOK)


def test_handbook_constitution_section_describes_the_public_repo_question():
    section = _between(_flat(HANDBOOK), "## The constitution step", "## How it ends")

    assert (
        'It then takes your answer to "Public repo" from the `ask` step, and asks it only if there is none.'
    ) in section
    assert f'A yes proposes the rule "{CANDIDATE}" as Must; a no proposes none.' in section


def test_handbook_constitution_section_describes_the_optional_extras_question():
    section = _between(_flat(HANDBOOK), "## The constitution step", "## How it ends")

    assert 'It asks one optional question for rules of your own: "No extra rules" is the default.' in section


def test_handbook_constitution_section_says_a_rerun_proposes_dropping_baseline_duplicates():
    section = _between(_flat(HANDBOOK), "## The constitution step", "## How it ends")

    assert (
        "On a re-run it proposes dropping a rule that only repeats a baseline rule; you decide, and the id is "
        "never reused."
    ) in section


def test_handbook_rerun_line_says_baseline_duplicates_are_proposed_not_removed_by_themselves():
    assert ("A rule that only repeats a baseline rule is proposed for removal, never removed by itself.") in _flat(
        HANDBOOK
    )


def test_handbook_public_repo_row_says_the_constitution_step_uses_it():
    row = _between(_flat(HANDBOOK), "| Public repo |", "| Regulatory |")

    assert "used by the `constitution` step" in row
    assert "not acted on" not in row


def test_step_2_names_no_rule_ids_of_this_repository_as_an_example():
    assert "This repository's" not in _step2()
    assert "C1 and C5" not in _step2()
    assert "are the example" not in _step2()


def test_step_4_asks_the_public_repo_question_as_an_interactive_selection():
    assert "ask it here as an interactive selection." in _step4()


def test_step_4_asks_the_extras_question_as_a_selection():
    assert "beyond the baseline and the public-repo answer, as a selection with" in _step4()


def test_handbook_constitution_intro_names_the_public_repo_answer_and_own_rules():
    section = _between(_flat(HANDBOOK), "## The constitution step", "## How it ends")

    assert "the answer to whether the repository is public, and any rules of your own." in section
