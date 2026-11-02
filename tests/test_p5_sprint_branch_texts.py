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


def _prose_paragraph(name, marker):
    """The blank-line separated paragraph of a step text that contains `marker`, whitespace folded."""
    found = [" ".join(p.split()) for p in _text(name).split("\n\n") if marker in " ".join(p.split())]
    assert len(found) == 1, f"{marker!r} must be in exactly one paragraph of {name}.md, found {len(found)}"
    return found[0]


def test_manifest_names_discard_sprint_as_the_third_option_that_merges_nothing():
    options = _prose_paragraph("manifest", "`next-iteration` starts another sprint")

    assert "`phase-complete` moves on, `discard-sprint` throws the sprint away" in options
    assert "The first two also merge the sprint into the branch it started from" in options
    assert "`discard-sprint` merges nothing" in options


def test_manifest_describes_what_discard_sprint_does_and_refuses():
    discard = _prose_paragraph("manifest", "`discard-sprint` is the third option")

    assert "records the decision on the sprint branch, checks out the base branch and keeps `sprint/<n>`" in discard
    assert "deleting it is the human's step" in discard
    assert "the base branch gets no commit" in discard
    assert "except that the base need not be merged into the sprint branch" in discard


def test_manifest_says_how_the_providers_differ_after_discard_sprint():
    discard = _prose_paragraph("manifest", "`discard-sprint` is the third option")

    assert "lists the sprint's items already `done` in the tracker" in discard
    assert "With the `youtrack` provider they stay `done` there and the human cleans them up" in discard
    assert "with the `files` provider the items live on the sprint branch and go with it" in discard
    assert "the base branch shows their state from before the sprint" in discard
    assert "the sprint's entry in `.ccpr-state/sprints.yml` stays on the base branch" in discard


def test_manifest_names_the_known_limit_that_abort_and_abandon_leave_the_checkout_on_the_sprint_branch():
    discard = _prose_paragraph("manifest", "`discard-sprint` is the third option")

    assert "`abort` of a three-failure gate decision and `ccpr runs abandon` during a sprint" in discard
    assert "leave the checkout on the sprint branch; nothing returns it to the base" in discard


def test_manifest_no_longer_says_that_throwing_a_sprint_away_is_missing():
    assert "Throwing a sprint away is not part of this yet" not in _text("manifest")


def test_start_says_the_checkout_leaves_the_sprint_branch_by_merge_or_discard():
    started = _paragraphs("start")[3]

    assert "until `ccpr decide` merges it back or discards the sprint" in started
    assert "`discard-sprint`, which checks out the base branch and keeps the sprint branch" in started
