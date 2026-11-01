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

    assert "docs/project/stack.md" in text
    assert "## Facts" in text and "## Agent Rules" in text
    assert "source" in text.lower()
    for agent in TARGET_AGENTS:
        assert agent in text


def test_facts_reads_the_code_in_setup_and_the_architecture_in_the_architecture_phase():
    text = _text("phases", "specialize", "facts.md")

    assert "docs/project/architecture.md" in text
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
    assert "docs/project/stack.md" in text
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

    assert "confirm the stack in `docs/project/architecture.md`" in apply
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
    assert architecture["steps"] == ["architecture", "infrastructure", "specialize/ask", "specialize/facts", "specialize/apply"]
    assert "system-architekt" in setup["team"]


def test_the_recipe_entry_of_the_setup_phase_carries_the_architect_in_its_team():
    recipe = _frontmatter("recipes", "project-setup.md")

    assert recipe["phases"] == [{"use": "setup", "team": ["system-architekt"]}]


def test_the_architecture_phase_requires_the_stack_sheet_and_the_humans_confirmation():
    exit_criteria = _frontmatter("phases", "p3-architecture", "manifest.md")["exit"]

    assert exit_criteria[3]["path"] == "docs/project/stack.md"
    assert exit_criteria[3]["sections"] == ["Facts", "Agent Rules"]
    assert exit_criteria[4]["type"] == "manual"
    assert "docs/project/stack.md" in exit_criteria[4]["check"]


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
    assert "`docs/project/architecture.md`" not in setup
    assert "`docs/project/architecture.md`" in architecture
    assert "`ccpr config detect`" not in architecture
    assert "confirms everything with one answer or corrects single points" in text


def test_ask_records_dont_know_as_such():
    text = _ask()

    assert '"don\'t know" is a valid answer and is recorded as "don\'t know"' in text


def test_ask_writes_a_stated_section_of_the_stack_sheet_with_the_source_marker():
    text = _ask()

    assert "`## Stated` section of `docs/project/stack.md`" in text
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

    assert (
        'A `## Stated` section whose points are all "don\'t know" counts as no `## Stated` content'
        in paragraph
    )
    assert "greenfield applies and no rules are drafted" in paragraph


def test_facts_keeps_the_stated_section_verbatim_next_to_the_greenfield_line():
    paragraph = _greenfield_paragraph()

    assert 'the "don\'t know" answers stay in `## Stated`' in paragraph
    assert "an existing `## Stated` section is kept verbatim next to that line" in paragraph


def test_apply_shows_stated_points_as_the_basis_of_a_draft_when_there_are_no_facts():
    text = _flat("phases", "specialize", "apply.md")

    assert "together with the facts or stated points it rests on" in text
