"""Content guards for the shared `specialize` phase: stack knowledge goes into
the agents' own Claude Code project memory (`.claude/agent-memory/<agent>/MEMORY.md`),
written by the orchestrator, between markers, after the human confirmed.

`ccpr check` and the recipe walks validate the schema and the step references;
this file pins what only prose can carry.
"""

from ccpr.paths import data_root
import re
from pathlib import Path

import pytest

import yaml
from ccpr.schema.frontmatter import extract_frontmatter

REPO_ROOT = Path(__file__).resolve().parent.parent
PHASES = data_root() / "phases"
TARGET_AGENTS = ("senior-developer", "code-reviewer", "qa-tester", "debugger", "devops", "security-master")
NOT_TARGETS = ("konzeptor", "business-analyst", "project-planner", "ux-designer", "tech-writer", "pentester", "wingman")
BEGIN = "<!-- ccpr:stack:begin -->"
END = "<!-- ccpr:stack:end -->"


def _text(*parts):
    return data_root().joinpath(*parts).read_text(encoding="utf-8")


def _frontmatter(*parts):
    return yaml.safe_load(extract_frontmatter(_text(*parts)).text)


def test_the_phase_has_an_ask_step_for_the_orchestrator_and_a_facts_step_for_the_architect_and_an_apply_step_for_the_orchestrator():
    assert _frontmatter("phases", "specialize", "manifest.md")["steps"] == ["ask", "facts", "apply"]
    assert _frontmatter("phases", "specialize", "ask.md")["agent"] == "orchestrator"
    assert "outputs" not in _frontmatter("phases", "specialize", "ask.md")
    assert _frontmatter("phases", "specialize", "facts.md")["agent"] == "system-architekt"
    assert _frontmatter("phases", "specialize", "apply.md")["agent"] == "orchestrator"
    assert _frontmatter("phases", "specialize", "manifest.md")["team"] == ["system-architekt"]


def test_facts_writes_the_stack_sheet_with_both_sections_and_a_source_per_fact():
    text = _text("phases", "specialize", "facts.md")

    assert ".ccpr-docs/project/stack.md" in text
    assert "## Facts" in text and "## Agent Rules" in text
    assert "source" in text.lower()
    for agent in TARGET_AGENTS:
        assert agent in text


def test_facts_reads_the_code_in_setup_and_the_architecture_in_the_architecture_phase():
    text = _text("phases", "specialize", "facts.md")

    assert ".ccpr-docs/project/architecture.md" in text
    assert "## Stack" in text
    assert "greenfield" in text


def test_facts_keeps_the_source_discipline_and_allows_nothing_specific():
    text = _text("phases", "specialize", "facts.md")

    assert "verify" in text
    assert "general knowledge" in text
    assert "nothing stack-specific" in text.lower()


def test_facts_does_not_draft_rules_for_agents_that_get_nothing():
    text = _text("phases", "specialize", "facts.md")

    for agent in NOT_TARGETS:
        assert agent not in text


def test_apply_writes_a_marked_block_at_the_top_and_leaves_the_rest_alone():
    text = _text("phases", "specialize", "apply.md")

    assert BEGIN in text and END in text
    assert "top" in text.lower()
    assert "40 lines" in text
    assert ".claude/agent-memory/" in text and "MEMORY.md" in text
    assert "confirm" in text.lower()


def test_apply_commits_by_explicit_path_and_never_names_the_state_dir():
    text = _text("phases", "specialize", "apply.md")

    assert "git add --" in text
    assert "git commit" in text
    assert ".ccpr-docs/project/stack.md" in text
    without_prohibition = re.sub(r"never[^:]*:", "", text)
    assert "git add -A" not in without_prohibition and "git add ." not in without_prohibition
    assert ".ccpr-state" not in text


def _flat(*parts):
    return " ".join(_text(*parts).split())


def test_facts_never_replaces_an_existing_fact_sheet_with_the_greenfield_stub():
    text = _flat("phases", "specialize", "facts.md")

    assert "already has `## Facts`" in text
    assert "not replaced" in text
    assert "no architecture document" in text


def test_apply_stops_and_asks_unless_the_file_has_exactly_one_begin_and_one_end_marker_in_order():
    text = _flat("phases", "specialize", "apply.md")

    assert "exactly one begin marker followed by one end marker" in text
    assert "stop and ask" in text


def test_apply_reads_the_file_first_leaves_a_declined_block_alone_and_keeps_the_block_in_place():
    text = _flat("phases", "specialize", "apply.md")

    assert "Read the file before writing" in text
    assert "existing block is left untouched" in text
    assert "an agent added text above it" in text


def test_apply_in_the_architecture_phase_confirms_the_stack_before_writing_anything():
    apply = _flat("phases", "specialize", "apply.md")
    manifest = _flat("phases", "p3-architecture", "manifest.md")

    assert "confirm the stack in `.ccpr-docs/project/architecture.md`" in apply
    assert "before it writes" in apply
    assert "repeated" in manifest and "failed gate" in manifest


def test_every_target_agent_loads_its_project_memory():
    for agent in TARGET_AGENTS:
        assert _frontmatter("agents", f"{agent}.md")["memory"] == "project"


def test_the_setup_phase_and_the_architecture_phase_reference_the_same_two_steps():
    setup = _frontmatter("phases", "setup", "manifest.md")
    architecture = _frontmatter("phases", "p3-architecture", "manifest.md")

    assert setup["steps"] == [
        "detect",
        "ask",
        "write",
        "check",
        "specialize/ask",
        "specialize/facts",
        "specialize/apply",
        "constitution",
        "commit",
    ]
    assert architecture["steps"] == [
        "architecture",
        "infrastructure",
        "specialize/ask",
        "specialize/facts",
        "specialize/apply",
    ]
    assert "system-architekt" in setup["team"]


def test_the_recipe_entry_of_the_setup_phase_carries_the_architect_in_its_team():
    recipe = _frontmatter("recipes", "project-setup.md")

    assert recipe["phases"] == [{"use": "setup", "team": ["system-architekt"]}]


def test_the_architecture_phase_requires_the_stack_sheet_and_the_humans_confirmation():
    exit_criteria = _frontmatter("phases", "p3-architecture", "manifest.md")["exit"]

    assert exit_criteria[3]["path"] == ".ccpr-docs/project/stack.md"
    assert exit_criteria[3]["sections"] == ["Facts", "Agent Rules"]
    assert exit_criteria[4]["type"] == "manual"
    assert ".ccpr-docs/project/stack.md" in exit_criteria[4]["check"]


def test_the_setup_recipe_asks_the_human_to_confirm_the_memory_blocks_in_its_definition_of_done():
    dod = _frontmatter("recipes", "project-setup.md")["dod"]

    assert [c["type"] for c in dod] == ["artifact", "manual", "manual", "manual", "manual", "artifact"]
    assert ".claude/agent-memory" in dod[4]["check"]


def test_the_handbook_lists_agent_memory_as_tracked_project_content():
    text = (REPO_ROOT / "docs" / "handbook" / "storage.md").read_text(encoding="utf-8")

    assert re.search(r"\| `\.claude/agent-memory/<agent>/MEMORY\.md` \|", text)


@pytest.mark.parametrize("name", ["ask", "facts", "apply", "manifest"])
def test_the_phase_files_carry_no_bare_colon_in_plain_frontmatter_scalars(name):
    frontmatter = extract_frontmatter(_text("phases", "specialize", f"{name}.md")).text

    assert yaml.safe_load(frontmatter)


SEVEN_POINTS = (
    "languages and versions",
    "frameworks and defining libraries",
    "data storage",
    "test, lint and format tools",
    "build, CI and hosting",
    "conventions and no-gos",
    "what is legacy and what is target",
)


def _ask():
    return _flat("phases", "specialize", "ask.md")


def test_ask_names_exactly_the_seven_points():
    text = _ask()

    for point in SEVEN_POINTS:
        assert point in text
    assert "exactly seven points" in text


def test_ask_is_one_round_prefilled_from_detect_in_setup_and_from_the_architecture_in_the_architecture_phase():
    text = _ask()

    assert "One round: all seven points are shown at once" in text
    setup = text[text.index("- In `project-setup`") : text.index("- In `p3-architecture`")]
    architecture = text[text.index("- In `p3-architecture`") : text.index("The human confirms")]
    assert "`ccpr config detect`" in setup
    assert "`.ccpr-docs/project/architecture.md`" not in setup
    assert "`.ccpr-docs/project/architecture.md`" in architecture
    assert "`ccpr config detect`" not in architecture
    assert "confirms everything with one answer or corrects single points" in text


def test_ask_records_dont_know_as_such():
    text = _ask()

    assert '"don\'t know" is a valid answer and is recorded as "don\'t know"' in text


def test_ask_writes_a_stated_section_of_the_stack_sheet_with_the_source_marker():
    text = _ask()

    assert "`## Stated` section of `.ccpr-docs/project/stack.md`" in text
    assert "heading `# Stack` if the file does not exist yet" in text
    assert "each bullet ends with `(stated by the human)`" in text


def test_ask_is_skipped_headless_and_writes_nothing_then():
    text = _ask()
    headless = text[text.index("**Headless.**") :]

    assert "no human to ask" in headless
    assert "nothing is asked and nothing is written" in headless
    assert "the step is done as it is" in headless


def test_facts_keeps_an_existing_stated_section_verbatim_and_writes_around_it():
    text = _flat("phases", "specialize", "facts.md")

    assert "An existing `## Stated` section is kept verbatim" in text
    assert "`## Facts` and `## Agent Rules` are written around it" in text


def test_facts_marks_a_contradiction_between_a_stated_and_a_found_fact():
    text = _flat("phases", "specialize", "facts.md")

    assert "third source" in text
    assert "`contradicts stated: <the stated point>`" in text


def test_facts_keeps_the_greenfield_line_only_if_nothing_was_stated_either():
    text = _flat("phases", "specialize", "facts.md")

    assert "no code, no architecture document and no `## Stated` content" in text


def test_facts_drafts_rules_from_stated_answers_for_a_project_without_code_and_marks_them_planned():
    text = _flat("phases", "specialize", "facts.md")

    paragraph = text[text.index("**No code but stated answers.**") : text.index("**The file.**")]

    assert "No code but stated answers" in text
    assert "write no `## Facts`" in paragraph
    assert "ends with `(planned)`" in text


def test_ask_replaces_only_the_stated_section_on_a_rerun():
    text = _ask()
    rerun = text[text.index("If the file already has a `## Stated` section") :]

    assert "replace only that section" in rerun
    assert "leave every other section as it is" in rerun


def _greenfield_paragraph():
    text = _flat("phases", "specialize", "facts.md")
    return text[text.index("**Greenfield.**") : text.index("**No code but stated answers.**")]


def test_facts_counts_a_stated_section_of_only_dont_know_answers_as_nothing_stated():
    paragraph = _greenfield_paragraph()

    assert 'A `## Stated` section whose points are all "don\'t know" counts as no `## Stated` content' in paragraph
    assert "greenfield applies and no rules are drafted" in paragraph


def test_facts_keeps_the_stated_section_verbatim_next_to_the_greenfield_line():
    paragraph = _greenfield_paragraph()

    assert 'the "don\'t know" answers stay in `## Stated`' in paragraph
    assert "an existing `## Stated` section is kept verbatim next to that line" in paragraph


def test_apply_shows_stated_points_as_the_basis_of_a_draft_when_there_are_no_facts():
    text = _flat("phases", "specialize", "apply.md")

    assert "together with the facts or stated points it rests on" in text


def test_apply_skips_a_greenfield_sheet_also_when_it_keeps_a_stated_section():
    text = _flat("phases", "specialize", "apply.md")
    step = text[text.index("1. Read `.ccpr-docs/project/stack.md`") : text.index("2. Show the human")]
    skip = step[: step.index("In a run of the")]

    assert 'the line "greenfield -- no existing code"' in skip
    assert "(with or without a `## Stated` section)" in skip
    assert "and no `## Agent Rules`" in skip
    assert "skip to step 6" in skip


def _facts_paragraph(start, end=None):
    text = _flat("phases", "specialize", "facts.md")
    return text[text.index(start) : text.index(end) if end else None]


def test_facts_reads_the_stated_section_as_a_third_source_but_not_as_a_verified_fact():
    paragraph = _facts_paragraph("**Source.**", "**Contradictions.**")

    assert "There are three sources." in paragraph
    assert "The third source is the `## Stated` section of `.ccpr-docs/project/stack.md`" in paragraph
    assert 'A stated point is a statement, not a verified fact; "don\'t know" is not a fact either' in paragraph


def test_facts_never_overwrites_a_stated_point_nor_decides_between_it_and_a_found_fact():
    paragraph = _facts_paragraph("**Contradictions.**", "**Greenfield.**")

    assert "write the fact in `## Facts` as usual" in paragraph
    assert "Never overwrite or drop the stated point" in paragraph
    assert "never decide which of the two is right" in paragraph


def test_facts_writes_the_greenfield_stub_with_no_facts_no_rules_and_no_drafts_and_stops():
    paragraph = _greenfield_paragraph()

    assert 'with the heading `# Stack` and the line "greenfield -- no existing code"' in paragraph
    assert "Write no `## Facts`, no `## Agent Rules` and no drafts, and stop" in paragraph


def test_facts_applies_the_stated_answers_rule_only_with_one_answer_other_than_dont_know():
    paragraph = _facts_paragraph("**No code but stated answers.**", "**The file.**")

    assert (
        'no code, no architecture document, a `## Stated` section with at least one answer other than "don\'t know"'
        in paragraph
    )


def test_facts_drafts_the_stated_answers_rules_from_what_was_stated_and_ties_each_to_its_point():
    paragraph = _facts_paragraph("**No code but stated answers.**", "**The file.**")

    assert "draft the `## Agent Rules` from what was stated" in paragraph
    assert "Every such rule is tied to the stated point it rests on" in paragraph
    assert "ends with `(planned)`" in paragraph


def test_facts_does_not_recreate_the_stack_sheet_and_keeps_the_stated_section_byte_for_byte():
    paragraph = _facts_paragraph("**The file.**", "- `## Facts`:")

    assert "is not recreated from scratch" in paragraph
    assert "kept verbatim, byte for byte" in paragraph
    assert "Otherwise create it with the heading `# Stack` and the sections" in paragraph


def test_ask_runs_before_facts_reads_the_code_and_the_architecture_and_is_performed_by_the_orchestrator():
    intro = _ask()[: _ask().index("**Headless.**")]

    assert "before `specialize/facts` reads the code or the architecture document" in intro
    assert "Performed by the orchestrator directly" in intro


def test_ask_has_exactly_seven_points_in_a_fixed_order():
    text = _ask()
    points = text[text.index("**The points.**") : text.index("**One round.**")]

    assert "no more and no fewer" in points
    positions = [points.find(f"{n}. {point}") for n, point in enumerate(SEVEN_POINTS, start=1)]
    assert positions == sorted(positions) and min(positions) >= 0


def test_ask_shows_every_point_prefilled_and_a_point_without_a_source_as_empty():
    text = _ask()
    one_round = text[text.index("**One round.**") : text.index("The human confirms")]
    setup = one_round[one_round.index("- In `project-setup`") : one_round.index("- In `p3-architecture`")]
    architecture = one_round[one_round.index("- In `p3-architecture`") :]

    assert "each prefilled, and the human answers once" in one_round
    assert "A point detection knows nothing about is shown as empty" in setup
    assert "A point it does not state is shown as empty" in architecture


def test_ask_never_fills_a_dont_know_in_from_a_guess_and_asks_no_follow_up_questions():
    text = _ask()
    answers = text[text.index("The human confirms") : text.index("**Writing.**")]

    assert "never filled in from a guess" in answers
    assert "Do not ask follow-up questions; the round is over after the answer" in answers


def test_ask_writes_one_bullet_per_point_in_the_order_of_the_list_and_no_other_file_and_commits_nothing():
    text = _ask()
    writing = text[text.index("**Writing.**") :]

    assert "One bullet per point, in the order above" in writing
    assert "Write no other file" in writing
    assert "this step commits nothing" in writing


def test_facts_lets_the_stated_answers_paragraph_override_the_facts_section_of_the_file_list():
    paragraph = _facts_paragraph("**No code but stated answers.**", "**The file.**")

    assert (
        "This paragraph overrides the `## Facts` section of the list below: "
        "the file then has no `## Facts` section, not even an empty one"
    ) in paragraph


def test_facts_allows_an_agent_rule_without_code_to_be_tied_to_a_stated_point():
    text = _facts_paragraph("- `## Agent Rules`:")
    bullet = text[: text.index("- `senior-developer`")]

    assert "either a stable idiom or tied to a fact above, or, without code, tied to a stated point" in bullet


def test_ask_inserts_a_missing_stated_section_directly_after_the_stack_heading():
    text = _ask()
    writing = text[text.index("**Writing.**") :]
    rerun = writing[writing.index("If the file already has a `## Stated` section") :]

    assert "If the file exists without a `## Stated` section, insert it directly after the `# Stack` heading" in rerun


def test_a_stack_change_in_the_architecture_phase_repeats_ask_facts_and_apply():
    manifest = _flat("phases", "p3-architecture", "manifest.md")
    sentence = manifest[manifest.index("After a failed gate") :]
    sentence = sentence[: sentence.index("Their two exit")]

    assert (
        "After a failed gate that changes the stack, `specialize/ask`, `specialize/facts` and "
        "`specialize/apply` are repeated, `specialize/ask` prefilled from the changed "
        "`.ccpr-docs/project/architecture.md`."
    ) in sentence


def test_apply_repeats_ask_and_facts_first_when_the_human_changes_the_stack():
    text = _flat("phases", "specialize", "apply.md")
    step = text[text.index("In a run of the `p3-architecture` phase") : text.index("2. Show the human")]

    assert "If the human changes the stack, `specialize/ask` and `specialize/facts` are repeated first." in step


def test_facts_leaves_out_rules_on_how_an_agent_behaves_under_ccpr_guards():
    text = _facts_paragraph("- `## Agent Rules`:")
    bullet = text[: text.index("- `senior-developer`")]

    assert "Leave out rules on how an agent behaves under ccpr's guards or limits" in bullet
    assert "for example 'Bash denied unexpectedly: drop the path word'" in bullet
    assert "They are not knowledge about the project's code" in bullet
    assert "belong in ccpr's shipped agent definitions" in bullet
    assert (
        "or they are a ccpr defect. Do not draft such a rule: name it in your result, "
        "so that the orchestrator files it as a work item for ccpr"
    ) in bullet
    assert "(you write only `.ccpr-docs/project/stack.md`)" in bullet


def test_facts_does_not_hold_the_guard_leave_out_sentence_in_the_file_paragraph():
    paragraph = _facts_paragraph("**The file.**", "- `## Facts`:")

    assert "Leave out rules" not in paragraph


def test_project_setup_handbook_facts_bullet_says_guard_rules_are_left_out_of_the_drafts():
    text = " ".join((REPO_ROOT / "docs" / "handbook" / "recipes" / "project-setup.md").read_text().split())
    bullet = text[text.index("- **Facts.**") : text.index("- **Greenfield.**")]

    assert (
        "Rules on how agents live with ccpr's guards or limits are not knowledge about your code "
        "and are left out of the drafts."
    ) in bullet


def test_manifest_says_apply_commits_the_memory_files_only_in_the_architecture_phase():
    manifest = _flat("phases", "specialize", "manifest.md")
    bullet = manifest[manifest.index("- `apply` (orchestrator)") : manifest.index("Targets:")]

    assert "writes each confirmed block into the agent's `MEMORY.md` between markers" in bullet
    assert "in the architecture phase of `software-project`, commits those memory files" in bullet
    assert "in a `project-setup` run the `commit` step of the `setup` phase commits them" in bullet
    assert "markers and commits those memory files" not in bullet
