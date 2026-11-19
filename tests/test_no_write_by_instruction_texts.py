"""Shipped texts say that reviewers, guides and the core pack do not write
by instruction, not because a tool is missing: each such sentence is pinned
on the paragraph or bullet that carries it, and the old capability claim is
pinned as gone from its file.
"""

import re
from pathlib import Path

import pytest

from ccpr.paths import data_root

REPO = Path(__file__).resolve().parent.parent
DATA = data_root()

CODE_REVIEWER = DATA / "agents" / "code-reviewer.md"
PROJECT_GUIDE = DATA / "agents" / "project-guide.md"
WINGMAN = DATA / "agents" / "wingman.md"
BRIEF = DATA / "orchestrator" / "BRIEF.md"
REVIEW = DATA / "phases" / "review" / "review.md"
HOLISTIC_REVIEW = DATA / "phases" / "holistic-review" / "review.md"
EXPLAIN = DATA / "phases" / "explain" / "explain.md"
DETECT = DATA / "phases" / "setup" / "detect.md"
TUTOR = DATA / "recipes" / "tutor.md"
HANDBOOK_STORAGE = REPO / "docs" / "handbook" / "storage.md"
HANDBOOK_TUTOR = REPO / "docs" / "handbook" / "recipes" / "tutor.md"

OLD_CLAIMS = (
    "no write tool",
    "no write tools",
    "no write/edit tool.",
    "can't write that file",
    "read-only core",
    "read-only helpers",
    "read-only:",
    "an agent with a write tool",
    "read-only agent",
    "an agent allowed to write files",
    "an agent told not to write files",
)

# A block is also split at a line starting with "- " (a list item): a reflow must not start a paragraph line with "- ".
_BLOCK_START = re.compile(r"\n\n|\n(?=- )|\n(?=  - )")


def _fold(text):
    return " ".join(text.split())


def _block(path, marker):
    """The one blank-line separated paragraph or bullet of `path` containing `marker`, whitespace folded."""
    blocks = [_fold(b) for b in _BLOCK_START.split(path.read_text(encoding="utf-8"))]
    found = [b for b in blocks if marker in b]
    assert len(found) == 1, f"{marker!r} must be in exactly one block of {path.name}, found {len(found)}"
    return found[0]


def _line(path, marker):
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if marker in line]
    assert len(lines) == 1, f"{marker!r} must be on exactly one line of {path.name}, found {len(lines)}"
    return lines[0]


# (file, marker identifying the block, sentence that block must carry)
PARAGRAPH_SENTENCES = [
    pytest.param(
        CODE_REVIEWER,
        "You have no shell",
        "**You have no shell, and you do not modify project files (by instruction; your definition lists no "
        "Write/Edit tool, but Claude Code may grant them).** Your tools are Glob, Grep, and Read.",
        id="code-reviewer-context-discovery",
    ),
    pytest.param(
        CODE_REVIEWER,
        "return your full review",
        "You do not write files, by instruction: return your full review (see Output Format above) directly "
        "as your result",
        id="code-reviewer-operating-rule",
    ),
    pytest.param(
        PROJECT_GUIDE,
        "**No writing**",
        "**No writing** anywhere in the project, by instruction — your definition lists no Write/Edit tool, "
        "but Claude Code may grant them.",
        id="project-guide-anti-scope",
    ),
    pytest.param(
        PROJECT_GUIDE,
        "Return a short, structured result",
        "you do not write files, by instruction, so there is nothing to write to a file.",
        id="project-guide-operating-rule",
    ),
    pytest.param(
        WINGMAN,
        "Return a short, structured result",
        "you do not write files, by instruction, so there is nothing to write to a file.",
        id="wingman-operating-rule",
    ),
    pytest.param(
        BRIEF,
        "An agent that notices something outside its own assigned step",
        "An agent whose instructions let it write files writes the finding itself, as one entry in `.ccpr-state/inbox/incoming/`. "
        "An agent whose instructions say not to write files (e.g. a reviewer) does not write that file -- it reports the "
        "finding in its result instead, and you file it into `.ccpr-state/inbox/incoming/` on its behalf.",
        id="brief-out-of-scope-findings",
    ),
    pytest.param(
        REVIEW,
        "You do not write files",
        "You do not write files, by instruction: return the full report as your result. "
        "Do not attempt to write .ccpr-docs/reviews/ yourself.",
        id="review-constraint",
    ),
    pytest.param(
        HOLISTIC_REVIEW,
        "You do not write files",
        "You do not write files, by instruction: return the full report as your result. "
        "Do not attempt to write .ccpr-docs/reviews/ yourself.",
        id="holistic-review-constraint",
    ),
    pytest.param(
        EXPLAIN,
        "launches no subagent",
        "(the core pack, whose agents do not modify project files, stays available)",
        id="explain-intro",
    ),
    pytest.param(
        DETECT,
        "launches no subagent",
        "(the core pack, whose agents do not modify project files, stays available)",
        id="detect-intro",
    ),
    pytest.param(
        TUTOR,
        "exactly one phase and no phase team",
        "(the core pack, helpers that do not modify project files, is always available)",
        id="tutor-intro",
    ),
    pytest.param(
        TUTOR,
        "**No phase team.**",
        "**No phase team.** The core pack (helpers that do not modify project files) is always available",
        id="tutor-rule",
    ),
    pytest.param(
        HANDBOOK_STORAGE,
        "`.ccpr-state/inbox/incoming/<name>.md` | A finding an agent files",
        "An agent whose instructions let it write files creates a new `*.md` here (asked to create only, not to overwrite). "
        "An agent whose instructions say not to write files (a reviewer) reports it and the main session files it.",
        id="handbook-storage-inbox-row",
    ),
    pytest.param(
        HANDBOOK_TUTOR,
        "files the finding to the inbox itself",
        "(a core agent, which does not write files, would not) and tells you.",
        id="handbook-tutor-out-of-scope",
    ),
]


@pytest.mark.parametrize(("path", "marker", "sentence"), PARAGRAPH_SENTENCES)
def test_text_says_the_agent_does_not_write_by_instruction(path, marker, sentence):
    assert _fold(sentence) in _block(path, marker)


def test_code_reviewer_description_says_it_does_not_modify_files_by_instruction():
    description = _line(CODE_REVIEWER, "description:")

    assert "Does not modify source code, tests, or documentation, by instruction." in description


def test_project_guide_description_says_it_does_not_modify_files_by_instruction():
    description = _line(PROJECT_GUIDE, "description:")

    assert (
        "It does not modify project files, by instruction: it recommends, the orchestrator or user triggers."
        in description
    )


@pytest.mark.parametrize(
    "path",
    [
        CODE_REVIEWER,
        PROJECT_GUIDE,
        WINGMAN,
        BRIEF,
        REVIEW,
        HOLISTIC_REVIEW,
        EXPLAIN,
        DETECT,
        TUTOR,
        HANDBOOK_STORAGE,
        HANDBOOK_TUTOR,
    ],
    ids=lambda p: "/".join(p.parts[-2:]),
)
def test_text_no_longer_claims_a_missing_write_tool_or_read_only_agents(path):
    text = _fold(path.read_text(encoding="utf-8")).lower()

    assert [claim for claim in OLD_CLAIMS if claim in text] == []
