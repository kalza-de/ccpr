"""What the p5-sprint step texts say about the sprint branch: the rules the
engine cannot check, pinned on the paragraph that carries each one.
"""

import re

from ccpr.paths import data_root

PHASE = data_root() / "phases" / "p5-sprint"
_NUMBERED = re.compile(r"^(\d+)\. ", re.MULTILINE)


def _text(name):
    return (PHASE / f"{name}.md").read_text(encoding="utf-8").split("\n---\n", 1)[1]


def _paragraphs(name):
    """The numbered steps of a step text, whitespace folded: {number: text}."""
    text = _text(name)
    starts = [(int(m.group(1)), m.start()) for m in _NUMBERED.finditer(text)]
    ends = [start for _number, start in starts[1:]] + [len(text)]
    return {number: " ".join(text[start:end].split()) for (number, start), end in zip(starts, ends)}


def test_close_stories_merges_the_base_branch_into_the_sprint_branch_first_and_asks_on_a_conflict():
    paragraphs = _paragraphs("close-stories")
    merge = paragraphs[1]

    assert "sprint_base" in merge and "ccpr runs --json" in merge
    assert "git merge --no-ff <base>" in merge
    assert "conflict" in merge and "stop and ask the human" in merge
    assert "sprint-branch" in merge and "<base>..sprint/<n>" in merge
    assert [n for n, text in paragraphs.items() if "git merge --no-ff" in text] == [1]


def test_close_stories_keeps_its_agent_memory_commit_and_sprint_document_rule():
    paragraphs = _paragraphs("close-stories")

    assert "docs: agent memory" in paragraphs[7]
    assert "Do not commit `docs/project/sprint.md`" in paragraphs[8]


def test_start_commits_the_sprint_document_before_the_sprint_branch_is_created():
    paragraphs = _paragraphs("start")
    started = paragraphs[3]

    assert "git commit" in started and "docs/project/sprint.md" in started
    assert "clean" in started
    assert "creates and checks out `sprint/<name>`" in started
    assert "branch that is checked out" in started
    assert "the checkout stays on the sprint branch until `ccpr decide` merges it back" in started


def test_build_merges_into_the_sprint_branch_not_into_the_base_branch():
    text = " ".join(_text("build").split())

    assert "integration branch (the sprint branch `sprint/<name>` during a sprint)" in text
    assert "never into the base branch" in text
