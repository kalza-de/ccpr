"""What the p5-sprint step texts say about the sprint branch: the rules the
engine cannot check, pinned on the paragraph that carries each one.
"""

import re
from pathlib import Path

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


def test_close_stories_lands_the_base_branch_in_the_sprint_branch_first_and_asks_on_a_conflict():
    paragraphs = _paragraphs("close-stories")
    landing = paragraphs[1]

    assert "First land the base branch in the sprint branch, while the sprint worktree is clean." in landing
    assert "The base branch is `sprint_base` in this run's entry of `ccpr runs --json`." in landing
    assert "Run `ccpr runs land`: when the base branch changed in code since the sprint branch last had it" in landing
    assert "it merges the base branch into `sprint/<n>` in the sprint worktree" in landing
    assert "On a conflict it leaves the merge open there and exits `1`: stop and ask the human" in landing
    assert "do not resolve it alone and do not go on to the next step" in landing
    assert "the gate covers `<base>..sprint/<n>`" in landing
    assert [n for n, text in paragraphs.items() if "ccpr runs land" in text] == [1]


def test_close_stories_names_what_the_phase_commits_on_the_base_branch_and_the_way_out_of_a_later_code_change():
    landing = _paragraphs("close-stories")[1]

    assert (
        "What this phase commits on the base branch itself (the sprint document, the retro, the holistic report, "
        "the agent memory and what `may_change`) does not count" in landing
    )
    assert (
        "a code change on the base branch after this step fails the criterion again, and the way out is "
        "`ccpr runs land` again and a new holistic review" in landing
    )


def test_close_stories_keeps_the_hand_merge_for_a_sprint_checked_out_in_the_main_checkout():
    landing = _paragraphs("close-stories")[1]

    assert (
        "A sprint without `sprint_worktree` in `ccpr status --json` (started before the sprint moved into its own "
        "worktree) has its branch checked out in the main checkout: run `git merge --no-ff refs/heads/<base>` there instead."
        in landing
    )


def test_close_stories_checks_a_merged_item_branch_in_the_sprint_worktree():
    paragraphs = _paragraphs("close-stories")
    merged = paragraphs[4]

    assert (
        "`git -C <sprint worktree> branch --merged` lists `item/<id>` if it is reachable from the sprint branch"
        in merged
    )
    assert '`git -C <sprint worktree> log --merges --grep "(<id>)" --oneline` finds its merge commit' in merged


def test_close_stories_keeps_its_agent_memory_commit_and_sprint_document_rule():
    paragraphs = _paragraphs("close-stories")

    assert "docs: agent memory" in paragraphs[7]
    assert "Do not commit `.ccpr-docs/project/sprint.md`" in paragraphs[8]


def test_start_commits_the_sprint_document_before_the_sprint_worktree_is_created():
    paragraphs = _paragraphs("start")
    started = paragraphs[3]

    assert "The main checkout must be clean first, because `ccpr sprint start` refuses a dirty checkout" in started
    assert "git commit" in started and ".ccpr-docs/project/sprint.md" in started
    assert "read the `sprint` and `sprint_worktree` fields" in started
    assert (
        "It creates the sprint and its worktree `../<project-folder>.worktrees/<run-id>` on a new branch "
        "`sprint/<name>`, started from the branch that is checked out (the base branch, recorded as `sprint_base`), "
        "and runs `commands.setup` in it; the main checkout stays on the base branch." in started
    )


def test_start_says_the_sprint_worktree_stays_until_decide_merges_it_or_the_sprint_is_discarded():
    started = _paragraphs("start")[3]

    assert "It is idempotent within an iteration: a re-run returns the sprint already recorded" in started
    assert "changes no branch and no worktree" in started
    assert (
        "The sprint worktree stays until `ccpr decide` merges the sprint branch into the base branch and removes it, "
        "or discards the sprint (`discard-sprint`, which removes the worktree and keeps the sprint branch)." in started
    )


def test_start_tells_the_human_nobody_works_in_the_main_checkout_or_the_sprint_worktree_while_the_runner_runs():
    assert "nobody should work in the main checkout or in the sprint worktree while it runs." in " ".join(
        _paragraphs("start")[7].split()
    )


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
    assert "The sprint document `.ccpr-docs/project/sprint.md` and every state commit stay on the base branch." in text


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


def test_manifest_says_how_the_sprint_worktree_is_made_and_what_stays_on_the_base_branch():
    made = _prose_paragraph("manifest", "`ccpr sprint start` creates the worktree")

    assert "on a new branch `sprint/<sprint name>`" in made
    assert "records `sprint_worktree` in the run file" in made
    assert "The main checkout stays on the base branch." in made
    assert "a run that builds in a worktree of its own" in made
    assert (
        "The engine's state (the run file, the items of the `files` provider, the sprint list), the sprint "
        "document, the retro and the holistic report are committed on the base branch in the main checkout." in made
    )


def test_manifest_says_what_close_stories_and_the_sprint_branch_criterion_ask_of_the_landing():
    landing = _prose_paragraph("manifest", "`close-stories` runs `ccpr runs land`")

    assert "which merges the base branch into the sprint branch in the sprint worktree" in landing
    assert "fails until the sprint worktree is on the sprint branch with no merge in progress and nothing" in landing
    assert "the documents it declares as `outputs`, what it may change (`may_change`) and the agents' memory" in landing
    assert "the way out is `ccpr runs land` and a new holistic review" in landing


def test_manifest_says_decide_merges_from_the_main_checkout_then_removes_the_worktree_and_deletes_the_branch():
    decide = _prose_paragraph("manifest", "The human's `ccpr decide` (`next-iteration` or `phase-complete`)")

    assert "merges `sprint/<n>` into the base branch with `--no-ff` from the main checkout" in decide
    assert "records the decision there, then removes the sprint worktree without `--force`" in decide
    assert "deletes the merged branch (`git branch -d`)" in decide
    assert "A failure after the merge never undoes it" in decide
    assert "`decide` refuses first, with nothing written" in decide
    assert "The next `ccpr sprint start` makes a new worktree at the same path." in decide


def test_manifest_says_discard_sprint_removes_the_worktree_keeps_the_branch_and_starts_the_iteration_again():
    discard = _prose_paragraph("manifest", "`discard-sprint` is the third option")

    assert "records the decision on the base branch, starts the iteration again" in discard
    assert "removes the sprint worktree without `--force`" in discard
    assert "keeps `sprint/<n>` (deleting it is the human's step); nothing is merged" in discard
    assert (
        "with the `files` provider they are committed on the base branch, with `youtrack` they are in the tracker"
        in discard
    )


def test_manifest_says_abort_and_abandon_close_the_run_on_the_base_branch_and_remove_the_worktree():
    ending = _prose_paragraph("manifest", "`abort` of a three-failure gate decision")

    assert (
        "`abort` of a three-failure gate decision and `ccpr runs abandon` close the run on the "
        "base branch as always and remove the sprint worktree the same way; `sprint/<n>` is kept." in ending
    )
    assert "ending outcome" not in ending  # a P5 gate opens a repeat decision and never ends the run


def test_manifest_says_a_sprint_started_before_the_worktree_finishes_the_old_way():
    old_way = _prose_paragraph("manifest", "A run that started its sprint before the sprint moved into its own")

    assert "(its run file has a `sprint` and no `sprint_worktree`) finishes the old way" in old_way
    assert "`close-stories` merges the base branch with `git merge --no-ff refs/heads/<base>`" in old_way
    assert "A writing command is not refused on that checkout while such a run is open." in old_way
    assert "The next sprint of that run starts in a worktree." in old_way


def test_manifest_states_the_sprints_review_range_and_the_fresh_head_target():
    review_range = _prose_paragraph("manifest", "For a sprint in its worktree (`ccpr status --json` has")

    assert (
        "the `review_range` of `ccpr status --json`: the commits `<base>..<head>` and the diff `<base>...<head>`"
        in review_range
    )
    assert (
        "`base` the branch checked out in the main checkout and `head` the sprint branch `sprint/<n>`" in review_range
    )
    assert "a base that `close-stories` landed in the sprint branch included, is not in it" in review_range
    assert "`base_commit` of the report is the output of `git merge-base <base> <head>`" in review_range
    assert "For a sprint without `sprint_worktree` the range is `iteration_base..HEAD` as before." in review_range
    assert (
        "compares `reviewed_head` with the tip of the sprint branch while the sprint worktree exists, with `HEAD` "
        "otherwise" in review_range
    )


def test_no_text_names_the_hand_merge_with_a_bare_base_branch_name():
    root = Path(__file__).resolve().parent.parent
    files = [
        "src/ccpr/data/phases/p5-sprint/close-stories.md",
        "src/ccpr/data/phases/p5-sprint/manifest.md",
        "docs/handbook/ending-a-run.md",
    ]

    for name in files:
        text = (root / name).read_text(encoding="utf-8")
        assert "git merge --no-ff <base>" not in text, name
        assert "git merge --no-ff refs/heads/<base>" in text, name
