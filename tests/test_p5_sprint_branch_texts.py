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


def test_build_merges_into_the_sprint_branch_in_the_sprint_worktree_not_into_the_base_branch():
    text = " ".join(_text("build").split())

    assert (
        "So the **main checkout stays on its base branch (`sprint_base` in `ccpr runs --json`, usually `main`), "
        "and every `ccpr` command is run there, by you, the orchestrator**." in text
    )
    assert (
        "The sprint branch `sprint/<name>` lives in the sprint worktree, `../<project-folder>.worktrees/<run-id>` "
        "(`ccpr status --json` names it as `sprint_worktree`)." in text
    )
    assert (
        "`item/<id>`, which starts from the sprint branch, and is merged into the sprint branch in the sprint "
        "worktree, never into the base branch: the base branch receives the whole sprint only when `ccpr decide` "
        "merges it." in text
    )
    assert "The sprint document `docs/project/sprint.md` and every state commit stay on the base branch." in text


def test_build_reads_a_sprint_started_before_the_sprint_worktree_as_its_sprint_worktree_being_the_main_checkout():
    text = " ".join(_text("build").split())

    assert (
        "A sprint that was started before the sprint moved into its own worktree has no `sprint_worktree` in "
        "`ccpr status --json`: its sprint branch is checked out in the main checkout, and `<sprint worktree>` "
        "below is the main checkout too, so every `git -C <sprint worktree>` is `git -C <project root>`." in text
    )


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


def _end_of_run_paragraph():
    return _prose_paragraph("manifest", "`abort` of a three-failure gate decision")


def test_manifest_says_abort_and_abandon_on_the_sprint_branch_close_the_run_on_the_base_branch_too():
    ending = _end_of_run_paragraph()

    assert "`abort` of a three-failure gate decision and `ccpr runs abandon` on the sprint branch" in ending
    assert (
        "close the run there as always, without touching the tracker yet, then check out the base branch "
        "and close the run there in one more commit"
    ) in ending


def test_manifest_says_the_sprint_branch_is_kept():
    ending = _end_of_run_paragraph()

    assert "`sprint/<n>` is kept (deleting it is the human's step)" in ending


def test_manifest_says_the_work_item_is_reset_once_on_the_base_branch_after_both_closes():
    ending = _end_of_run_paragraph()

    assert (
        "Only then, on the base branch, the work item is set back to `open` once (an item that is `in-progress`)"
    ) in ending
    assert (
        "with the `files` provider the base branch gets the run close commit and the item commit, "
        "with `youtrack` nothing is committed for it"
    ) in ending
    assert "the tracker is mirrored once" not in ending
    assert "the base branch gets exactly one commit" not in ending


def test_manifest_says_what_abort_and_abandon_refuse_before_leaving_the_sprint_branch():
    ending = _end_of_run_paragraph()

    assert (
        "They refuse, writing nothing, on the same conditions as `discard-sprint` "
        "(a dirty checkout, a busy git, a missing base branch)"
    ) in ending
    assert "the base need not be merged into the sprint branch" in ending


def test_manifest_says_a_closed_or_missing_base_copy_of_the_run_is_skipped_and_reported():
    ending = _end_of_run_paragraph()

    assert (
        "A copy of the run on the base branch that is already closed or missing is skipped, and the output "
        "says so; the work item is reset all the same"
    ) in ending


def test_manifest_gives_the_way_out_when_the_second_close_fails():
    ending = _end_of_run_paragraph()

    assert (
        "If the checkout or the second close fails after the first close, nothing is undone and the work item "
        "is not reset yet"
    ) in ending
    assert (
        "`git checkout <base>`, then `ccpr runs abandon <run> --reason <why>` on the base branch, which also "
        "resets the work item, or `ccpr item set <id> --state open` when the copy there is already closed"
    ) in ending


def test_manifest_gives_the_three_steps_out_of_an_unloadable_base_copy():
    ending = _end_of_run_paragraph()

    assert (
        "If the copy of the run on the base branch does not load, the error says so and names "
        "`git checkout <base>`, `ccpr runs abandon <run> --reason <why>` (which removes the broken copy) "
        "and then `ccpr item set <id> --state open`."
    ) in ending


def test_manifest_says_a_tracker_failure_of_the_reset_is_raised_last_and_names_item_set():
    ending = _end_of_run_paragraph()

    assert (
        "A tracker failure of that reset is raised last, after both closes, and names `ccpr item set <id> --state open`"
    ) in ending


def test_manifest_says_abandon_on_the_base_branch_names_the_sprint_branch_that_still_shows_the_run_open():
    ending = _end_of_run_paragraph()

    assert "`ccpr runs abandon` on the base branch while `sprint/<n>` still shows the run open" in ending
    assert "closes the run there and names that branch, which can be deleted" in ending


def test_manifest_no_longer_says_that_abort_and_abandon_leave_the_checkout_on_the_sprint_branch():
    text = " ".join(_text("manifest").split())

    assert "leave the checkout on the sprint branch" not in text
    assert "nothing returns it to the base" not in text


def test_manifest_no_longer_says_that_throwing_a_sprint_away_is_missing():
    assert "Throwing a sprint away is not part of this yet" not in _text("manifest")


def test_start_says_the_checkout_leaves_the_sprint_branch_by_merge_or_discard():
    started = _paragraphs("start")[3]

    assert "until `ccpr decide` merges it back or discards the sprint" in started
    assert "`discard-sprint`, which checks out the base branch and keeps the sprint branch" in started
