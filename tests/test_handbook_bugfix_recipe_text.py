"""The sentences of `docs/handbook/recipes/bugfix.md` about the run's worktree, the landing and how a run ends,
and of the review manifest about what follows the review, each pinned as written to the behaviour that makes it
true (the tests named beside it). `test_nothing_but_the_pinned_sentences_remains` strips every pinned sentence from
each section and expects nothing but markup to be left; `test_every_named_behaviour_test_exists` keeps the
references honest. A sentence with `None` as reference is old text that no behaviour of this change touches.
"""

import re
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
PAGE = ROOT / "docs" / "handbook" / "recipes" / "bugfix.md"
REVIEW_MANIFEST = ROOT / "src" / "ccpr" / "data" / "phases" / "review" / "manifest.md"

ACCEPTANCE = (
    "test_cli_bugfix_worktree_run.py::test_a_bugfix_run_reaches_its_dod_in_the_worktree_and_closes_with_a_merge_commit"
)
START = "test_cli_runs_worktree.py::test_runs_start_builds_the_worktree_runs_the_setup_and_reports_its_path_as_json"
WARNING = "test_cli_runs_start_setup_warning.py"
RANGE = "test_cli_status_review_range.py"
CLOSE = "test_cli_gate_close_worktree.py"
NOT_DONE = "test_cli_close_worktree_without_done.py"
ABANDON = "test_cli_runs_abandon_worktree.py"
MIRROR = "test_cli_close_worktree_mirror_failure.py"
LANDING = "test_cli_landing_phase.py"
GATE = "test_engine_gate_landed.py"
NO_WORKTREE = (
    "test_cli_bugfix_run_without_worktree.py::"
    "test_a_bugfix_run_started_without_a_worktree_passes_the_landing_phase_and_closes_without_a_merge"
)
LANDING_MANIFEST = (
    "test_texts_landing_phase.py::"
    "test_the_manifest_has_senior_developer_on_the_team_and_a_fresh_code_reviewer_check_of_the_merge_commits"
)
PASSED_CLOSE = f"{CLOSE}::test_a_passed_dod_merges_the_run_branch_closes_the_run_and_removes_worktree_and_branch"
BASE_COMMIT = "test_texts_review_range.py::test_review_manifest_says"
TRIAGE_DIRTY = (
    "test_cli_bugfix_worktree_run.py::"
    "test_a_bugfix_run_ended_at_triage_with_uncommitted_work_in_the_worktree_leaves_the_worktree_and_names_it"
)
ABANDONED = (
    f"{ABANDON}::test_abandoning_a_clean_worktree_run_removes_the_worktree_keeps_the_branch_and_names_how_to_delete_it"
)
DIRTY_ABANDON = f"{ABANDON}::test_a_worktree_with_uncommitted_work_stays_and_is_named_with_the_way_to_remove_it"
OUTPUT = "test_cli_bugfix_worktree_run.py::test_output_of_the_tests_command_that_git_"


def _flat(path, start, end=None):
    text = path.read_text(encoding="utf-8")
    begin = text.index(start)
    stop = text.index(end, begin) if end else len(text)
    return " ".join(text[begin:stop].split())


# name -> (file, section start, section end or None for the end of the file, [(sentence, behaviour tests)])
SECTIONS = {}

SECTIONS["intro"] = (
    PAGE,
    "Fixes one known bug",
    "Related pages:",
    [
        (
            "Fixes one known bug, test-first, outside a project's planning flow. A `debugger` reproduces and classifies "
            "it, a `senior-developer` writes a failing regression test and the smallest fix, a `code-reviewer` reviews "
            "the result,",
            None,
        ),
        (
            "a short retro follows, and a landing step brings the integration branch into the run's branch before the "
            "run closes.",
            f"{LANDING}::test_the_landing_phase_without_a_conflict_passes_its_gate_with_a_review_verdict",
        ),
        ("You hand over the bug and decide what to do when a gate keeps failing.", None),
    ],
)

SECTIONS["phases"] = (
    PAGE,
    "| `retro` |",
    "The orchestrator (your main",
    [
        (
            "| `retro` | the orchestrator | none (the report is checked by the engine) | `.ccpr-docs/retros/<run>-retro-0.md`, 0 "
            "to 3 instincts | | `landing` | `senior-developer` | a fresh `code-reviewer` | the integration branch merged "
            "into the run's branch, in the worktree |",
            f"{LANDING_MANIFEST} + {LANDING}::test_the_landing_phase_without_a_conflict_passes_its_gate_with_a_review_verdict",
        ),
        (
            "After `landing`, the definition of done is checked once (see [How it ends](#how-it-ends)).",
            ACCEPTANCE,
        ),
    ],
)

SECTIONS["starting"] = (
    PAGE,
    "The run builds in its own git worktree",
    "## Triage",
    [
        (
            "The run builds in its own git worktree, `<project>.worktrees/<run id>`, on a new branch `run/<run id>` that "
            "starts from the branch checked out in the main checkout, the integration branch.",
            START,
        ),
        (
            "Your session stays in the main checkout; the agents write, commit and test the fix in the worktree.",
            ACCEPTANCE,
        ),
        (
            "Every writing ccpr command is refused while an `item/*` or `run/*` branch is checked out in the main "
            "checkout ([commands](../commands.md#writes-commits-and-the-git-guard)).",
            "test_cli_item_branch_guard.py::test_a_writing_command_refuses_on_an_item_branch_and_commits_nothing"
            " + test_cli_run_branch_guard.py::"
            "test_a_writing_command_refuses_on_a_run_branch_naming_it_and_the_way_out_and_commits_nothing",
        ),
        ("If `ccpr.config.yml` sets `commands.setup`, `ccpr runs start` runs it in the new worktree.", START),
        (
            "Without it the run starts all the same and warns that the worktree has no environment of its own, on stderr;",
            f"{WARNING}::test_a_worktree_start_without_commands_setup_starts_and_warns_on_stderr",
        ),
        (
            "with `--json` the warning is in the field `warning` instead, where the orchestrator must read it.",
            f"{WARNING}::test_json_carries_the_warning_in_a_field_and_prints_nothing_on_stderr",
        ),
        (
            "`commands.tests`, `commands.lint` and `commands.setup` must leave only git-ignored output in the worktree: "
            "any other new file makes the definition of done fail at its `landed` check, which is checked before the suite and again after it.",
            f"{OUTPUT}does_not_ignore_fails_the_dod_by_landed + {OUTPUT}ignores_leaves_the_dod_passing"
            f" + {GATE}::test_a_failing_landed_comes_first_and_the_command_criteria_are_recorded_without_running"
            f" + {GATE}::test_landed_is_checked_again_after_the_suite_and_fails_for_a_code_commit_made_while_it_ran",
        ),
        (
            "After upgrading ccpr, run `ccpr init` once in an existing project: it grants the worktrees directory in "
            "`.claude/settings.local.json`.",
            "test_cli_init_worktrees_directory.py::"
            "test_init_creates_settings_local_json_with_the_worktrees_directory_and_says_so",
        ),
        (
            "A run started before the upgrade has no worktree, runs on as before and passes `landing` with nothing to land.",
            NO_WORKTREE,
        ),
    ],
)

SECTIONS["review"] = (
    PAGE,
    "1. **Review.** The orchestrator hands",
    "and files any out-of-scope findings",
    [
        (
            "1. **Review.** The orchestrator hands `code-reviewer` the diff of the run's review range, plus the commit "
            "messages. The range is the commits on `run/<run id>` that the integration branch does not reach; `ccpr "
            "status` prints it as `review range: <base>..<head>`.",
            f"{RANGE}::test_a_run_in_a_worktree_reviews_its_own_branch_against_the_integration_branch"
            f" + {RANGE}::test_status_prints_the_range_in_plain_output_right_after_the_worktree_line",
        ),
        (
            "The reviewer checks, among other things, that the test really reproduces the bug, that nothing rides "
            "along that the fix did not need, and whether the texts that describe the changed behaviour (orchestrator "
            "brief, handbook, step texts) were updated in the run; a text left describing the old behaviour is a "
            "finding. The orchestrator writes the report to `.ccpr-docs/reviews/<run>-review.md` "
            "(sections `Critical`, `Important`, `Notes`, `Verdict`, with the start commit and the verdict in the "
            "frontmatter)",
            None,
        ),
    ],
)

SECTIONS["review_gate"] = (
    PAGE,
    "- a fresh `code-reviewer` (a new session",
    "- a fresh `code-reviewer` confirms no baseline rule",
    [
        (
            "- a fresh `code-reviewer` (a new session that did not write the report) confirms the report's `base_commit` "
            "is the base of the review range and that, re-reviewing that range up to its current head, no Critical "
            "finding is unresolved;",
            BASE_COMMIT,
        ),
    ],
)

SECTIONS["landing"] = (
    PAGE,
    "## Landing\n",
    "## How it ends\n",
    [
        ("## Landing", None),
        (
            "The `landing` phase merges the integration branch into `run/<run id>` inside the worktree (`ccpr runs land`), "
            "so the definition of done tests the combined result and the later merge of the run branch has no conflict.",
            "test_cli_runs_land.py::test_land_merges_a_moved_integration_branch_with_a_merge_commit_in_the_worktree"
            f" + {CLOSE}::test_a_dod_whose_integration_branch_moved_after_the_landing_fails_naming_the_way_out_and_lands_after_it",
        ),
        ("A fresh `code-reviewer` checks the merge commits.", LANDING_MANIFEST),
        (
            "The phase passes when the worktree has `run/<run id>` checked out and no uncommitted changes, the "
            "integration branch has no change outside `.ccpr-state/` that the run branch lacks, and the branch diff "
            "holds no protected path.",
            f"{GATE}::test_landed_fails_when_the_worktree_does_not_have_the_run_branch_checked_out_and_the_way_out_works"
            f" + {GATE}::test_landed_fails_on_uncommitted_changes_in_the_worktree_naming_the_paths_and_committing_is_the_way_out"
            f" + {GATE}::test_landed_fails_when_the_integration_branch_moved_in_code_and_names_ccpr_runs_land"
            f" + {GATE}::test_landed_fails_for_a_protected_path_in_the_branch_diff_naming_commit_and_path"
            f" + {GATE}::test_landed_counts_a_commit_that_changes_code_and_state_together_as_moved"
            f" + {GATE}::test_landed_passes_for_a_fresh_run_whose_integration_branch_moved_only_in_the_engine_state",
        ),
        ("A run without a worktree passes with nothing to land.", NO_WORKTREE),
    ],
)

SECTIONS["ends"] = (
    PAGE,
    "## How it ends\n",
    "Which item states reset",
    [
        ("## How it ends", None),
        ("After the last gate, the definition of done is checked:", ACCEPTANCE),
        (
            "| Check | Judged by | | --- | --- | | A regression test exists, was added before the fix and failed without it | "
            "a `debugger` | | `commands.tests` passes | the engine runs it | | No unresolved Critical finding in this "
            "run's review reports; one recorded under `### Human decisions` as left unfixed on the human's explicit answer "
            "counts as resolved, unless it breaks a baseline rule or a Must rule | a `code-reviewer` |",
            None,
        ),
        (
            "| The run is landed (implicit, for a run in a worktree) | the engine checks it |",
            f"{GATE}::test_the_dod_of_a_run_in_a_worktree_gets_landed_before_its_declared_criteria",
        ),
        ("Both pending checks are judged in one `ccpr gate --judge` call.", None),
        (
            "When all pass, the run merges `run/<run id>` into the integration branch with `git merge --no-ff` in the "
            "main checkout, closes with the result `done`, removes the worktree and deletes the branch.",
            PASSED_CLOSE,
        ),
        ("The work item (if any) is set to `done`.", None),
        ("The recipe has no deploy phase. Deploying and pushing stay with you; ccpr never pushes.", None),
        ("Other ways it ends:", None),
        (
            "| Way | Result | Work item | | --- | --- | --- | | Triage outcome `change_request` or `not_reproducible` | "
            "`change-request` or `rejected` | back to `open` | | Three failed gate attempts in a row, then `abort` | "
            "`aborted` | back to `open` | | `ccpr runs abandon <run-id> --reason <text>` | `abandoned` | back to `open` |",
            None,
        ),
        (
            "Abort, the endings `end:` and `handoff:` (the triage endings among them) and `ccpr runs abandon` merge "
            "nothing:",
            f"{NOT_DONE}::test_an_abort_decision_prints_what_was_removed_and_kept_and_the_way_out_works"
            f" + {NOT_DONE}::test_an_end_outcome_prints_what_was_removed_and_kept_and_the_way_out_works"
            f" + {NOT_DONE}::test_a_handoff_outcome_prints_what_was_removed_and_kept_in_plain_text + {ABANDONED}",
        ),
        (
            "they remove the worktree unless it holds uncommitted work, which then stays and is named in the output, and "
            "they keep the branch `run/<run id>`;",
            f"{NOT_DONE}::test_an_abort_decision_leaves_a_worktree_with_uncommitted_work_and_names_the_way_to_remove_it"
            f" + {NOT_DONE}::test_an_end_outcome_leaves_a_worktree_with_uncommitted_work_and_names_the_way_to_remove_it"
            f" + {DIRTY_ABANDON} + {TRIAGE_DIRTY} + {ABANDONED}",
        ),
        (
            "the output names the command that deletes it, `git branch -D run/<run id>`.",
            f"{NOT_DONE}::test_an_abort_decision_prints_what_was_removed_and_kept_and_the_way_out_works"
            f" + {NOT_DONE}::test_a_handoff_outcome_prints_what_was_removed_and_kept_in_plain_text + {ABANDONED}",
        ),
        (
            "If the tracker update fails after such a close, the worktree is cleaned up all the same and the error says "
            "what was done to it and the branch.",
            f"{MIRROR}::test_a_failed_tracker_mirror_still_removes_the_clean_worktree_and_names_the_kept_branch"
            f" + {MIRROR}::test_a_failed_tracker_mirror_leaves_a_dirty_worktree_and_names_the_way_to_remove_it",
        ),
    ],
)

SECTIONS["leaves"] = (
    PAGE,
    "| Regression test and fix |",
    "| Review report |",
    [
        (
            "| Regression test and fix | the merge commit of `run/<run id>` on the integration branch; after abort, "
            "abandon or a triage ending the kept branch `run/<run id>` |",
            f"{ACCEPTANCE} + {ABANDONED} + {TRIAGE_DIRTY}",
        ),
    ],
)

SECTIONS["pitfall"] = (
    PAGE,
    "- **The review covers the run branch.**",
    "- **No runnable tests.**",
    [
        (
            "- **The review covers the run branch.** It reviews every commit on `run/<run id>`, also ones someone else "
            "made in the worktree.",
            f"{RANGE}::test_a_run_in_a_worktree_reviews_its_own_branch_against_the_integration_branch",
        ),
        (
            "Commits that land on the integration branch in the meantime are not in it.",
            f"{RANGE}::test_another_run_landing_on_the_integration_branch_in_between_is_not_in_the_range"
            f" + {RANGE}::test_a_pull_of_the_integration_branch_during_the_run_is_not_in_the_range",
        ),
    ],
)

SECTIONS["manifest"] = (
    REVIEW_MANIFEST,
    "This is the recipe's only quality gate",
    "Findings are fixed here",
    [
        (
            "This is the recipe's only quality gate before the phases that follow it -- `retro`, and for a run in a "
            "worktree `landing` --",
            f"{LANDING}::test_the_landing_phase_without_a_conflict_passes_its_gate_with_a_review_verdict",
        ),
        (
            "the recipe's `dod` (see the `bugfix` recipe) adds one more, independent check after those.",
            ACCEPTANCE,
        ),
    ],
)


def _all_pins():
    return [(name, sentence, refs) for name, (*_rest, pins) in SECTIONS.items() for sentence, refs in pins]


@pytest.mark.parametrize("name, sentence, _refs", _all_pins(), ids=[f"{n}:{s[:32]}" for n, s, _r in _all_pins()])
def test_the_text_says(name, sentence, _refs):
    path, start, end, _pins = SECTIONS[name]
    assert sentence in _flat(path, start, end)


def test_the_page_no_longer_says_a_bugfix_run_has_no_worktree_or_leaves_merging_to_the_human():
    text = " ".join(PAGE.read_text(encoding="utf-8").split())
    for stale in (
        "There is no branch, worktree or merge step",
        "Deploying, merging and pushing stay with you",
        "the fix commits on the current branch",
        "from the commit at the start of the run to the current `HEAD`",
        "`retro` closes the run out",
    ):
        assert stale not in text
    assert "closes the run out" not in " ".join(REVIEW_MANIFEST.read_text(encoding="utf-8").split())


def test_nothing_but_the_pinned_sentences_remains():
    left = {}
    for name, (path, start, end, pins) in SECTIONS.items():
        text = _flat(path, start, end)
        for sentence, _refs in pins:
            text = text.replace(sentence, " ")
        left[name] = " ".join(re.sub(r"[#`>*\-|]+|\b\d\.", " ", text).split())
    assert left == {name: "" for name in SECTIONS}


def test_every_named_behaviour_test_exists():
    missing = []
    for _name, _sentence, refs in _all_pins():
        for part in (refs or "").split(" + "):
            if not part:
                continue
            file_name, _, test_name = part.partition("::")
            if not re.search(rf"^def {re.escape(test_name)}\(", (TESTS / file_name).read_text(encoding="utf-8"), re.M):
                missing.append(part)
    assert missing == []
