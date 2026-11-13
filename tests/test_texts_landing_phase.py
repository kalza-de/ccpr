"""The text of the shipped `landing` phase (manifest and step), each sentence pinned to the behaviour that makes it
true. `test_nothing_but_the_pinned_sentences_remains` strips every pinned sentence and expects nothing to be left, so a new sentence cannot go unpinned. `test_every_named_behaviour_test_exists` keeps the
references below honest.
"""

import re
import shlex
import subprocess
from pathlib import Path

import pytest
import yaml

from ccpr.paths import data_root
from ccpr.schema.frontmatter import extract_frontmatter

from _cli_engine_test_helpers import git
from _run_worktree_test_helpers import commit_file, land, landing_project, reach_landing, worktree_of

TESTS = Path(__file__).resolve().parent
PHASE = data_root() / "phases" / "landing"
MANIFEST = PHASE / "manifest.md"
STEP = PHASE / "land.md"


def _frontmatter(path):
    return yaml.safe_load(extract_frontmatter(path.read_text(encoding="utf-8")).text)


def _body(path):
    """The text after the frontmatter, headings left out, whitespace folded."""
    lines = path.read_text(encoding="utf-8").split("\n---\n", 1)[1].splitlines()
    return " ".join(" ".join(line for line in lines if not line.startswith("#")).split())


# (sentence, "<test file>::<test name>" of the behaviour that makes it true; several names joined by " + ")
RUNS_LAND = "test_cli_runs_land.py"
CLOSE = "test_cli_gate_close_worktree.py"
PHASE_TESTS = "test_cli_landing_phase.py"

MANIFEST_PINS = [
    (
        "For a run that builds in a worktree; a run without one passes this phase with nothing to land.",
        f"{PHASE_TESTS}::test_the_landing_phase_without_a_conflict_passes_its_gate_with_a_review_verdict"
        " + test_cli_bugfix_run_without_worktree.py::"
        "test_a_bugfix_run_started_without_a_worktree_passes_the_landing_phase_and_closes_without_a_merge",
    ),
    (
        "Before the definition of done, the integration branch is merged into the run branch inside the worktree, so the "
        "definition of done tests the combined result and the merge of the run branch into the integration branch when "
        "the run closes has no conflict.",
        f"{RUNS_LAND}::test_land_merges_a_moved_integration_branch_with_a_merge_commit_in_the_worktree"
        f" + {CLOSE}::test_a_dod_whose_integration_branch_moved_after_the_landing_fails_naming_the_way_out_and_lands_after_it",
    ),
    (
        "The integration branch is the branch checked out in the main checkout.",
        f"{RUNS_LAND}::test_land_refuses_when_the_main_checkout_is_on_a_detached_head_and_the_way_out_works",
    ),
    (
        "`ccpr runs land` does the merge.",
        f"{RUNS_LAND}::test_land_merges_a_moved_integration_branch_with_a_merge_commit_in_the_worktree",
    ),
    (
        "`senior-developer` resolves a conflict in the worktree, and `code-reviewer` judges only that resolution.",
        "test_texts_landing_phase.py::test_the_manifest_has_senior_developer_on_the_team_and_a_fresh_code_reviewer_check_of_the_merge_commits",
    ),
    (
        "The phase has a team, so it gets the default `unchanged` check.",
        f"{PHASE_TESTS}::test_the_landing_phase_without_a_conflict_passes_its_gate_with_a_review_verdict",
    ),
    (
        "In the worktree a protected path that the merge brought in from the integration branch does not fail it, "
        "because that change is the integration branch's own.",
        f"{PHASE_TESTS}::test_a_protected_path_change_a_human_committed_on_main_does_not_fail_unchanged_once_the_landing_merged_it_in",
    ),
    (
        "An edit to a protected path in the main checkout still fails it, and so does an edit in the worktree that "
        "differs from the integration branch.",
        f"{PHASE_TESTS}::test_a_protected_path_edit_in_the_main_checkout_during_the_landing_phase_still_fails_the_gate"
        f" + {PHASE_TESTS}::test_a_protected_path_edit_in_the_worktree_during_the_landing_phase_still_fails_the_gate",
    ),
]

STEP_PINS = [
    (
        "Run `ccpr status --json` for `run` and `worktree`, then `ccpr runs land --json`.",
        "test_cli_runs_worktree.py::test_status_names_the_worktree_of_a_run_in_a_worktree"
        f" + {RUNS_LAND}::test_land_with_an_unmoved_integration_branch_merges_nothing",
    ),
    (
        "It merges the integration branch, the branch checked out in the main checkout, into the run branch inside the "
        "worktree when the integration branch has a change outside `.ccpr-state/` that the run branch lacks.",
        f"{RUNS_LAND}::test_land_merges_a_moved_integration_branch_with_a_merge_commit_in_the_worktree"
        f" + {RUNS_LAND}::test_land_does_not_merge_when_the_integration_branch_moved_only_in_the_engine_state",
    ),
    (
        "The session stays in the main checkout.",
        f"{RUNS_LAND}::test_land_merges_a_moved_integration_branch_with_a_merge_commit_in_the_worktree",
    ),
    (
        "1. Exit `0`: nothing is left to resolve. `merged` says whether the command made a merge commit, and "
        "`merge_commit` names it.",
        f"{RUNS_LAND}::test_land_with_an_unmoved_integration_branch_merges_nothing"
        f" + {RUNS_LAND}::test_land_merges_a_moved_integration_branch_with_a_merge_commit_in_the_worktree",
    ),
    (
        "A run without a worktree (one started before its recipe set `worktree: true`) has nothing to land: the command "
        "exits `0` with `merged` false and `worktree` null, `exit[0]` passes, and in 4 there is no worktree, so tell the "
        "judge that there are no merge commits.",
        f"{RUNS_LAND}::test_land_of_a_run_without_a_worktree_reports_merged_false_in_json"
        " + test_cli_bugfix_run_without_worktree.py::"
        "test_a_bugfix_run_started_without_a_worktree_passes_the_landing_phase_and_closes_without_a_merge",
    ),
    (
        "2. Exit `1` and an output that lists `conflicts`: the merge is left open in the worktree.",
        f"{RUNS_LAND}::test_land_with_a_conflict_prints_the_conflicting_files_as_json_too",
    ),
    (
        "Brief `senior-developer` with the worktree path and the files, to resolve them there: edit only the conflicting "
        "files, run `git -C <worktree> add <files>`, then `git -C <worktree> commit --no-edit`.",
        f"{RUNS_LAND}::test_the_way_out_of_a_conflict_works_through_the_cli_until_land_exits_zero",
    ),
    (
        "Run `ccpr runs land --json` again and repeat until it exits `0`.",
        f"{RUNS_LAND}::test_the_way_out_of_a_conflict_works_through_the_cli_until_land_exits_zero",
    ),
    (
        "3. Exit `1` and no output on stdout: a refusal. Its message on stderr names the cause and the way out; tell the "
        "human and do not work around it.",
        f"{RUNS_LAND}::test_a_refused_landing_prints_nothing_on_stdout_in_json_mode_and_the_message_on_stderr",
    ),
    (
        "A protected path in the branch diff is the human's to decide.",
        f"{RUNS_LAND}::test_land_refuses_a_branch_that_changes_a_protected_path_naming_commit_and_path",
    ),
    (
        "4. Collect the evidence for the `code-reviewer` judge, which has no shell. List the merge commits that the run "
        "branch has and the integration branch lacks with `git -C <worktree> log --merges --format=%H refs/heads/<integration branch>..HEAD`; for each hand "
        "over its message and `git -C <worktree> show --remerge-diff <sha>`.",
        "test_texts_landing_phase.py::test_the_evidence_commands_of_the_step_show_the_merge_commit_and_its_resolution"
        " + test_texts_landing_phase.py::"
        "test_the_evidence_list_holds_every_merge_commit_of_the_run_branch_that_the_integration_branch_lacks",
    ),
    (
        "An empty `--remerge-diff` means the merge resolved no conflict.",
        "test_texts_landing_phase.py::test_the_evidence_commands_of_the_step_show_the_merge_commit_and_its_resolution",
    ),
    (
        "If the list is empty, say so; a landing without a conflict passes.",
        "test_texts_landing_phase.py::test_the_evidence_list_is_empty_when_the_landing_made_no_merge_commit"
        f" + {PHASE_TESTS}::test_the_landing_phase_without_a_conflict_passes_its_gate_with_a_review_verdict",
    ),
    (
        "5. Run `ccpr step done land`, then `ccpr gate` with the judge's verdict as `--judge exit[1]=pass` or "
        "`--judge exit[1]=fail:<note>`.",
        f"{PHASE_TESTS}::test_the_landing_phase_without_a_conflict_passes_its_gate_with_a_review_verdict",
    ),
    (
        "If `exit[0]` fails because the integration branch moved again, run `ccpr runs land --json` again and then the gate.",
        f"{PHASE_TESTS}::test_the_landing_gate_fails_landed_when_the_integration_branch_moved_since_the_landing"
        f" + {PHASE_TESTS}::test_landing_again_after_the_integration_branch_moved_lets_the_gate_pass",
    ),
]

CONSTRAINT_PINS = [
    (
        "A conflict is resolved only in the run's worktree, with `git -C <worktree> ...`; the main checkout and the run's "
        "state files (`.ccpr-state/`) are never written for it.",
        f"{RUNS_LAND}::test_land_with_a_conflict_leaves_the_merge_open_lists_the_files_and_exits_one",
    ),
    (
        "In the worktree stage by explicit path (`git -C <worktree> add <paths>`), never `git add -A` or `git add .`.",
        f"{RUNS_LAND}::test_land_refuses_a_dirty_worktree_and_committing_is_the_way_out",
    ),
]


def _ids(pins):
    return [sentence[:40] for sentence, _ref in pins]


@pytest.mark.parametrize("sentence, _ref", MANIFEST_PINS, ids=_ids(MANIFEST_PINS))
def test_the_manifest_says(sentence, _ref):
    assert sentence in _body(MANIFEST)


@pytest.mark.parametrize("sentence, _ref", STEP_PINS, ids=_ids(STEP_PINS))
def test_the_step_says(sentence, _ref):
    assert sentence in _body(STEP)


@pytest.mark.parametrize("sentence, _ref", CONSTRAINT_PINS, ids=_ids(CONSTRAINT_PINS))
def test_the_step_constraint_says(sentence, _ref):
    assert sentence in _frontmatter(STEP)["constraints"]


def test_the_step_constraints_are_exactly_the_pinned_ones():
    assert _frontmatter(STEP)["constraints"] == [sentence for sentence, _ref in CONSTRAINT_PINS]


def _stripped(text, pins):
    for sentence, _ref in pins:
        assert sentence in text, sentence
        text = text.replace(sentence, " ")
    return " ".join(text.split())


def test_nothing_but_the_pinned_sentences_remains():
    # headings are dropped by `_body`; nothing else may be left
    assert _stripped(_body(MANIFEST), MANIFEST_PINS) == ""
    assert _stripped(_body(STEP), STEP_PINS) == ""


def test_every_named_behaviour_test_exists():
    missing = []
    for _sentence, ref in [*MANIFEST_PINS, *STEP_PINS, *CONSTRAINT_PINS]:
        for part in (ref or "").split(" + "):
            if not part:
                continue
            file_name, _, test_name = part.partition("::")
            source = (TESTS / file_name).read_text(encoding="utf-8")
            if not re.search(rf"^def {re.escape(test_name)}\(", source, re.MULTILINE):
                missing.append(part)
    assert missing == []


# -- the frontmatter ---------------------------------------------------------------------------------------------


def test_the_manifest_has_senior_developer_on_the_team_and_a_fresh_code_reviewer_check_of_the_merge_commits():
    manifest = _frontmatter(MANIFEST)

    assert manifest["team"] == ["senior-developer"]
    assert manifest["steps"] == ["land"]
    landed, review = manifest["exit"]
    assert landed == {"type": "landed"}
    assert review["type"] == "review" and review["by"] == "code-reviewer" and review["fresh"] is True
    assert " ".join(review["check"].split()) == (
        "the merge commits that the run branch has and the integration branch lacks resolve their conflicts correctly "
        "and add nothing else; a landing without a conflict passes"
    )


def test_the_step_is_the_orchestrators():
    assert _frontmatter(STEP)["agent"] == "orchestrator"


# -- the evidence commands of step 4, run as written ---------------------------------------------------------------


def _evidence_commands(worktree):
    commands = re.findall(r"`(git -C <worktree> [^`]+)`", _body(STEP))
    log = next(c for c in commands if " log " in c)
    show = next(c for c in commands if " show " in c)
    return log.replace("<worktree>", shlex.quote(str(worktree))), show.replace("<worktree>", shlex.quote(str(worktree)))


def _run(command):
    result = subprocess.run(shlex.split(command), capture_output=True, text=True)
    assert result.returncode == 0, (command, result.stderr)
    return result.stdout


def test_the_evidence_commands_of_the_step_show_the_merge_commit_and_its_resolution(tmp_path):
    root = landing_project(tmp_path)
    run_id = reach_landing(root)
    worktree = worktree_of(root, run_id)
    commit_file(worktree, "shared.txt", "run side\n")
    commit_file(root, "shared.txt", "main side\n")
    assert land(root).returncode == 1  # the conflict, resolved the way the step says
    (worktree / "shared.txt").write_text("resolved by hand\n", encoding="utf-8")
    git(worktree, "add", "shared.txt")
    git(worktree, "commit", "-q", "--no-edit")
    log, show = _evidence_commands(worktree)
    log = log.replace("<integration branch>", "main")

    [merge] = _run(log).split()
    resolution = _run(show.replace("<sha>", merge))

    assert merge == git(worktree, "rev-parse", "HEAD").strip()
    assert "+resolved by hand" in resolution and "shared.txt" in resolution


def test_an_empty_remerge_diff_means_the_merge_resolved_no_conflict(tmp_path):
    root = landing_project(tmp_path)
    run_id = reach_landing(root)
    worktree = worktree_of(root, run_id)
    commit_file(worktree, "feature.txt", "feature\n")
    commit_file(root, "other.txt", "other\n")
    assert land(root).returncode == 0
    log, show = _evidence_commands(worktree)

    [merge] = _run(log.replace("<integration branch>", "main")).split()
    shown = _run(show.replace("<sha>", merge))

    assert "diff --git" not in shown and "+++" not in shown


def test_the_evidence_list_is_empty_when_the_landing_made_no_merge_commit(tmp_path):
    root = landing_project(tmp_path)
    run_id = reach_landing(root)
    worktree = worktree_of(root, run_id)
    commit_file(worktree, "feature.txt", "feature\n")
    assert land(root).returncode == 0
    log, _show = _evidence_commands(worktree)

    assert _run(log.replace("<integration branch>", "main")).split() == []


def test_the_evidence_list_holds_every_merge_commit_of_the_run_branch_that_the_integration_branch_lacks(tmp_path):
    root = landing_project(tmp_path)
    run_id = reach_landing(root)
    worktree = worktree_of(root, run_id)
    commit_file(worktree, "feature.txt", "feature\n")
    commit_file(root, "first.txt", "first\n")
    assert land(root).returncode == 0
    earlier = git(worktree, "rev-parse", "HEAD").strip()
    commit_file(root, "second.txt", "second\n")
    assert land(root).returncode == 0  # a second landing round
    latest = git(worktree, "rev-parse", "HEAD").strip()
    log, _show = _evidence_commands(worktree)

    assert _run(log.replace("<integration branch>", "main")).split() == [latest, earlier]
