"""Guard tests for the shipped `agents/*.md` subagent definitions (IC-25).

These are content tests, not schema tests: `test_schema_agent.py` already
covers the `Agent` dataclass itself. This file checks the *shipped set* --
the exact 15 files, their tool-policy split (Bash on four roles only), and
a handful of "must not leak the old prototype's assumptions" guards.
"""

import re
from pathlib import Path

from ccpr.schema import document

REPO_ROOT = Path(__file__).resolve().parent.parent
AGENTS_DIR = REPO_ROOT / "agents"

EXPECTED_AGENT_NAMES = {
    "business-analyst",
    "code-reviewer",
    "debugger",
    "devops",
    "konzeptor",
    "pentester",
    "project-guide",
    "project-planner",
    "qa-tester",
    "security-master",
    "senior-developer",
    "system-architekt",
    "tech-writer",
    "ux-designer",
    "wingman",
}

BASH_ROLES = {"senior-developer", "debugger", "devops", "pentester"}

FORBIDDEN_SUBSTRINGS = (
    "~/.claude",
    "handover",
    # Strips the old confidence-scored instinct *store*/decay
    # instructions out of agent persona bodies specifically -- not a
    # repo-wide ban. ccpr's postmortem phase legitimately uses
    # "Instinct:"/"Instinct-Revoked:" as its own commit-trailer
    # convention (see tests/test_shipped_phases.py), which is a
    # different, narrower thing: a learning incorporated as a change,
    # not the old store.
    "instinct",
)

FORBIDDEN_PATTERNS = (
    re.compile(r"/p\d"),  # phase-numbered slash commands, e.g. /p5-review
    re.compile(r"/gate-"),
)


def _agent_files():
    return sorted(AGENTS_DIR.glob("*.md"))


def _load(path):
    result = document.load_agent_document(path)
    assert result.ok, f"{path.name}: {[i.format() for i in result.issues]}"
    return result


def _tools_list(agent):
    tools = agent.tools
    if tools is None:
        return []
    if isinstance(tools, str):
        return [t.strip() for t in tools.split(",")]
    return list(tools)


def test_agents_dir_has_exactly_the_expected_15_files():
    names = {p.stem for p in _agent_files()}

    assert names == EXPECTED_AGENT_NAMES


def test_every_agent_file_passes_ccpr_check():
    for path in _agent_files():
        result = document.load_agent_document(path)
        assert result.ok, f"{path.name}: {[i.format() for i in result.issues]}"


def test_bash_tool_is_exactly_on_the_four_designated_roles():
    for path in _agent_files():
        agent = _load(path).document
        has_bash = "Bash" in _tools_list(agent)
        should_have_bash = agent.name in BASH_ROLES

        assert has_bash == should_have_bash, (
            f"{agent.name}: Bash tool presence {has_bash} does not match "
            f"policy (should have Bash: {should_have_bash})"
        )


def test_non_bash_agents_never_instruct_bash_usage():
    """A body may explain that it has *no* Bash/shell; it must never
    instruct running something via Bash unless the agent actually has it.
    """
    for path in _agent_files():
        agent = _load(path).document
        if agent.name in BASH_ROLES:
            continue

        text = path.read_text(encoding="utf-8")
        for line in text.splitlines():
            if "bash" in line.lower():
                assert "no bash" in line.lower(), (
                    f"{agent.name}: unexpected Bash mention without a "
                    f"'no Bash' disclaimer: {line!r}"
                )


def test_no_body_references_old_system_internals():
    offenders = []
    for path in _agent_files():
        text = path.read_text(encoding="utf-8")
        lower = text.lower()
        for needle in FORBIDDEN_SUBSTRINGS:
            if needle in lower:
                offenders.append(f"{path.name}: contains {needle!r}")
        for pattern in FORBIDDEN_PATTERNS:
            if pattern.search(text):
                offenders.append(f"{path.name}: matches {pattern.pattern!r}")

    assert not offenders, "Old-system references found:\n" + "\n".join(offenders)


def test_every_body_has_the_common_operating_rules_section():
    for path in _agent_files():
        text = path.read_text(encoding="utf-8")
        assert "## Operating Rules" in text, f"{path.name}: missing '## Operating Rules' section"


def test_every_description_is_short_with_no_example_block():
    for path in _agent_files():
        agent = _load(path).document
        assert len(agent.description) <= 300, (
            f"{agent.name}: description is {len(agent.description)} chars (max 300)"
        )
        assert "<example" not in agent.description.lower(), (
            f"{agent.name}: description still contains an <example> block"
        )


def test_every_agent_has_project_scoped_persistent_memory_enabled():
    """`memory: project` (IC-22) gives every agent a persistent
    `.claude/agent-memory/<name>/` directory (verified against
    https://code.claude.com/docs/en/sub-agents, "Enable persistent
    memory" table: `project` -> `.claude/agent-memory/<name-of-agent>/`,
    project-specific and shareable via version control) -- exactly the
    directory `ccpr.hooks.state`'s state guard scopes a subagent's
    writes to. Claude Code auto-enables Read/Write/Edit for that one
    directory once memory is on, even for an agent whose `tools:`
    frontmatter lists neither -- consistent with, not a bypass of, the
    state guard's read-only-agent rule.
    """
    for path in _agent_files():
        agent = _load(path).document
        assert agent.memory == "project", f"{agent.name}: memory is {agent.memory!r}, expected 'project'"


def test_every_body_warns_against_personal_data_in_inbox_findings_or_memory():
    for path in _agent_files():
        text = path.read_text(encoding="utf-8")
        assert "personal data" in text.lower(), (
            f"{path.name}: Operating Rules is missing the no-personal-data-in-inbox/memory line"
        )


def test_fixing_roles_question_the_approach_before_patching():
    """The roles that write or judge fixes must stop and consider a
    rethink before stacking another patch on code that keeps breaking.
    """
    markers = {
        "senior-developer": "## Before Fixing: Question the Approach",
        "debugger": "## Before Fixing: Question the Approach",
        "code-reviewer": "**Design Fitness of Fixes",
    }
    for name, marker in markers.items():
        text = (AGENTS_DIR / f"{name}.md").read_text(encoding="utf-8")
        assert marker in text, f"{name}: missing {marker!r}"
