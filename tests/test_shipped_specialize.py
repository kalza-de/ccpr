"""Content guards for the shared `specialize` phase: stack knowledge goes into
the agents' own Claude Code project memory (`.claude/agent-memory/<agent>/MEMORY.md`),
written by the orchestrator, between markers, after the human confirmed.

`ccpr check` and the recipe walks validate the schema and the step references;
this file pins what only prose can carry.
"""

from ccpr.paths import data_root

import pytest

import yaml
from ccpr.schema.frontmatter import extract_frontmatter

TARGET_AGENTS = ("senior-developer", "code-reviewer", "qa-tester", "debugger", "devops", "security-master")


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


@pytest.mark.parametrize("name", ["ask", "facts", "apply", "manifest"])
def test_the_phase_files_carry_no_bare_colon_in_plain_frontmatter_scalars(name):
    frontmatter = extract_frontmatter(_text("phases", "specialize", f"{name}.md")).text

    assert yaml.safe_load(frontmatter)
