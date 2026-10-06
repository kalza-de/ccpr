"""Tests for `ccpr.engine.gate`: judging a phase's exit criteria (or a
recipe's definition of done) and recording the resulting verdict.

`evaluate()` only ever runs the machine-checkable criteria (artifact,
command) and reports every other criterion (review, manual, a no-path
artifact) as `pending` -- it never writes to the run file.
`record()` acts on that same evaluation (the helper `record_verdict()` is
`record(evaluate(...))`), requires a judgement for every criterion still
pending, and is the only thing that writes
`last_gate`, advances the phase (or closes the run), and opens a gate
decision after three consecutive failures.
"""

import dataclasses
from pathlib import Path

import pytest

from ccpr._vendor import yaml
from ccpr.engine import flow, gate, gitops, inbox, runs, workitems
from ccpr.engine.workitems.files import FilesWorkItemProvider
from ccpr.resolver import ResolvedPhaseEntry, ResolvedRecipe, Resolution, Source
from ccpr.schema.config import ProjectConfig, WorkItemsConfig
from ccpr.schema.criteria import (
    ArtifactCriterion,
    CommandCriterion,
    InboxCriterion,
    ManualCriterion,
    ReviewCriterion,
    UnchangedCriterion,
    WorkItemsCriterion,
)
from ccpr.schema.frontmatter import extract_frontmatter
from ccpr.schema.phase import PhaseManifest
from ccpr.schema.recipe import MilestonePolicy, PhaseEntry, Recipe, WorkItemPolicy
from ccpr.schema.run import Decision

from _engine_test_helpers import FILES_WORK_ITEMS_CONFIG, commit_all, commit_run_file_as_engine, decide_repeat, evaluate_report, git, init_repo, record_verdict


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


@pytest.fixture
def ccpr_root(tmp_path):
    root = tmp_path / "ccpr"
    init_repo(root)
    (root / "README.md").write_text("ccpr\n")
    commit_all(root, "ccpr base")
    return root


def _log(root):
    return git(root, "log", "--oneline").strip().splitlines()


def _config(**kwargs):
    return ProjectConfig(version=1, work_items=WorkItemsConfig(provider="files"), companion_level="phase", **kwargs)


def _manifest(phase_id, *, exit=None, gate_by=None, read_only=False, tags=None, team=None, may_change=None):
    return PhaseManifest(
        id=phase_id,
        title=phase_id.title(),
        tags=tags or [],
        team=team or [],
        inputs=[],
        outputs=[],
        steps=[],
        exit=exit or [],
        gate_by=gate_by,
        read_only=read_only,
        may_change=may_change or [],
    )


def _resolution(
    recipe_id,
    phase_ids,
    manifests,
    *,
    dod=None,
    source=None,
    work_item_mode="none",
    milestone_mode="none",
    outcomes=None,
):
    source = source or Source("ccpr", "ccpr", Path("/dev/null"))
    outcomes = outcomes or {}
    recipe = Recipe(
        id=recipe_id,
        version=1,
        title=recipe_id.title(),
        summary="test recipe",
        work_item=WorkItemPolicy(mode=work_item_mode),
        milestone=MilestonePolicy(mode=milestone_mode),
        phases=[PhaseEntry(use=pid, outcomes=outcomes.get(pid)) for pid in phase_ids],
        dod=dod,
    )
    phases = [
        ResolvedPhaseEntry(
            use=pid,
            manifest=manifests[pid],
            steps=[],
            step_groups=[],
            team=manifests[pid].team,
            gate_by=manifests[pid].gate_by,
            outcomes=outcomes.get(pid),
            repeat=None,
        )
        for pid in phase_ids
    ]
    resolved = ResolvedRecipe(recipe=recipe, source=source, path=Path("/dev/null"), phases=phases)
    return Resolution(sources=[source], recipes={recipe_id: resolved}, errors=[], warnings=[])


# ---------------------------------------------------------------------------
# artifact criterion
# ---------------------------------------------------------------------------


def test_evaluate_artifact_criterion_a_heading_match_is_not_a_substring_match(project, ccpr_root):
    (project / "docs").mkdir()
    (project / "docs" / "SECURITY.md").write_text(
        "This document discusses Auth flows, but has no such heading.\n"
    )
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="docs/SECURITY.md", sections=["Auth"])])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].id == "exit[0]"
    assert report.criteria[0].type == "artifact"
    assert report.criteria[0].status == "fail"
    assert "Auth" in report.criteria[0].detail


def test_evaluate_artifact_criterion_passes_on_a_real_heading(project, ccpr_root):
    (project / "docs").mkdir()
    (project / "docs" / "SECURITY.md").write_text("# Auth\n\nDetails.\n")
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="docs/SECURITY.md", sections=["Auth"])])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "pass"


def test_evaluate_artifact_criterion_rejects_an_absolute_path(project, ccpr_root):
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="/etc/passwd")])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "error"


def test_evaluate_artifact_criterion_rejects_a_path_escaping_the_project(project, ccpr_root):
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="../outside.md")])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "error"


def test_evaluate_artifact_criterion_ignores_a_heading_like_line_inside_a_fenced_code_block(project, ccpr_root):
    (project / "docs").mkdir()
    (project / "docs" / "SECURITY.md").write_text(
        "Example config:\n\n```yaml\n# Auth\nenabled: true\n```\n"
    )
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="docs/SECURITY.md", sections=["Auth"])])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "fail"


def test_evaluate_artifact_criterion_requires_whitespace_before_a_trailing_hash(project, ccpr_root):
    (project / "docs").mkdir()
    (project / "docs" / "SECURITY.md").write_text("# C#\n\nDetails.\n")
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="docs/SECURITY.md", sections=["C#"])])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "pass"


def test_evaluate_artifact_criterion_rejects_an_oversized_file(project, ccpr_root):
    (project / "docs").mkdir()
    big = "x" * (gate._MAX_ARTIFACT_READ_SIZE + 1)
    (project / "docs" / "BIG.md").write_text(big)
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="docs/BIG.md", sections=["Auth"])])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "error"


def test_evaluate_artifact_criterion_rejects_a_non_regular_file(project, ccpr_root):
    import os

    (project / "docs").mkdir()
    fifo_path = project / "docs" / "FIFO.md"
    os.mkfifo(fifo_path)
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="docs/FIFO.md")])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "error"


def test_evaluate_artifact_criterion_with_no_path_is_pending_review_by_gate_by(project, ccpr_root):
    manifest = _manifest(
        "review",
        gate_by="qa",
        exit=[ArtifactCriterion(type="artifact", check="the design doc reads well")],
    )
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "pending"
    assert report.criteria[0].judge == "qa"


# ---------------------------------------------------------------------------
# artifact criterion: path placeholders ({run}/{phase}/{iteration})
# ---------------------------------------------------------------------------


def test_evaluate_artifact_criterion_substitutes_run_phase_iteration_placeholders(project, ccpr_root):
    manifest = _manifest(
        "review",
        exit=[ArtifactCriterion(type="artifact", path="docs/reviews/{run}-{phase}-{iteration}.md")],
    )
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)
    (project / "docs" / "reviews").mkdir(parents=True)
    (project / "docs" / "reviews" / f"{state.run}-review-0.md").write_text("the report\n")

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "pass"


def test_evaluate_artifact_criterion_placeholder_path_not_found_is_a_clear_fail(project, ccpr_root):
    manifest = _manifest(
        "review",
        exit=[ArtifactCriterion(type="artifact", path="docs/reviews/{run}-{phase}-{iteration}.md")],
    )
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "fail"
    assert f"{state.run}-review-0.md" in report.criteria[0].detail


# ---------------------------------------------------------------------------
# artifact criterion: fresh_head
# ---------------------------------------------------------------------------


def _write_report(project, path, *, reviewed_head, body="Report body.\n"):
    full = project / path
    full.parent.mkdir(parents=True, exist_ok=True)
    full.write_text(f"---\nreviewed_head: {reviewed_head}\n---\n{body}")


def test_evaluate_artifact_criterion_fresh_head_passes_when_reviewed_head_is_current(project, ccpr_root):
    manifest = _manifest(
        "review", exit=[ArtifactCriterion(type="artifact", path="docs/REVIEW.md", fresh_head=True)]
    )
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)
    _write_report(project, "docs/REVIEW.md", reviewed_head=gitops.rev_parse_head(project))

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "pass"


def test_evaluate_artifact_criterion_fresh_head_fails_when_head_moved_on_since_the_review(project, ccpr_root):
    manifest = _manifest(
        "review", exit=[ArtifactCriterion(type="artifact", path="docs/REVIEW.md", fresh_head=True)]
    )
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)
    stale_head = gitops.rev_parse_head(project)
    _write_report(project, "docs/REVIEW.md", reviewed_head=stale_head)
    (project / "CHANGE.md").write_text("one more change after the review\n")
    commit_all(project, "a change after the review")

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "fail"
    assert "stale" in report.criteria[0].detail.lower() or "re-review" in report.criteria[0].detail.lower()


def _fresh_head_case(project, ccpr_root):
    manifest = _manifest(
        "review", exit=[ArtifactCriterion(type="artifact", path="docs/REVIEW.md", fresh_head=True)]
    )
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)
    reviewed = gitops.rev_parse_head(project)
    _write_report(project, "docs/REVIEW.md", reviewed_head=reviewed)
    return resolution, state, reviewed


def _fresh_head_status(resolution, project, state):
    return evaluate_report(resolution, project, state.run, None).criteria[0].status


def test_fresh_head_stays_fresh_when_only_engine_state_was_committed_since(project, ccpr_root):
    resolution, state, _ = _fresh_head_case(project, ccpr_root)
    (project / ".ccpr-state").mkdir(exist_ok=True)
    (project / ".ccpr-state" / "note.yml").write_text("a: 1\n")
    commit_all(project, "engine state")

    assert _fresh_head_status(resolution, project, state) == "pass"


def test_fresh_head_stays_fresh_when_the_report_itself_was_committed(project, ccpr_root):
    resolution, state, _ = _fresh_head_case(project, ccpr_root)
    commit_all(project, "the report")

    assert _fresh_head_status(resolution, project, state) == "pass"


@pytest.mark.parametrize(
    "stray",
    [".ccpr-statex/f", "sub/.ccpr-state/f", "docs/REVIEW.md.bak", "docs/other.md", "-n", "a b/$(x).md"],
)
def test_fresh_head_is_stale_when_any_other_path_changed(project, ccpr_root, stray):
    resolution, state, _ = _fresh_head_case(project, ccpr_root)
    target = project / stray
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("x\n")
    commit_all(project, "other change")

    assert _fresh_head_status(resolution, project, state) == "fail"


def test_fresh_head_is_stale_when_another_file_was_deleted_since(project, ccpr_root):
    (project / "old.md").write_text("x\n")
    commit_all(project, "add old")
    resolution, state, _ = _fresh_head_case(project, ccpr_root)
    git(project, "rm", "-q", "old.md")
    git(project, "commit", "-q", "-m", "delete old")

    assert _fresh_head_status(resolution, project, state) == "fail"


def test_fresh_head_is_stale_when_a_file_was_renamed_out_of_engine_state(project, ccpr_root):
    (project / ".ccpr-state").mkdir(exist_ok=True)
    (project / ".ccpr-state" / "n.yml").write_text("a: 1\n")
    commit_all(project, "state file")
    resolution, state, _ = _fresh_head_case(project, ccpr_root)
    git(project, "mv", ".ccpr-state/n.yml", "n.yml")
    git(project, "commit", "-q", "-m", "move out")

    assert _fresh_head_status(resolution, project, state) == "fail"


def test_fresh_head_is_stale_when_reviewed_head_is_not_an_ancestor_of_head(project, ccpr_root):
    resolution, state, reviewed = _fresh_head_case(project, ccpr_root)
    git(project, "checkout", "-q", "--orphan", "other")
    git(project, "commit", "-q", "--allow-empty", "-m", "unrelated")
    side = gitops.rev_parse_head(project)
    git(project, "checkout", "-q", "-f", reviewed)
    _write_report(project, "docs/REVIEW.md", reviewed_head=side)

    assert _fresh_head_status(resolution, project, state) == "fail"


def test_fresh_head_is_stale_when_reviewed_head_is_an_unknown_commit(project, ccpr_root):
    resolution, state, _ = _fresh_head_case(project, ccpr_root)
    _write_report(project, "docs/REVIEW.md", reviewed_head="0" * 40)

    assert _fresh_head_status(resolution, project, state) == "fail"


def test_evaluate_artifact_criterion_fresh_head_fails_when_the_field_is_missing(project, ccpr_root):
    manifest = _manifest(
        "review", exit=[ArtifactCriterion(type="artifact", path="docs/REVIEW.md", fresh_head=True)]
    )
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)
    (project / "docs").mkdir()
    (project / "docs" / "REVIEW.md").write_text("---\nverdict: passed\n---\nNo reviewed_head here.\n")

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "fail"
    assert "reviewed_head" in report.criteria[0].detail


def test_evaluate_artifact_criterion_fresh_head_rejects_a_short_sha_bypass_attempt(project, ccpr_root):
    manifest = _manifest(
        "review", exit=[ArtifactCriterion(type="artifact", path="docs/REVIEW.md", fresh_head=True)]
    )
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)
    full_head = gitops.rev_parse_head(project)
    _write_report(project, "docs/REVIEW.md", reviewed_head=full_head[:7])

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "fail"


def test_evaluate_artifact_criterion_fresh_head_fails_with_no_frontmatter_at_all(project, ccpr_root):
    manifest = _manifest(
        "review", exit=[ArtifactCriterion(type="artifact", path="docs/REVIEW.md", fresh_head=True)]
    )
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)
    (project / "docs").mkdir()
    (project / "docs" / "REVIEW.md").write_text("Just prose, no frontmatter fences at all.\n")

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "fail"


def test_evaluate_artifact_criterion_combines_fresh_head_and_sections_like_holistic_review_does(
    project, ccpr_root
):
    """Pins the exact shape the shipped `holistic-review` phase uses:
    one artifact criterion checking both `fresh_head` and `sections` at
    once -- a single read must satisfy both, in either order of defect.
    """
    manifest = _manifest(
        "review",
        exit=[
            ArtifactCriterion(
                type="artifact", path="docs/REVIEW.md", sections=["Critical", "Verdict"], fresh_head=True
            )
        ],
    )
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    # Fresh HEAD, but missing a required section -- fresh_head alone
    # must not be enough to pass.
    _write_report(
        project, "docs/REVIEW.md", reviewed_head=gitops.rev_parse_head(project), body="## Critical\nNone.\n"
    )
    report = evaluate_report(resolution, project, state.run, None)
    assert report.criteria[0].status == "fail"
    assert "Verdict" in report.criteria[0].detail

    # Both current and complete -- passes.
    _write_report(
        project,
        "docs/REVIEW.md",
        reviewed_head=gitops.rev_parse_head(project),
        body="## Critical\nNone.\n\n## Verdict\nApprove.\n",
    )
    report = evaluate_report(resolution, project, state.run, None)
    assert report.criteria[0].status == "pass"

    # Complete, but stale -- fresh_head still catches it even though
    # sections are all present.
    (project / "CHANGE.md").write_text("a change after the review\n")
    commit_all(project, "a change after the review")
    report = evaluate_report(resolution, project, state.run, None)
    assert report.criteria[0].status == "fail"
    assert "stale" in report.criteria[0].detail.lower()


# ---------------------------------------------------------------------------
# command criterion
# ---------------------------------------------------------------------------


def test_evaluate_command_criterion_pass(project, ccpr_root):
    manifest = _manifest("build", exit=[CommandCriterion(type="command", run="ok")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, _config(commands={"ok": "true"}))

    assert report.criteria[0].status == "pass"


def test_evaluate_command_criterion_fail(project, ccpr_root):
    manifest = _manifest("build", exit=[CommandCriterion(type="command", run="bad")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, _config(commands={"bad": "false"}))

    assert report.criteria[0].status == "fail"


def test_evaluate_command_criterion_could_not_be_started_is_an_error_not_a_fail(project, ccpr_root):
    manifest = _manifest("build", exit=[CommandCriterion(type="command", run="ghost")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"ghost": "this-binary-does-not-exist-anywhere-really"})

    report = evaluate_report(resolution, project, state.run, config)

    assert report.criteria[0].status == "error"


def test_evaluate_command_criterion_unknown_command_name_is_an_error(project, ccpr_root):
    manifest = _manifest("build", exit=[CommandCriterion(type="command", run="unregistered")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, _config(commands={"other": "true"}))

    assert report.criteria[0].status == "error"


def test_evaluate_command_criterion_unparseable_command_string_is_an_error(project, ccpr_root):
    """A malformed `commands:` entry (e.g. an unterminated quote) makes
    `shlex.split()` raise `ValueError` -- must degrade to an `error`
    criterion, not propagate and crash the whole gate evaluation.
    """
    manifest = _manifest("build", exit=[CommandCriterion(type="command", run="broken")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"broken": "echo 'unterminated"})

    report = evaluate_report(resolution, project, state.run, config)

    assert report.criteria[0].status == "error"
    assert "could not parse" in report.criteria[0].detail


def test_evaluate_command_criterion_blank_command_string_is_an_error(project, ccpr_root):
    """A `commands:` entry that's all whitespace parses to an empty
    argv -- distinct from "unknown command name" (no matching config
    entry at all) and from "unparseable" (a shlex syntax error).
    """
    manifest = _manifest("build", exit=[CommandCriterion(type="command", run="blank")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"blank": "   "})

    report = evaluate_report(resolution, project, state.run, config)

    assert report.criteria[0].status == "error"
    assert "empty command" in report.criteria[0].detail


def test_evaluate_command_criterion_no_config_is_an_error(project, ccpr_root):
    manifest = _manifest("build", exit=[CommandCriterion(type="command", run="tests")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "error"


# ---------------------------------------------------------------------------
# evaluate(): preview verdict, no state change
# ---------------------------------------------------------------------------


def test_evaluate_does_not_write_to_the_run_file(project, ccpr_root):
    manifest = _manifest("build", exit=[ReviewCriterion(type="review", by="reviewer", check="looks good")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)
    log_before = _log(project)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.verdict is None
    assert runs.load_run(project, state.run).last_gate is None
    assert _log(project) == log_before


def test_evaluate_includes_inbox_counts(project, ccpr_root):
    manifest = _manifest("build")
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.inbox == {"open": 0, "high": 0, "new": 0, "incoming": 0}


# ---------------------------------------------------------------------------
# record_verdict(): judgements, passing, advancing
# ---------------------------------------------------------------------------


def test_record_verdict_with_judgements_passes_and_advances_with_one_boundary_commit(project, ccpr_root):
    build = _manifest(
        "build",
        exit=[
            ReviewCriterion(type="review", by="reviewer", check="looks good"),
            ManualCriterion(type="manual", check="human ok"),
        ],
    )
    done = _manifest("done")
    resolution = _resolution("pb", ["build", "done"], {"build": build, "done": done})
    state = runs.start(resolution, "pb", project, ccpr_root)
    log_before = _log(project)

    preview = evaluate_report(resolution, project, state.run, None)
    assert {c.status for c in preview.criteria} == {"pending"}
    assert preview.verdict is None

    report = record_verdict(
        resolution,
        project,
        state.run,
        None,
        judgements={"exit[0]": (True, "reviewer signed off"), "exit[1]": (True, "confirmed")},
    )

    assert report.verdict == "passed"
    updated = runs.load_run(project, state.run)
    assert updated.phase == "done"
    assert updated.last_gate.verdict == "passed"
    assert updated.last_gate.failed == []
    assert (updated.last_gate.phase, updated.last_gate.iteration) == ("build", 0)
    assert len(_log(project)) == len(log_before) + 1


def test_record_verdict_rejects_a_negative_judgement_and_does_not_advance(project, ccpr_root):
    build = _manifest("build", exit=[ReviewCriterion(type="review", by="reviewer", check="looks good")])
    done = _manifest("done")
    resolution = _resolution("pb", ["build", "done"], {"build": build, "done": done})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = record_verdict(
        resolution, project, state.run, None, judgements={"exit[0]": (False, "not ready")}
    )

    assert report.verdict == "failed"
    # `closed`/`result`/`handoff` all default to False/None/None and are
    # only ever reassigned on the *passing* branch -- a failed verdict
    # must never report a run as closed (see record_verdict()'s initial
    # `closed, close_result, handoff = False, None, None`).
    assert report.closed is False
    assert report.result is None
    assert report.handoff is None
    updated = runs.load_run(project, state.run)
    assert updated.phase == "build"


def test_record_verdict_raises_when_a_pending_criterion_has_no_judgement(project, ccpr_root):
    build = _manifest("build", exit=[ReviewCriterion(type="review", by="reviewer", check="looks good")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)

    with pytest.raises(gate.MissingJudgementError):
        record_verdict(resolution, project, state.run, None, judgements={})

    assert runs.load_run(project, state.run).last_gate is None


def test_record_verdict_never_lets_a_supplied_judgement_override_a_machine_result(project, ccpr_root):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="bad")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"bad": "false"})

    report = record_verdict(
        resolution, project, state.run, config, judgements={"exit[0]": (True, "trust me")}
    )

    assert report.verdict == "failed"
    assert report.criteria[0].status == "fail"


# ---------------------------------------------------------------------------
# DoD
# ---------------------------------------------------------------------------


def test_gate_attempts_do_not_leak_from_the_last_phase_gate_into_dod(project, ccpr_root):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution(
        "pb", ["build"], {"build": build}, dod=[CommandCriterion(type="command", run="checks")]
    )
    state = runs.start(resolution, "pb", project, ccpr_root)
    config_fail = _config(commands={"checks": "false"})
    config_pass = _config(commands={"checks": "true"})

    # two failed phase-gate attempts, then a pass on the third
    record_verdict(resolution, project, state.run, config_fail, judgements={})
    record_verdict(resolution, project, state.run, config_fail, judgements={})
    passed = record_verdict(resolution, project, state.run, config_pass, judgements={})
    assert passed.verdict == "passed"

    updated = runs.load_run(project, state.run)
    assert updated.gate_attempts == 0

    dod_report = evaluate_report(resolution, project, state.run, config_fail)
    assert dod_report.scope == "dod"
    assert dod_report.attempt == 1


def test_dod_pass_closes_the_run(project, ccpr_root):
    build = _manifest("build")
    resolution = _resolution("pb", ["build"], {"build": build}, dod=[ManualCriterion(type="manual", check="ship it")])
    state = runs.start(resolution, "pb", project, ccpr_root)
    record_verdict(resolution, project, state.run, None, judgements={})

    report = evaluate_report(resolution, project, state.run, None)
    assert report.scope == "dod"

    final = record_verdict(resolution, project, state.run, None, judgements={"dod[0]": (True, "shipped")})

    assert final.verdict == "passed"
    assert final.closed is True
    assert final.result == "done"
    assert final.handoff is None
    assert runs.load_run(project, state.run).status == "closed"


def test_dod_pass_mirrors_the_work_item_to_done(project, ccpr_root):
    """`_advance()`'s `config` threading (IC-17) reaches
    `runs.close()`'s `work_items_config` all the way from
    `record_verdict()`'s own `config` argument.
    """
    build = _manifest("build")
    resolution = _resolution(
        "pb", ["build"], {"build": build}, dod=[ManualCriterion(type="manual", check="ship it")],
        work_item_mode="optional",
    )
    config = _config()
    item = FilesWorkItemProvider(project).create_item(title="ship it", type="task", priority="medium")
    state = runs.start(resolution, "pb", project, ccpr_root, work_item=item.fields.id, work_items_config=config.work_items)
    record_verdict(resolution, project, state.run, config, judgements={})

    record_verdict(resolution, project, state.run, config, judgements={"dod[0]": (True, "shipped")})

    assert FilesWorkItemProvider(project).get_item(item.fields.id).fields.state == "done"


def test_dod_with_multiple_criteria_evaluates_every_one_of_them(project, ccpr_root):
    """`_run_criteria()`'s DoD loop iterates `resolved.recipe.dod or
    []` -- with two-or-more DoD criteria, every one of them must show up
    in the report. (`test_dod_pass_closes_the_run` alone can't catch a
    "zero criteria evaluated" regression: `_compute_verdict([])` is
    vacuously "passed", so that test's assertions all still hold even
    if the DoD loop silently evaluated nothing.)
    """
    build = _manifest("build")
    resolution = _resolution(
        "pb",
        ["build"],
        {"build": build},
        dod=[
            ManualCriterion(type="manual", check="ship it"),
            ManualCriterion(type="manual", check="notify support"),
        ],
    )
    state = runs.start(resolution, "pb", project, ccpr_root)
    record_verdict(resolution, project, state.run, None, judgements={})

    report = evaluate_report(resolution, project, state.run, None)

    assert report.scope == "dod"
    assert [c.id for c in report.criteria] == ["dod[0]", "dod[1]"]


def test_a_dod_close_that_fails_its_own_preflight_leaves_the_run_file_committed_and_untouched(
    project, ccpr_root
):
    """For the DoD scope `_advance()` calls `runs.close(..., mirror="done")`,
    whose provider preflight can fail before the run file is touched. `record()`
    writes nothing of its own ahead of a close, so the run is neither stranded
    nor left with an uncommitted change, and a retry closes it.
    """
    build = _manifest("build")
    resolution = _resolution(
        "pb",
        ["build"],
        {"build": build},
        work_item_mode="optional",
        dod=[CommandCriterion(type="command", run="checks")],
    )
    config = _config(commands={"checks": "true"})
    item = FilesWorkItemProvider(project).create_item(title="t", type="task", priority="medium")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=item.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )
    # Pass the (criterion-less) phase gate first, reaching DodDue.
    record_verdict(resolution, project, state.run, config, judgements={})

    (project / ".ccpr-state" / "workitems" / "wi-badbad.md").write_text(
        "---\nid: wi-badbad\ntitle: broken\n---\n", encoding="utf-8"
    )
    with pytest.raises(runs.WorkItemUnavailableError):
        record_verdict(resolution, project, state.run, config, judgements={})

    reloaded = runs.load_run(project, state.run)
    assert reloaded.status == "open"
    assert git(project, "status", "--porcelain", "--", ".ccpr-state/runs") == ""

    (project / ".ccpr-state" / "workitems" / "wi-badbad.md").unlink()
    report = record_verdict(resolution, project, state.run, config, judgements={})

    assert report.closed is True
    assert report.result == "done"
    assert runs.load_run(project, state.run).status == "closed"
    assert FilesWorkItemProvider(project).get_item(item.fields.id).fields.state == "done"


def test_evaluate_reports_closed_as_false_before_any_verdict_is_recorded(project, ccpr_root):
    build = _manifest("build")
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.closed is False
    assert report.result is None
    assert report.handoff is None


def test_record_verdict_with_an_end_outcome_closes_the_run_and_reports_it(project, ccpr_root):
    triage = _manifest("triage")
    resolution = _resolution(
        "pb", ["triage"], {"triage": triage}, outcomes={"triage": {"reject": "end:rejected"}}
    )
    state = runs.start(resolution, "pb", project, ccpr_root)
    flow.record_outcome(resolution, project, state.run, "reject")

    report = record_verdict(resolution, project, state.run, None, judgements={})

    assert report.verdict == "passed"
    assert report.closed is True
    assert report.result == "rejected"
    assert report.handoff is None
    assert runs.load_run(project, state.run).status == "closed"


def test_record_verdict_with_a_handoff_outcome_reports_the_handoff_target(project, ccpr_root):
    triage = _manifest("triage")
    resolution = _resolution(
        "pb", ["triage"], {"triage": triage}, outcomes={"triage": {"escalate": "handoff:incident-response"}}
    )
    state = runs.start(resolution, "pb", project, ccpr_root)
    flow.record_outcome(resolution, project, state.run, "escalate")

    report = record_verdict(resolution, project, state.run, None, judgements={})

    assert report.closed is True
    assert report.result == "handoff"
    assert report.handoff == "incident-response"


def test_record_verdict_with_a_continuing_outcome_does_not_close_the_run(project, ccpr_root):
    triage = _manifest("triage")
    build = _manifest("build")
    resolution = _resolution(
        "pb",
        ["triage", "build"],
        {"triage": triage, "build": build},
        outcomes={"triage": {"bug": "continue"}},
    )
    state = runs.start(resolution, "pb", project, ccpr_root)
    flow.record_outcome(resolution, project, state.run, "bug")

    report = record_verdict(resolution, project, state.run, None, judgements={})

    assert report.closed is False
    assert report.result is None
    assert report.handoff is None
    assert runs.load_run(project, state.run).phase == "build"


# ---------------------------------------------------------------------------
# three failures -> decision -> pass-with-conditions creates/links work items
# (IC-17, IC-52)
# ---------------------------------------------------------------------------


def _fail_three_times(resolution, project, run_id, config):
    for attempt in (1, 2, 3):
        report = record_verdict(resolution, project, run_id, config, judgements={})
        assert report.verdict == "failed"
        assert report.attempt == attempt
    updated = runs.load_run(project, run_id)
    open_decisions = [d for d in updated.decisions if d.state == "open"]
    assert len(open_decisions) == 1
    return open_decisions[0]


def test_three_failures_open_a_decision_then_pass_with_conditions_defers_a_new_item(project, ccpr_root):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    done = _manifest("done", exit=[ManualCriterion(type="manual", check="final check")])
    resolution = _resolution("pb", ["build", "done"], {"build": build, "done": done})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    with pytest.raises(gate.GateDecisionPendingError):
        evaluate_report(resolution, project, state.run, config)

    gate.decide(
        resolution, project, state.run, decision.id, "pass-with-conditions",
        defer=["fix the check before shipping"], config=config,
    )

    updated = runs.load_run(project, state.run)
    assert updated.phase == "done"
    assert updated.gate_attempts == 0
    assert updated.last_gate.verdict == "passed_with_conditions"
    assert (updated.last_gate.phase, updated.last_gate.iteration) == ("build", 0)
    assert len(updated.deferred_items) == 1

    provider = FilesWorkItemProvider(project)
    created = provider.get_item(updated.deferred_items[0])
    assert created.fields.title == "fix the check before shipping"
    assert created.fields.type == "task"
    assert created.fields.priority == "medium"
    assert created.fields.state == "open"
    assert created.fields.parent is None  # the run has no work item to parent it to
    assert created.fields.source == decision.id


def test_pass_with_conditions_defer_parents_the_new_item_to_the_runs_epic(project, ccpr_root):
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="the epic", type="epic", priority="medium", state="open")

    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    runs.update(project, state.run, "test", work_item=epic.fields.id)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    gate.decide(
        resolution, project, state.run, decision.id, "pass-with-conditions",
        defer=["follow-up work"], config=config,
    )

    updated = runs.load_run(project, state.run)
    created = provider.get_item(updated.deferred_items[0])
    assert created.fields.parent == epic.fields.id


def test_pass_with_conditions_defer_does_not_parent_to_a_non_epic_work_item(project, ccpr_root):
    provider = FilesWorkItemProvider(project)
    story = provider.create_item(title="a story, not an epic", type="story", priority="medium", state="open")

    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    runs.update(project, state.run, "test", work_item=story.fields.id)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    gate.decide(
        resolution, project, state.run, decision.id, "pass-with-conditions",
        defer=["follow-up work"], config=config,
    )

    updated = runs.load_run(project, state.run)
    created = provider.get_item(updated.deferred_items[0])
    assert created.fields.parent is None


def test_pass_with_conditions_links_an_existing_open_item_without_modifying_it(project, ccpr_root):
    provider = FilesWorkItemProvider(project)
    existing = provider.create_item(title="already tracked", type="bug", priority="high", state="open")

    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    gate.decide(
        resolution, project, state.run, decision.id, "pass-with-conditions",
        items=[existing.fields.id], config=config,
    )

    updated = runs.load_run(project, state.run)
    assert updated.deferred_items == [existing.fields.id]
    unchanged = provider.get_item(existing.fields.id)
    assert unchanged == existing  # decide() never reparents/re-sources a linked item


def test_pass_with_conditions_milestone_applies_only_to_created_items(project, ccpr_root):
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("sprint-1")
    existing = provider.create_item(title="already tracked", type="bug", priority="high", state="open")

    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    gate.decide(
        resolution, project, state.run, decision.id, "pass-with-conditions",
        defer=["follow-up work"], items=[existing.fields.id], milestone="sprint-1", config=config,
    )

    updated = runs.load_run(project, state.run)
    created_id = next(i for i in updated.deferred_items if i != existing.fields.id)
    assert provider.get_item(created_id).fields.milestone == "sprint-1"
    assert provider.get_item(existing.fields.id).fields.milestone is None


def test_pass_with_conditions_at_dod_scope_does_not_parent_the_deferred_item_to_the_closing_epic(project, ccpr_root):
    """A DoD-scope pass-with-conditions mirrors the run's epic to
    `done` in the very same call that creates the `--defer` item(s)
    (see `_advance()`'s `scope == "dod"` branch, which always closes).
    Parenting the new item to that epic -- the way a *phase*-scope
    pass-with-conditions does (see
    `test_pass_with_conditions_defer_parents_the_new_item_to_the_runs_epic`)
    -- would leave a `done` epic with a freshly created open child. The
    item must come out unparented, with the epic named in its body so
    the link back isn't lost entirely.
    """
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="the epic", type="epic", priority="medium", state="open")

    build = _manifest("build")
    resolution = _resolution(
        "pb", ["build"], {"build": build}, work_item_mode="optional",
        dod=[CommandCriterion(type="command", run="checks")],
    )
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )
    config_fail = _config(commands={"checks": "false"})
    record_verdict(resolution, project, state.run, config_fail, judgements={})
    decision = _fail_three_times(resolution, project, state.run, config_fail)
    assert decision.kind == "dod-gate"

    before_ids = {item.fields.id for item in provider.list_items()}

    gate.decide(
        resolution, project, state.run, decision.id, "pass-with-conditions",
        defer=["fix the check before shipping"], config=config_fail,
    )

    after_ids = {item.fields.id for item in provider.list_items()}
    created = provider.get_item((after_ids - before_ids).pop())

    assert created.fields.parent is None
    assert epic.fields.id in created.body
    assert provider.get_item(epic.fields.id).fields.state == "done"


def test_pass_with_conditions_at_dod_scope_still_applies_the_milestone_to_the_unparented_item(project, ccpr_root):
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    epic = provider.create_item(title="the epic", type="epic", priority="medium", state="open")

    build = _manifest("build")
    resolution = _resolution(
        "pb", ["build"], {"build": build}, work_item_mode="optional",
        dod=[CommandCriterion(type="command", run="checks")],
    )
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )
    config_fail = _config(commands={"checks": "false"})
    record_verdict(resolution, project, state.run, config_fail, judgements={})
    decision = _fail_three_times(resolution, project, state.run, config_fail)

    before_ids = {item.fields.id for item in provider.list_items()}

    gate.decide(
        resolution, project, state.run, decision.id, "pass-with-conditions",
        defer=["ship the follow-up separately"], milestone="release-1", config=config_fail,
    )

    after_ids = {item.fields.id for item in provider.list_items()}
    created = provider.get_item((after_ids - before_ids).pop())

    assert created.fields.parent is None
    assert created.fields.milestone == "release-1"


def test_pass_with_conditions_at_dod_scope_closes_a_run_with_no_work_item(project, ccpr_root):
    """Regression (fix pass #2 follow-up, found by the full-suite run
    after item 1): `decide()`'s pass-with-conditions resolves a
    provider unconditionally (for --defer/--item, regardless of
    whether *this run* has a work_item at all) and now forwards it to
    `_advance()` -> `runs.close(provider=...)`. `close()` used to treat
    "a provider was given" as "a mirror is needed" -- but a run with no
    `work_item` needs no mirror at all (`needs_mirror` is `False`
    regardless of `mirror`), so it must not call `_mirror_close()` just
    because a provider happens to be sitting there for an unrelated
    reason. Before this fix this raised WorkItemMirrorError trying to
    set_state(None, "done").
    """
    build = _manifest("build")
    resolution = _resolution(
        "pb", ["build"], {"build": build}, dod=[CommandCriterion(type="command", run="checks")]
    )
    state = runs.start(resolution, "pb", project, ccpr_root)
    config_fail = _config(commands={"checks": "false"})
    record_verdict(resolution, project, state.run, config_fail, judgements={})
    decision = _fail_three_times(resolution, project, state.run, config_fail)
    assert decision.kind == "dod-gate"

    gate.decide(
        resolution, project, state.run, decision.id, "pass-with-conditions",
        defer=["fix the check before shipping"], config=config_fail,
    )

    assert runs.load_run(project, state.run).status == "closed"


def test_pass_with_conditions_at_dod_scope_does_not_health_check_the_provider_twice(
    project, ccpr_root, monkeypatch
):
    """Regression (IC-17 fix pass #2, item 1): `decide()` already
    resolves+health-checks the provider once (`provider = _workitems_provider(...)`)
    before creating/linking any item; `_advance()`'s DoD-scope branch
    used to ignore that and let `runs.close()` health-check it *again*
    from scratch. Count `health_check()` calls to prove there is now
    only one.
    """
    build = _manifest("build")
    resolution = _resolution(
        "pb", ["build"], {"build": build}, work_item_mode="optional",
        dod=[CommandCriterion(type="command", run="checks")],
    )
    item = FilesWorkItemProvider(project).create_item(title="t", type="task", priority="medium")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=item.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )
    config_fail = _config(commands={"checks": "false"})
    record_verdict(resolution, project, state.run, config_fail, judgements={})  # -> DodDue, gate_attempts=0
    decision = _fail_three_times(resolution, project, state.run, config_fail)
    assert decision.kind == "dod-gate"

    calls = []
    real_health_check = FilesWorkItemProvider.health_check

    def _counting_health_check(self):
        calls.append(1)
        return real_health_check(self)

    monkeypatch.setattr(FilesWorkItemProvider, "health_check", _counting_health_check)

    gate.decide(
        resolution, project, state.run, decision.id, "pass-with-conditions",
        defer=["fix the check before shipping"], config=config_fail,
    )

    assert len(calls) == 1


def test_pass_with_conditions_names_the_created_items_when_recording_the_decision_itself_fails(
    project, ccpr_root, monkeypatch
):
    build = _manifest("build")
    resolution = _resolution(
        "pb", ["build"], {"build": build}, work_item_mode="optional",
        dod=[CommandCriterion(type="command", run="checks")],
    )
    item = FilesWorkItemProvider(project).create_item(title="t", type="task", priority="medium")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=item.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )
    config_fail = _config(commands={"checks": "false"})
    record_verdict(resolution, project, state.run, config_fail, judgements={})
    decision = _fail_three_times(resolution, project, state.run, config_fail)
    real_commit_only = gitops.commit_only

    def _reject_the_decision_commit(repo_root, path, message):
        if "gate-decision" in message:
            raise gitops.GitError("simulated git-hook rejection")
        return real_commit_only(repo_root, path, message)

    monkeypatch.setattr(runs.gitops, "commit_only", _reject_the_decision_commit)

    with pytest.raises(gate.DeferredItemCreationError) as excinfo:
        gate.decide(
            resolution, project, state.run, decision.id, "pass-with-conditions",
            defer=["fix the check before shipping"], config=config_fail,
        )

    [created] = [i.fields.id for i in FilesWorkItemProvider(project).list_items() if i.fields.id != item.fields.id]
    assert created in str(excinfo.value)
    assert "--item" in str(excinfo.value)
    assert next(d for d in runs.load_run(project, state.run).decisions if d.id == decision.id).state == "open"


@pytest.mark.parametrize(
    "failure",
    [gitops.GitError("simulated git-hook rejection"), OSError("simulated full disk"), runs.RunFileError("simulated")],
    ids=["git-error", "os-error", "engine-error"],
)
def test_pass_with_conditions_at_dod_scope_names_the_created_items_when_the_close_itself_fails(
    project, ccpr_root, monkeypatch, failure
):
    """Regression (IC-17 fix pass #2, item 1): a DoD-scope pass-with-
    conditions commits its own "gate-decision" boundary (decision
    decided, deferred items recorded) *before* `_advance()` attempts to
    actually close the run. If that close then still fails for a
    reason the earlier provider preflight can't catch (a git-level
    failure deleting the run file: a hook rejection, a full disk),
    the run is left open with the decision already "decided" and
    `gate_attempts` never reset -- a bare follow-up `ccpr gate` call
    can immediately reopen a *new* decision (the DoD's real criteria
    are still genuinely failing, that's why this decision existed at
    all) whose `--defer` a human unaware of this could re-run for the
    same follow-up work, duplicating the item. The error raised here
    must name the item(s) already created and say not to do that.
    """
    build = _manifest("build")
    resolution = _resolution(
        "pb", ["build"], {"build": build}, work_item_mode="optional",
        dod=[CommandCriterion(type="command", run="checks")],
    )
    item = FilesWorkItemProvider(project).create_item(title="t", type="task", priority="medium")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=item.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )
    config_fail = _config(commands={"checks": "false"})
    record_verdict(resolution, project, state.run, config_fail, judgements={})
    decision = _fail_three_times(resolution, project, state.run, config_fail)

    real_commit_only = gitops.commit_only

    def _boom(repo_root, path, message):
        if " close" in message.splitlines()[0]:
            raise failure
        return real_commit_only(repo_root, path, message)

    monkeypatch.setattr(runs.gitops, "commit_only", _boom)

    with pytest.raises(gate.PassWithConditionsRunNotClosedError) as excinfo:
        gate.decide(
            resolution, project, state.run, decision.id, "pass-with-conditions",
            defer=["fix the check before shipping"], config=config_fail,
        )

    updated = runs.load_run(project, state.run)
    assert updated.status == "open"
    assert next(d for d in updated.decisions if d.id == decision.id).state == "decided"
    assert len(updated.deferred_items) == 1
    created_id = updated.deferred_items[0]
    assert created_id in str(excinfo.value)
    assert "--defer" in str(excinfo.value)

    # Recover without duplicating the item: fix the underlying problem
    # and the DoD criterion for real, then retry with an ordinary
    # ccpr gate -- never another pass-with-conditions for this decision.
    monkeypatch.undo()
    config_pass = _config(commands={"checks": "true"})
    report = record_verdict(resolution, project, state.run, config_pass, judgements={})

    assert report.closed is True
    assert runs.load_run(project, state.run).status == "closed"
    assert FilesWorkItemProvider(project).get_item(created_id).fields.state == "open"


def test_pass_with_conditions_rejects_a_milestone_given_without_any_defer(project, ccpr_root):
    """Regression (IC-17 fix pass, S3): `--milestone` only ever applies
    to `--defer`-created items (`_create_deferred_items()`'s own
    `milestone` param) -- given alongside only `--item` (an existing
    item to link, never modified), it was validated (the milestone must
    exist) and then silently discarded, doing nothing. Make it a usage
    error instead of a silent no-op.
    """
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("sprint-1")
    existing = provider.create_item(title="already tracked", type="bug", priority="high", state="open")

    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    with pytest.raises(gate.PassWithConditionsRequiresConditionsError):
        gate.decide(
            resolution, project, state.run, decision.id, "pass-with-conditions",
            items=[existing.fields.id], milestone="sprint-1", config=config,
        )

    updated = runs.load_run(project, state.run)
    assert next(d for d in updated.decisions if d.id == decision.id).state == "open"
    assert updated.deferred_items == []


def test_pass_with_conditions_rejects_an_unknown_milestone(project, ccpr_root):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    # gate.DeferMilestoneNotFoundError (IC-17 fix pass #2, item 5) --
    # renamed from gate.MilestoneNotFoundError to stop clashing by name
    # with the unrelated runs.MilestoneNotFoundError (runs.start()'s
    # own "--milestone doesn't exist" error).
    with pytest.raises(gate.DeferMilestoneNotFoundError):
        gate.decide(
            resolution, project, state.run, decision.id, "pass-with-conditions",
            defer=["follow-up work"], milestone="does-not-exist", config=config,
        )

    # Nothing was written, and no item was created either.
    updated = runs.load_run(project, state.run)
    assert next(d for d in updated.decisions if d.id == decision.id).state == "open"
    assert updated.deferred_items == []
    assert FilesWorkItemProvider(project).list_items() == []


def test_pass_with_conditions_rejects_a_linked_item_that_is_not_open(project, ccpr_root):
    provider = FilesWorkItemProvider(project)
    finished = provider.create_item(title="already finished", type="bug", priority="high", state="done")

    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    with pytest.raises(gate.LinkedWorkItemNotOpenError, match="open/ready/in-progress/resolved"):
        gate.decide(
            resolution, project, state.run, decision.id, "pass-with-conditions",
            items=[finished.fields.id], config=config,
        )

    updated = runs.load_run(project, state.run)
    assert next(d for d in updated.decisions if d.id == decision.id).state == "open"
    assert updated.deferred_items == []


def test_pass_with_conditions_rejects_an_unknown_linked_item(project, ccpr_root):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    with pytest.raises(workitems.WorkItemNotFoundError):
        gate.decide(
            resolution, project, state.run, decision.id, "pass-with-conditions",
            items=["wi-doesnotexist"], config=config,
        )

    updated = runs.load_run(project, state.run)
    assert next(d for d in updated.decisions if d.id == decision.id).state == "open"


def test_pass_with_conditions_without_a_work_items_config_leaves_the_decision_open(project, ccpr_root):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    with pytest.raises(gate.WorkItemsUnavailableError):
        gate.decide(
            resolution, project, state.run, decision.id, "pass-with-conditions",
            defer=["follow-up work"], config=None,
        )

    updated = runs.load_run(project, state.run)
    assert next(d for d in updated.decisions if d.id == decision.id).state == "open"
    assert updated.deferred_items == []


def test_pass_with_conditions_creation_failure_midway_names_the_ids_already_created(
    project, ccpr_root, monkeypatch
):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    real_create_item = FilesWorkItemProvider.create_item
    calls = []

    def _flaky_create_item(self, **kwargs):
        calls.append(kwargs["title"])
        if kwargs["title"] == "second item":
            raise workitems.WorkItemValidationError("simulated tracker failure")
        return real_create_item(self, **kwargs)

    monkeypatch.setattr(FilesWorkItemProvider, "create_item", _flaky_create_item)

    with pytest.raises(gate.DeferredItemCreationError) as exc_info:
        gate.decide(
            resolution, project, state.run, decision.id, "pass-with-conditions",
            defer=["first item", "second item", "third item"], config=config,
        )

    provider = FilesWorkItemProvider(project)
    created = provider.list_items()
    assert len(created) == 1  # "first item" landed, "second item" failed, "third item" was never attempted
    assert created[0].fields.id in str(exc_info.value)

    # Nothing about the run itself was written: the decision is still
    # open, and the item that did land is not recorded anywhere yet --
    # a fresh decide() call (e.g. --item <that id> --defer "third
    # item") is how a human recovers from here.
    updated = runs.load_run(project, state.run)
    assert next(d for d in updated.decisions if d.id == decision.id).state == "open"
    assert updated.deferred_items == []


def test_pass_with_conditions_surfaces_advances_warnings(project, ccpr_root, monkeypatch):
    """Regression: unlike `record_verdict()`'s ordinary-pass path (which
    threads `_advance()`'s `warnings` into its own `GateReport`),
    `decide()`'s pass-with-conditions path used to call
    `_advance()` only for its side effect and discard whatever it
    returned -- any non-fatal warning from closing/advancing the run
    (e.g. `runs.close()`'s own mirror-skip) never reached the caller.
    Force `_advance()` to report one and confirm it now surfaces on the
    returned `DecideOutcome` instead of being swallowed.
    """
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    real_advance = gate._advance

    def _advance_with_a_warning(*args, **kwargs):
        closed, result, handoff, warnings = real_advance(*args, **kwargs)
        return closed, result, handoff, [*warnings, "a non-fatal notice from closing the run"]

    monkeypatch.setattr(gate, "_advance", _advance_with_a_warning)

    outcome = gate.decide(
        resolution, project, state.run, decision.id, "pass-with-conditions",
        defer=["follow-up work"], config=config,
    )

    assert "a non-fatal notice from closing the run" in outcome.warnings


def test_pass_with_conditions_requires_at_least_a_defer_or_an_item(project, ccpr_root):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    with pytest.raises(gate.PassWithConditionsRequiresConditionsError):
        gate.decide(resolution, project, state.run, decision.id, "pass-with-conditions", config=config)

    updated = runs.load_run(project, state.run)
    assert next(d for d in updated.decisions if d.id == decision.id).state == "open"


def test_pass_with_conditions_on_a_phase_with_an_ending_outcome_is_rejected(project, ccpr_root):
    """`pass-with-conditions` creates/links work items and then proceeds
    exactly like an ordinary pass (see decide()'s docstring) -- but
    for a phase whose recorded outcome targets `end:.../handoff:...`,
    "proceeds like an ordinary pass" means `flow.gate_passed()` closes
    the run in the very same call (IC-47). Reject this combination up
    front, before anything is created or written.
    """
    triage = _manifest("triage", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution(
        "pb", ["triage"], {"triage": triage}, outcomes={"triage": {"reject": "end:rejected"}}
    )
    state = runs.start(resolution, "pb", project, ccpr_root)
    flow.record_outcome(resolution, project, state.run, "reject")
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)
    before = runs.load_run(project, state.run)

    with pytest.raises(gate.PassWithConditionsClosesTheRunError):
        gate.decide(
            resolution, project, state.run, decision.id, "pass-with-conditions",
            defer=["double check before shipping"], config=config,
        )

    # Nothing was written: the decision is still open, the run is still
    # open, and no work item was created.
    after = runs.load_run(project, state.run)
    assert after == before
    assert FilesWorkItemProvider(project).list_items() == []


def test_retry_resets_attempts_and_stays_in_the_phase(project, ccpr_root):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})

    for _ in (1, 2, 3):
        record_verdict(resolution, project, state.run, config, judgements={})

    updated = runs.load_run(project, state.run)
    decision = next(d for d in updated.decisions if d.state == "open")

    gate.decide(resolution, project, state.run, decision.id, "retry")

    updated = runs.load_run(project, state.run)
    assert updated.phase == "build"
    assert updated.gate_attempts == 0
    assert next(d for d in updated.decisions if d.id == decision.id).state == "decided"

    # the attempt counter starts over (the full second cycle is covered by
    # test_a_second_three_strikes_cycle_after_retry_opens_a_new_decidable_decision)
    report = record_verdict(resolution, project, state.run, config, judgements={})
    assert report.attempt == 1


def test_pass_with_conditions_rejects_a_blank_defer_text(project, ccpr_root):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})

    for _ in (1, 2, 3):
        record_verdict(resolution, project, state.run, config, judgements={})

    updated = runs.load_run(project, state.run)
    decision = next(d for d in updated.decisions if d.state == "open")

    with pytest.raises(gate.PassWithConditionsRequiresConditionsError):
        gate.decide(
            resolution, project, state.run, decision.id, "pass-with-conditions",
            defer=["   "], config=config,
        )

    # nothing was written -- the decision is still open
    updated = runs.load_run(project, state.run)
    assert next(d for d in updated.decisions if d.id == decision.id).state == "open"


def test_abort_closes_the_run(project, ccpr_root):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})

    for _ in (1, 2, 3):
        record_verdict(resolution, project, state.run, config, judgements={})

    updated = runs.load_run(project, state.run)
    decision = next(d for d in updated.decisions if d.state == "open")

    gate.decide(resolution, project, state.run, decision.id, "abort")

    assert runs.load_run(project, state.run).status == "closed"


def test_abort_mirrors_the_work_item_back_to_open(project, ccpr_root):
    """`decide()`'s `config` threading (IC-17) reaches
    `runs.close()`'s `work_items_config` for the `abort` branch too.
    """
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build}, work_item_mode="optional")
    config = _config(commands={"checks": "false"})
    item = FilesWorkItemProvider(project).create_item(title="in flight", type="task", priority="medium")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=item.fields.id, work_items_config=config.work_items
    )

    for _ in (1, 2, 3):
        record_verdict(resolution, project, state.run, config, judgements={})

    updated = runs.load_run(project, state.run)
    decision = next(d for d in updated.decisions if d.state == "open")

    gate.decide(resolution, project, state.run, decision.id, "abort", config=config)

    assert FilesWorkItemProvider(project).get_item(item.fields.id).fields.state == "open"


def test_decide_gate_returns_a_decide_outcome_carrying_close_warnings(project, ccpr_root):
    """Regression (IC-17 fix pass #2, item 3): `decide()`'s `abort`
    branch can trigger the same conservative open-mirror skip as an
    ordinary `runs.close()` -- surface it via the returned
    `DecideOutcome.warnings` (`decide_cmd.py` prints these), the same
    "return the problem, don't fail" shape `RunQueryResult.issues`
    already uses.
    """
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build}, work_item_mode="optional")
    config = _config(commands={"checks": "false"})
    item_id = FilesWorkItemProvider(project).create_item(title="in flight", type="task", priority="medium").fields.id
    first = runs.start(
        resolution, "pb", project, ccpr_root, work_item=item_id, work_items_config=config.work_items
    )
    runs.start(resolution, "pb", project, ccpr_root, work_item=item_id, work_items_config=config.work_items)
    other_run_path = next(
        p for p in (project / ".ccpr-state" / "runs").glob("*.md") if p.name != f"{first.run}.md"
    )
    other_run_path.write_text("not a valid run file at all", encoding="utf-8")

    for _ in (1, 2, 3):
        record_verdict(resolution, project, first.run, config, judgements={})
    updated = runs.load_run(project, first.run)
    decision = next(d for d in updated.decisions if d.state == "open")

    outcome = gate.decide(resolution, project, first.run, decision.id, "abort", config=config)

    [warning] = outcome.warnings
    assert item_id in warning
    assert FilesWorkItemProvider(project).get_item(item_id).fields.state == "in-progress"


def test_decide_gate_retry_returns_a_decide_outcome_wrapping_the_updated_run_state(project, ccpr_root):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    config = _config(commands={"checks": "false"})
    state = runs.start(resolution, "pb", project, ccpr_root)
    decision = _fail_three_times(resolution, project, state.run, config)

    outcome = gate.decide(resolution, project, state.run, decision.id, "retry")

    assert outcome.warnings == []
    assert outcome.run_state.gate_attempts == 0


def test_abort_leaves_the_decision_open_and_the_run_untouched_when_the_mirror_preflight_fails(project, ccpr_root):
    """`abort` writes nothing before `runs.close()`, which resolves and
    health-checks the mirror provider first. A provider failure therefore
    leaves the decision `open`, ready for the same `abort` call to be
    retried once the tracker is fixed.
    """
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build}, work_item_mode="optional")
    config = _config(commands={"checks": "false"})
    item = FilesWorkItemProvider(project).create_item(title="in flight", type="task", priority="medium")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=item.fields.id, work_items_config=config.work_items
    )

    for _ in (1, 2, 3):
        record_verdict(resolution, project, state.run, config, judgements={})

    updated = runs.load_run(project, state.run)
    decision = next(d for d in updated.decisions if d.state == "open")

    (project / ".ccpr-state" / "workitems" / "wi-badbad.md").write_text(
        "---\nid: wi-badbad\ntitle: broken\n---\n", encoding="utf-8"
    )
    with pytest.raises(runs.WorkItemUnavailableError):
        gate.decide(resolution, project, state.run, decision.id, "abort", config=config)

    reloaded = runs.load_run(project, state.run)
    assert next(d for d in reloaded.decisions if d.id == decision.id).state == "open"
    assert reloaded.status == "open"

    (project / ".ccpr-state" / "workitems" / "wi-badbad.md").unlink()
    gate.decide(resolution, project, state.run, decision.id, "abort", config=config)

    assert runs.load_run(project, state.run).status == "closed"
    assert FilesWorkItemProvider(project).get_item(item.fields.id).fields.state == "open"


# ---------------------------------------------------------------------------
# regulatory packs
# ---------------------------------------------------------------------------


def test_regulatory_pack_criterion_applies_only_to_matching_tags(project, ccpr_root):
    (ccpr_root / "regulatory").mkdir()
    (ccpr_root / "regulatory" / "gdpr.md").write_text(
        "---\n"
        "id: gdpr\n"
        "title: GDPR\n"
        "criteria:\n"
        "  - tags: [data-handling]\n"
        "    criterion:\n"
        "      type: manual\n"
        "      check: personal data processing is documented\n"
        "---\n"
        "# GDPR\n"
    )
    source = Source("ccpr", "ccpr", ccpr_root)
    tagged = _manifest("tagged", tags=["data-handling"])
    untagged = _manifest("untagged", tags=["other"])
    resolution_tagged = _resolution("pb", ["tagged"], {"tagged": tagged}, source=source)
    resolution_untagged = _resolution("pb2", ["untagged"], {"untagged": untagged}, source=source)
    config = _config(regulatory=["gdpr"])

    state_tagged = runs.start(resolution_tagged, "pb", project, ccpr_root)
    report_tagged = evaluate_report(resolution_tagged, project, state_tagged.run, config)
    assert any(c.id.startswith("regulatory:gdpr[") for c in report_tagged.criteria)

    state_untagged = runs.start(resolution_untagged, "pb2", project, ccpr_root)
    report_untagged = evaluate_report(resolution_untagged, project, state_untagged.run, config)
    assert not any(c.id.startswith("regulatory:gdpr[") for c in report_untagged.criteria)


def test_regulatory_pack_name_rejects_a_traversal_reaching_a_sibling_file(project, ccpr_root):
    # A pack name is a config-supplied identifier, never a path --
    # "regulatory/../outside-secret" would otherwise resolve to a
    # sibling of regulatory/, escaping it by one level.
    (ccpr_root / "regulatory").mkdir()
    outside = ccpr_root / "outside-secret.md"
    outside.write_text("---\nid: secret\ntitle: Secret\ncriteria: []\n---\n# Secret\n")

    source = Source("ccpr", "ccpr", ccpr_root)
    manifest = _manifest("build", tags=["data-handling"])
    resolution = _resolution("pb", ["build"], {"build": manifest}, source=source)
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(regulatory=["../outside-secret"])

    with pytest.raises(gate.UnknownRegulatoryPackError):
        evaluate_report(resolution, project, state.run, config)


def test_regulatory_pack_name_rejects_an_absolute_looking_name(project, ccpr_root, tmp_path):
    # An absolute-looking pack name must not be able to discard
    # ccpr_root entirely and name an arbitrary file on disk.
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    absolute_target = elsewhere / "abs-secret.md"
    absolute_target.write_text("---\nid: secret\ntitle: Secret\ncriteria: []\n---\n# Secret\n")

    source = Source("ccpr", "ccpr", ccpr_root)
    manifest = _manifest("build", tags=["data-handling"])
    resolution = _resolution("pb", ["build"], {"build": manifest}, source=source)
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(regulatory=[str(elsewhere / "abs-secret")])

    with pytest.raises(gate.UnknownRegulatoryPackError):
        evaluate_report(resolution, project, state.run, config)


def test_regulatory_pack_review_criterion_judge_in_team_is_an_error(project, ccpr_root):
    # The static resolver check (see test_resolver.py) can't see a
    # regulatory pack's criteria, since they're only loaded at gate
    # time -- the gate itself must enforce the same "judge not on the
    # team it grades" rule here.
    (ccpr_root / "regulatory").mkdir()
    (ccpr_root / "regulatory" / "gdpr.md").write_text(
        "---\n"
        "id: gdpr\n"
        "title: GDPR\n"
        "criteria:\n"
        "  - tags: [data-handling]\n"
        "    criterion:\n"
        "      type: review\n"
        "      by: qa\n"
        "      check: personal data processing is documented\n"
        "---\n"
        "# GDPR\n"
    )
    source = Source("ccpr", "ccpr", ccpr_root)
    manifest = _manifest("build", tags=["data-handling"], team=["qa", "dev"])
    resolution = _resolution("pb", ["build"], {"build": manifest}, source=source)
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(regulatory=["gdpr"])

    report = evaluate_report(resolution, project, state.run, config)

    result = next(c for c in report.criteria if c.id.startswith("regulatory:gdpr["))
    assert result.status == "error"


def test_unknown_regulatory_pack_name_is_an_error(project, ccpr_root):
    source = Source("ccpr", "ccpr", ccpr_root)
    manifest = _manifest("build", tags=["data-handling"])
    resolution = _resolution("pb", ["build"], {"build": manifest}, source=source)
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(regulatory=["does-not-exist"])

    with pytest.raises(gate.UnknownRegulatoryPackError):
        evaluate_report(resolution, project, state.run, config)


# ---------------------------------------------------------------------------
# read-only phases
# ---------------------------------------------------------------------------


def test_read_only_phase_gate_fails_on_a_change_outside_ccpr_state(project, ccpr_root):
    ro = _manifest("review", read_only=True)
    resolution = _resolution("pb", ["review"], {"review": ro})
    state = runs.start(resolution, "pb", project, ccpr_root)

    (project / "orchestrator-edit.md").write_text("oops\n")

    report = evaluate_report(resolution, project, state.run, None)
    result = next(c for c in report.criteria if c.id == "read-only")
    assert result.status == "fail"


def test_read_only_phase_gate_failure_names_the_changed_file(project, ccpr_root):
    ro = _manifest("review", read_only=True)
    resolution = _resolution("pb", ["review"], {"review": ro})
    state = runs.start(resolution, "pb", project, ccpr_root)

    (project / "orchestrator-edit.md").write_text("oops\n")

    report = evaluate_report(resolution, project, state.run, None)
    result = next(c for c in report.criteria if c.id == "read-only")
    assert "orchestrator-edit.md" in result.detail


def test_read_only_phase_gate_passes_on_a_change_inside_ccpr_state(project, ccpr_root):
    ro = _manifest("review", read_only=True)
    resolution = _resolution("pb", ["review"], {"review": ro})
    state = runs.start(resolution, "pb", project, ccpr_root)

    incoming = project / ".ccpr-state" / "inbox" / "incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    (incoming / "finding.md").write_text("---\nkind: bug\n---\n")

    report = evaluate_report(resolution, project, state.run, None)
    result = next(c for c in report.criteria if c.id == "read-only")
    assert result.status == "pass"


def test_non_read_only_phase_has_no_read_only_criterion(project, ccpr_root):
    manifest = _manifest("review", read_only=False)
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, None)

    assert not any(c.id == "read-only" for c in report.criteria)


def test_read_only_phase_gate_errors_when_no_baseline_is_recorded(project, ccpr_root):
    """`_evaluate_read_only()`'s guard (`baseline is None or baseline.phase
    != run_state.phase`) has never been exercised: every existing
    read-only test relies on `start()`'s own baseline computation, which
    always leaves a baseline for the current phase. Force the "no
    baseline recorded" branch directly.
    """
    ro = _manifest("review", read_only=True)
    resolution = _resolution("pb", ["review"], {"review": ro})
    state = runs.start(resolution, "pb", project, ccpr_root)
    runs.update(project, state.run, "test", read_only_baseline=None)

    report = evaluate_report(resolution, project, state.run, None)

    result = next(c for c in report.criteria if c.id == "read-only")
    assert result.status == "error"
    assert "no read-only baseline" in result.detail


def test_read_only_phase_gate_errors_when_the_baseline_is_for_a_different_phase(project, ccpr_root):
    ro = _manifest("review", read_only=True)
    resolution = _resolution("pb", ["review"], {"review": ro})
    state = runs.start(resolution, "pb", project, ccpr_root)
    stale = dataclasses.replace(state.read_only_baseline, phase="some-other-phase")
    runs.update(project, state.run, "test", read_only_baseline=stale)

    report = evaluate_report(resolution, project, state.run, None)

    result = next(c for c in report.criteria if c.id == "read-only")
    assert result.status == "error"
    assert "no read-only baseline" in result.detail


def test_gate_evaluate_rejects_a_run_file_with_a_pre_ic_75_read_only_baseline_shape(project, ccpr_root):
    """A run file predating IC-75 can still carry the old `head`/
    `status_hash` baseline shape on disk (no migration shim, pre-1.0).
    `gate.evaluate()` must never report the read-only criterion as
    `pass` (or even reach a criterion result at all) for it -- it
    fails to even load the run, the same clean `RunFileError` every
    other schema-invalid run file produces.
    """
    ro = _manifest("review", read_only=True)
    resolution = _resolution("pb", ["review"], {"review": ro})
    state = runs.start(resolution, "pb", project, ccpr_root)
    run_file = project / ".ccpr-state" / "runs" / f"{state.run}.md"

    raw = run_file.read_text(encoding="utf-8")
    frontmatter = yaml.safe_load(extract_frontmatter(raw).text)
    frontmatter["read_only_baseline"] = {"phase": state.phase, "head": "deadbeef", "status_hash": "abc123"}
    frontmatter_text = yaml.safe_dump(frontmatter, sort_keys=False, default_flow_style=False)
    run_file.write_text(f"---\n{frontmatter_text}---\n", encoding="utf-8")
    commit_run_file_as_engine(project, state.run)

    with pytest.raises(runs.RunFileError, match="read_only_baseline"):
        evaluate_report(resolution, project, state.run, None)


# ---------------------------------------------------------------------------
# decide(): unknown/stale decision ids, and only the targeted
# decision changes
# ---------------------------------------------------------------------------


def test_decide_gate_with_no_decisions_at_all_raises_gate_error_not_stopiteration(project, ccpr_root):
    """`decide()` looks up the decision via `next((...), None)` and
    raises `GateError` when it's `None` -- without the `None` default,
    an empty/non-matching decisions list would instead let a bare
    `StopIteration` escape.
    """
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)

    with pytest.raises(gate.GateError):
        gate.decide(resolution, project, state.run, "no-such-decision", "retry")


def test_decide_gate_with_a_different_open_decision_raises_gate_error(project, ccpr_root):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})
    for _ in (1, 2, 3):
        record_verdict(resolution, project, state.run, config, judgements={})
    updated = runs.load_run(project, state.run)
    open_decision = next(d for d in updated.decisions if d.state == "open")

    with pytest.raises(gate.GateError):
        gate.decide(resolution, project, state.run, "not-" + open_decision.id, "retry")


def test_decide_gate_only_updates_the_targeted_decision_leaves_other_decisions_untouched(project, ccpr_root):
    """`new_decisions = [decided if d.id == decision_id else d for d in
    run_state.decisions]` must only replace the one decision matching
    `decision_id` -- every existing test only ever has a single decision
    on a run, so a `replace-predicate always true` mutant would go
    unnoticed.
    """
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})
    for _ in (1, 2, 3):
        record_verdict(resolution, project, state.run, config, judgements={})
    updated = runs.load_run(project, state.run)
    open_decision = next(d for d in updated.decisions if d.state == "open")
    other_decision = Decision(
        id="unrelated-decision", question="something else?", options=["a", "b"], state="open", kind="repeat"
    )
    runs.update(project, state.run, "test", decisions=[*updated.decisions, other_decision])

    gate.decide(resolution, project, state.run, open_decision.id, "retry")

    final = runs.load_run(project, state.run)
    untouched = next(d for d in final.decisions if d.id == "unrelated-decision")
    assert untouched.state == "open"
    assert untouched.choice is None


def test_pass_with_conditions_tolerates_a_recorded_outcome_when_the_phase_has_no_outcomes_map(project, ccpr_root):
    """`decide()`'s `entry is not None and entry.outcomes and
    run_state.outcome is not None` guard must short-circuit on
    `entry.outcomes` before ever indexing `entry.outcomes[run_state.outcome]`.
    A phase can have a `run_state.outcome` set from before the recipe
    was revised to drop its `outcomes:` map entirely -- this must still
    proceed like an ordinary pass, not crash.
    """
    triage = _manifest("triage", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["triage"], {"triage": triage})  # no outcomes declared
    state = runs.start(resolution, "pb", project, ccpr_root)
    runs.update(project, state.run, "test", outcome="bug")
    config = _config(commands={"checks": "false"})

    for _ in (1, 2, 3):
        record_verdict(resolution, project, state.run, config, judgements={})

    updated = runs.load_run(project, state.run)
    decision = next(d for d in updated.decisions if d.state == "open")

    gate.decide(
        resolution,
        project,
        state.run,
        decision.id,
        "pass-with-conditions",
        defer=["double check before shipping"],
        config=config,
    )

    final = runs.load_run(project, state.run)
    assert final.last_gate.verdict == "passed_with_conditions"


def test_regulatory_criteria_with_no_ccpr_source_is_a_clean_engine_error(project, ccpr_root):
    """`_ccpr_root()` returns `None` when `resolution.sources` has no
    `"ccpr"`-kind entry -- must not crash trying to read `.root` off a
    source `next()` never found.
    """
    source = Source("shared", "shared", ccpr_root)
    manifest = _manifest("build", tags=["data-handling"])
    resolution = _resolution("pb", ["build"], {"build": manifest}, source=source)
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(regulatory=["gdpr"])

    with pytest.raises(gate.UnknownRegulatoryPackError):
        evaluate_report(resolution, project, state.run, config)


# ---------------------------------------------------------------------------
# artifact criterion: fresh_head edge cases (non-mapping frontmatter,
# blank reviewed_head), and the exact-size-cap boundary
# ---------------------------------------------------------------------------


def test_evaluate_artifact_criterion_fresh_head_fails_cleanly_when_frontmatter_is_not_a_mapping(project, ccpr_root):
    """`reviewed_head = data.get("reviewed_head") if isinstance(data, dict)
    else None` must not call `.get()` on frontmatter that parsed to a
    non-mapping YAML value (e.g. a bare list) -- must degrade to the
    "missing reviewed_head" message, not crash with AttributeError.
    """
    manifest = _manifest(
        "review", exit=[ArtifactCriterion(type="artifact", path="docs/REVIEW.md", fresh_head=True)]
    )
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)
    (project / "docs").mkdir()
    (project / "docs" / "REVIEW.md").write_text("---\n- a\n- b\n---\nNo mapping here.\n")

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "fail"
    assert "requires a 'reviewed_head' field" in report.criteria[0].detail


def test_evaluate_artifact_criterion_fresh_head_fails_on_an_empty_reviewed_head_value(project, ccpr_root):
    """`not isinstance(reviewed_head, str) or not reviewed_head` must
    still catch a `reviewed_head: ""` value (a `str`, but blank) -- an
    AND swap here would fall through to the SHA-format check instead
    and report a different, less accurate message.
    """
    manifest = _manifest(
        "review", exit=[ArtifactCriterion(type="artifact", path="docs/REVIEW.md", fresh_head=True)]
    )
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)
    _write_report(project, "docs/REVIEW.md", reviewed_head='""')

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "fail"
    assert "requires a 'reviewed_head' field" in report.criteria[0].detail


def test_evaluate_artifact_criterion_accepts_a_file_at_exactly_the_size_cap(project, ccpr_root):
    """`if st.st_size > max_size` must reject only files *larger* than
    the cap -- a file at exactly `_MAX_ARTIFACT_READ_SIZE` bytes is
    still legal.
    """
    (project / "docs").mkdir()
    heading = "# Body\n"
    padding = "x" * (gate._MAX_ARTIFACT_READ_SIZE - len(heading))
    content = heading + padding
    assert len(content.encode("utf-8")) == gate._MAX_ARTIFACT_READ_SIZE
    (project / "docs" / "EXACT.md").write_text(content)
    manifest = _manifest(
        "review", exit=[ArtifactCriterion(type="artifact", path="docs/EXACT.md", sections=["Body"])]
    )
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "pass"


def test_record_verdict_fails_when_a_criterion_errors_not_just_when_it_fails(project, ccpr_root):
    """`_compute_verdict()`'s `any(c.status in ("fail", "error") ...)`
    must treat an `"error"`-status criterion as a failed verdict too --
    every existing verdict test only ever drives `"failed"` via a
    `"fail"`-status criterion (a failing command), never via `"error"`
    (an unresolvable command name).
    """
    build = _manifest("build", exit=[CommandCriterion(type="command", run="unregistered")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = record_verdict(
        resolution, project, state.run, _config(commands={"other": "true"}), judgements={}
    )

    assert report.criteria[0].status == "error"
    assert report.verdict == "failed"


# ---------------------------------------------------------------------------
# systemic pattern: one full-CriterionResult test per criterion kind
#
# The mutation report's dominant survivor pattern is CriterionResult's
# non-`.status` fields (`.type`, `.detail`) going unasserted at most
# construction sites -- rather than upgrading every existing test, one
# test per criterion *kind* below compares the complete result.
# ---------------------------------------------------------------------------


def test_evaluate_artifact_criterion_reports_the_full_criterion_result(project, ccpr_root):
    (project / "docs").mkdir()
    (project / "docs" / "SECURITY.md").write_text("# Auth\n\nDetails.\n")
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="docs/SECURITY.md", sections=["Auth"])])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0] == gate.CriterionResult(
        "exit[0]", "artifact", "pass", detail="docs/SECURITY.md: all sections present"
    )


def test_evaluate_command_criterion_reports_the_full_criterion_result(project, ccpr_root):
    manifest = _manifest("build", exit=[CommandCriterion(type="command", run="ok")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, _config(commands={"ok": "true"}))

    assert report.criteria[0] == gate.CriterionResult("exit[0]", "command", "pass", detail="exit 0")


def test_evaluate_review_criterion_reports_the_full_criterion_result(project, ccpr_root):
    manifest = _manifest("build", exit=[ReviewCriterion(type="review", by="reviewer", check="looks good")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0] == gate.CriterionResult(
        "exit[0]", "review", "pending", detail="looks good", judge="reviewer"
    )


def test_evaluate_manual_criterion_reports_the_full_criterion_result(project, ccpr_root):
    manifest = _manifest("build", gate_by="qa", exit=[ManualCriterion(type="manual", check="human ok")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0] == gate.CriterionResult(
        "exit[0]", "manual", "pending", detail="human ok", judge="qa"
    )


def test_evaluate_read_only_criterion_reports_the_full_criterion_result(project, ccpr_root):
    ro = _manifest("review", read_only=True)
    resolution = _resolution("pb", ["review"], {"review": ro})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, None)

    result = next(c for c in report.criteria if c.id == "read-only")
    assert result == gate.CriterionResult(
        "read-only", "read-only", "pass", detail="unchanged since the phase began"
    )


# ---------------------------------------------------------------------------
# workitems criterion
# ---------------------------------------------------------------------------


def test_evaluate_workitems_milestone_exists_passes_when_a_milestone_exists(project, ccpr_root):
    FilesWorkItemProvider(project).create_milestone("release-1")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-exists")])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "pass"
    assert report.criteria[0].type == "workitems"


def test_evaluate_workitems_epic_done_passes_when_the_epic_has_no_open_items(project, ccpr_root):
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    provider.create_item(title="Done story", type="story", priority="medium", parent=epic.fields.id, state="done")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "pass"


def test_evaluate_workitems_epic_done_fails_while_an_item_is_resolved_but_not_accepted(project, ccpr_root):
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    provider.create_item(title="Built story", type="story", priority="medium", parent=epic.fields.id, state="resolved")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"


def test_evaluate_workitems_epic_done_passes_when_the_epic_has_no_items(project, ccpr_root):
    # Unlike epic-planned (PO decision: an epic with nothing in it has
    # nothing "planned" yet, so that check fails), epic-done's question
    # -- "is anything still open?" -- is vacuously true of an empty
    # epic, so it keeps passing.
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "pass"


def test_evaluate_workitems_epic_done_fails_and_names_the_open_items(project, ccpr_root):
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    story = provider.create_item(title="Fix bug", type="story", priority="medium", parent=epic.fields.id)
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert story.fields.id in report.criteria[0].detail
    assert "Fix bug" in report.criteria[0].detail


def test_evaluate_workitems_epic_done_fails_when_the_run_has_no_work_item(project, ccpr_root):
    # runs.start() itself now refuses a run with no work item when its
    # own resolution already declares an epic-done criterion (IC-17
    # fix pass, M4) -- start under an *older* resolution that doesn't
    # have the criterion yet, exercising the scenario the fallback
    # below still guards: a recipe revised after the run started to
    # add the criterion, on a run that predates it.
    resolution_before = _resolution("pb", ["review"], {"review": _manifest("review")}, work_item_mode="optional")
    state = runs.start(resolution_before, "pb", project, ccpr_root)

    manifest_after = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution_after = _resolution("pb", ["review"], {"review": manifest_after}, work_item_mode="optional")

    report = evaluate_report(resolution_after, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert "no work item" in report.criteria[0].detail


def test_evaluate_workitems_epic_done_fails_when_the_work_item_is_not_an_epic(project, ccpr_root):
    # runs.start() itself now refuses a non-epic work item when its own
    # resolution already declares an epic-done criterion (IC-17 fix
    # pass #2, item 4) -- start under an *older* resolution that
    # doesn't have the criterion yet, exercising the scenario the
    # fallback below still guards: a recipe revised after the run
    # started to add the criterion, on a run that predates it.
    provider = FilesWorkItemProvider(project)
    story = provider.create_item(title="Not an epic", type="story", priority="medium")
    resolution_before = _resolution(
        "pb", ["review"], {"review": _manifest("review")}, work_item_mode="optional"
    )
    state = runs.start(
        resolution_before, "pb", project, ccpr_root, work_item=story.fields.id,
        work_items_config=FILES_WORK_ITEMS_CONFIG,
    )

    manifest_after = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution_after = _resolution("pb", ["review"], {"review": manifest_after}, work_item_mode="optional")

    report = evaluate_report(resolution_after, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert "not an epic" in report.criteria[0].detail


def test_evaluate_workitems_epic_done_fails_when_the_work_item_no_longer_exists(project, ccpr_root):
    # runs.start() itself now validates the work item exists (S1), so a
    # run can no longer be *started* against an unknown id -- this
    # simulates the item disappearing from the tracker after the run
    # already started (a hand-edit/deletion), which is the only way
    # _resolve_epic()'s own "not found" fail path is still reachable.
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )
    (project / ".ccpr-state" / "workitems" / f"{epic.fields.id}.md").unlink()

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert epic.fields.id in report.criteria[0].detail


def test_evaluate_workitems_epic_done_ignores_items_moved_to_another_epic(project, ccpr_root):
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    other_epic = provider.create_item(title="Other epic", type="epic", priority="high")
    provider.create_item(title="Moved away", type="story", priority="medium", parent=other_epic.fields.id)
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "pass"


def test_evaluate_workitems_epic_done_ignores_an_item_whose_parent_was_cleared(project, ccpr_root):
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    child = provider.create_item(title="Detached later", type="story", priority="medium", parent=epic.fields.id)
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )
    assert evaluate_report(resolution, project, state.run, _config()).criteria[0].status == "fail"

    provider.update_item(child.fields.id, parent=None)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "pass"


def test_evaluate_workitems_epic_planned_passes_when_every_item_has_a_milestone(project, ccpr_root):
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    provider.create_item(
        title="Story", type="story", priority="medium", parent=epic.fields.id, milestone="release-1"
    )
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-planned")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "pass"


def test_evaluate_workitems_epic_planned_fails_when_the_epic_has_no_items(project, ccpr_root):
    # PO decision: an epic with zero children hasn't had any planning
    # done on it at all -- that's a distinct, more suspicious situation
    # than "every child already has a milestone", so it fails instead
    # of vacuously passing (unlike epic-done, see the mirror test above).
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-planned")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert "nothing planned" in report.criteria[0].detail


def test_evaluate_workitems_epic_planned_ignores_wont_do_children(project, ccpr_root):
    # PO decision: a `wont-do` child needs no milestone (there is
    # nothing left to plan for it) -- but a `done` child still does,
    # since it *was* planned and executed, just already finished.
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    provider.create_item(
        title="Cancelled", type="story", priority="medium", parent=epic.fields.id, state="wont-do"
    )
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-planned")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "pass"


def test_evaluate_workitems_epic_planned_still_requires_a_milestone_on_a_done_child(project, ccpr_root):
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    done = provider.create_item(
        title="Finished, unplanned", type="story", priority="medium", parent=epic.fields.id, state="done"
    )
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-planned")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert done.fields.id in report.criteria[0].detail


def test_evaluate_workitems_epic_planned_fails_and_names_the_unplanned_items(project, ccpr_root):
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    story = provider.create_item(title="No milestone yet", type="story", priority="medium", parent=epic.fields.id)
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-planned")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert story.fields.id in report.criteria[0].detail
    assert "No milestone yet" in report.criteria[0].detail


def test_evaluate_workitems_milestone_done_fails_when_the_run_has_no_milestone(project, ccpr_root):
    # Same rationale as the epic-done test above (IC-17 fix pass, M4):
    # start under a resolution without the criterion yet, then evaluate
    # under one that has since added it.
    resolution_before = _resolution("pb", ["review"], {"review": _manifest("review")})
    state = runs.start(resolution_before, "pb", project, ccpr_root)

    manifest_after = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-done")])
    resolution_after = _resolution("pb", ["review"], {"review": manifest_after})

    report = evaluate_report(resolution_after, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert "no milestone" in report.criteria[0].detail


def test_evaluate_workitems_milestone_done_fails_when_the_milestone_no_longer_exists(project, ccpr_root):
    # runs.start() itself now validates the milestone exists (S1), so a
    # run can no longer be *started* against an unknown one -- mirrors
    # the epic-done "no longer exists" test above by having it
    # disappear from the tracker after the run already started.
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, milestone_mode="optional")
    state = runs.start(
        resolution, "pb", project, ccpr_root, milestone="release-1", work_items_config=FILES_WORK_ITEMS_CONFIG
    )
    (project / ".ccpr-state" / "milestones.yml").write_text("milestones: []\n", encoding="utf-8")

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert "release-1" in report.criteria[0].detail


def test_evaluate_workitems_milestone_done_passes_when_no_open_item_has_the_milestone(project, ccpr_root):
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    provider.create_item(title="Done story", type="story", priority="medium", milestone="release-1", state="done")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, milestone_mode="optional")
    state = runs.start(
        resolution, "pb", project, ccpr_root, milestone="release-1", work_items_config=FILES_WORK_ITEMS_CONFIG
    )

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "pass"


def test_evaluate_workitems_milestone_done_fails_while_an_item_is_resolved_but_not_accepted(project, ccpr_root):
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    provider.create_item(
        title="Built story", type="story", priority="medium", milestone="release-1", state="resolved"
    )
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, milestone_mode="optional")
    state = runs.start(
        resolution, "pb", project, ccpr_root, milestone="release-1", work_items_config=FILES_WORK_ITEMS_CONFIG
    )

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"


def test_evaluate_workitems_milestone_done_fails_and_names_the_open_items(project, ccpr_root):
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    story = provider.create_item(title="Still open", type="story", priority="medium", milestone="release-1")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, milestone_mode="optional")
    state = runs.start(
        resolution, "pb", project, ccpr_root, milestone="release-1", work_items_config=FILES_WORK_ITEMS_CONFIG
    )

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert story.fields.id in report.criteria[0].detail
    assert "Still open" in report.criteria[0].detail


def test_evaluate_workitems_milestone_done_excludes_the_runs_own_work_item_at_dod_scope(project, ccpr_root):
    """Regression (IC-17 fix pass, M3; scope-narrowed in fix pass #2,
    item 6): a run's own `work_item` is mirrored to `in-progress` the
    moment it `start()`s -- if that item also carries the run's
    `milestone`, a *DoD-scope* `milestone-done` must not count it among
    the "still open" items, or the DoD it's meant to gate could never
    pass at all: the item that finally closes it is closed by *this
    same DoD's own mirror*, which only happens after the criterion
    itself already passed. This exclusion is DoD-scope only -- see
    `test_evaluate_workitems_milestone_done_at_phase_scope_counts_the_runs_own_work_item`
    below for why a phase's own `exit` criterion gets no such pass.
    """
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    build = _manifest("build")
    resolution = _resolution(
        "pb", ["build"], {"build": build}, work_item_mode="optional", milestone_mode="optional",
        dod=[WorkItemsCriterion(type="workitems", check="milestone-done")],
    )
    item = provider.create_item(
        title="This run's own item", type="task", priority="medium", milestone="release-1"
    )
    state = runs.start(
        resolution,
        "pb",
        project,
        ccpr_root,
        work_item=item.fields.id,
        milestone="release-1",
        work_items_config=FILES_WORK_ITEMS_CONFIG,
    )
    assert provider.get_item(item.fields.id).fields.state == "in-progress"
    record_verdict(resolution, project, state.run, _config(), judgements={})  # trivially passes "build"

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.scope == "dod"
    assert report.criteria[0].status == "pass"


def test_evaluate_workitems_milestone_done_at_dod_scope_still_fails_for_a_different_open_item(
    project, ccpr_root
):
    """The exclusion is scoped to the run's *own* work item only -- a
    different item still open under the same milestone must still fail
    the criterion.
    """
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    build = _manifest("build")
    resolution = _resolution(
        "pb", ["build"], {"build": build}, work_item_mode="optional", milestone_mode="optional",
        dod=[WorkItemsCriterion(type="workitems", check="milestone-done")],
    )
    item = provider.create_item(
        title="This run's own item", type="task", priority="medium", milestone="release-1"
    )
    other = provider.create_item(title="Someone else's item", type="task", priority="medium", milestone="release-1")
    state = runs.start(
        resolution,
        "pb",
        project,
        ccpr_root,
        work_item=item.fields.id,
        milestone="release-1",
        work_items_config=FILES_WORK_ITEMS_CONFIG,
    )
    record_verdict(resolution, project, state.run, _config(), judgements={})

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.scope == "dod"
    assert report.criteria[0].status == "fail"
    assert other.fields.id in report.criteria[0].detail


def test_evaluate_workitems_milestone_done_at_phase_scope_counts_the_runs_own_work_item(project, ccpr_root):
    """Regression (IC-17 fix pass #2, item 6): the DoD-scope exclusion
    above is justified because *that* DoD's own passed-verdict mirror
    is what closes the run's own item -- a phase's `exit` criterion has
    no such relationship to the run's own item (the item stays
    `in-progress` regardless of whether this phase's gate passes), so
    a phase-scope `milestone-done` must count the run's own item
    normally, exactly like any other item under the milestone.
    """
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-done")])
    resolution = _resolution(
        "pb", ["review"], {"review": manifest}, work_item_mode="optional", milestone_mode="optional"
    )
    item = provider.create_item(
        title="This run's own item", type="task", priority="medium", milestone="release-1"
    )
    state = runs.start(
        resolution,
        "pb",
        project,
        ccpr_root,
        work_item=item.fields.id,
        milestone="release-1",
        work_items_config=FILES_WORK_ITEMS_CONFIG,
    )

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.scope == "phase"
    assert report.criteria[0].status == "fail"
    assert item.fields.id in report.criteria[0].detail


def test_evaluate_workitems_milestone_exists_fails_when_none_exist(project, ccpr_root):
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-exists")])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert "no milestones" in report.criteria[0].detail


def test_evaluate_workitems_criterion_without_config_raises_loudly(project, ccpr_root):
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-exists")])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    with pytest.raises(gate.WorkItemsUnavailableError):
        evaluate_report(resolution, project, state.run, None)


def test_evaluate_workitems_criterion_with_a_broken_store_raises_loudly(project, ccpr_root):
    directory = project / ".ccpr-state" / "workitems"
    directory.mkdir(parents=True)
    (directory / "wi-a1b2c3.md").write_text("not even frontmatter\n", encoding="utf-8")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-exists")])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    with pytest.raises(gate.WorkItemsUnavailableError):
        evaluate_report(resolution, project, state.run, _config())


def test_evaluate_workitems_criterion_with_a_provider_error_mid_evaluation_raises_loudly(
    project, ccpr_root, monkeypatch
):
    # The store is empty (so health_check() itself passes) -- the
    # failure only surfaces once the criterion's own check actually
    # calls into the provider, proving the loud-error path isn't just
    # the up-front health check.
    def _boom(self):
        raise workitems.WorkItemValidationError("simulated tracker failure")

    monkeypatch.setattr(FilesWorkItemProvider, "list_milestones", _boom)
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-exists")])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    with pytest.raises(gate.WorkItemsUnavailableError):
        evaluate_report(resolution, project, state.run, _config())


def test_record_verdict_on_a_workitems_provider_error_writes_nothing(project, ccpr_root):
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-exists")])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    with pytest.raises(gate.WorkItemsUnavailableError):
        record_verdict(resolution, project, state.run, None)

    after = runs.load_run(project, state.run)
    assert after.gate_attempts == 0
    assert after.last_gate is None


# --- full CriterionResult equality, one per check (repo convention -- see
# e.g. test_evaluate_manual_criterion_reports_the_full_criterion_result) ---


def test_evaluate_workitems_epic_done_reports_the_full_criterion_result(project, ccpr_root):
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0] == gate.CriterionResult(
        "exit[0]", "workitems", "pass", detail=f"epic {epic.fields.id}: no open items"
    )


def test_evaluate_workitems_milestone_done_reports_the_full_criterion_result(project, ccpr_root):
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, milestone_mode="optional")
    state = runs.start(
        resolution, "pb", project, ccpr_root, milestone="release-1", work_items_config=FILES_WORK_ITEMS_CONFIG
    )

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0] == gate.CriterionResult(
        "exit[0]", "workitems", "pass", detail="milestone 'release-1': no open items"
    )


def test_evaluate_workitems_milestone_exists_reports_the_full_criterion_result(project, ccpr_root):
    FilesWorkItemProvider(project).create_milestone("release-1")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-exists")])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0] == gate.CriterionResult(
        "exit[0]", "workitems", "pass", detail="1 milestone(s) exist"
    )


def test_evaluate_workitems_epic_planned_reports_the_full_criterion_result(project, ccpr_root):
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    provider.create_item(
        title="Story", type="story", priority="medium", parent=epic.fields.id, milestone="release-1"
    )
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-planned")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0] == gate.CriterionResult(
        "exit[0]", "workitems", "pass", detail=f"epic {epic.fields.id}: all 1 plannable item(s) have a milestone"
    )


# --- DoD scope, and the positive record_verdict() path ---


def test_evaluate_workitems_criterion_in_dod_scope(project, ccpr_root):
    FilesWorkItemProvider(project).create_milestone("release-1")
    build = _manifest("build")
    resolution = _resolution(
        "pb", ["build"], {"build": build}, dod=[WorkItemsCriterion(type="workitems", check="milestone-exists")]
    )
    state = runs.start(resolution, "pb", project, ccpr_root)
    record_verdict(resolution, project, state.run, None, judgements={})  # advance build -> dod due

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.scope == "dod"
    assert report.criteria[0] == gate.CriterionResult(
        "dod[0]", "workitems", "pass", detail="1 milestone(s) exist"
    )


def test_record_verdict_on_a_passing_workitems_criterion_advances_the_phase(project, ccpr_root):
    FilesWorkItemProvider(project).create_milestone("release-1")
    build = _manifest("build", exit=[WorkItemsCriterion(type="workitems", check="milestone-exists")])
    review = _manifest("review")
    resolution = _resolution("pb", ["build", "review"], {"build": build, "review": review})
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = record_verdict(resolution, project, state.run, _config(), judgements={})

    assert report.verdict == "passed"
    assert report.closed is False
    updated = runs.load_run(project, state.run)
    assert updated.phase == "review"


# ---------------------------------------------------------------------------
# criterion_types: which type each criterion id of the due gate has
# ---------------------------------------------------------------------------


def test_criterion_types_maps_the_phase_exit_ids_to_their_types_without_evaluating(project, ccpr_root):
    manifest = _manifest(
        "build",
        exit=[
            CommandCriterion(type="command", run="never-run"),
            ManualCriterion(type="manual", check="human ok"),
            ReviewCriterion(type="review", by="qa", check="looks good"),
        ],
        read_only=True,
    )
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    types = gate.criterion_types(resolution, project, state.run, None)

    assert types == {"exit[0]": "command", "exit[1]": "manual", "exit[2]": "review", "read-only": "read-only"}


def test_criterion_types_maps_the_dod_ids_once_the_dod_is_due(project, ccpr_root):
    build = _manifest("build")
    dod = [ReviewCriterion(type="review", by="qa", check="ok"), ManualCriterion(type="manual", check="ship it")]
    resolution = _resolution("pb", ["build"], {"build": build}, dod=dod)
    state = runs.start(resolution, "pb", project, ccpr_root)
    record_verdict(resolution, project, state.run, None, judgements={})

    types = gate.criterion_types(resolution, project, state.run, None)

    assert types == {"dod[0]": "review", "dod[1]": "manual"}


def test_criterion_types_includes_regulatory_pack_criteria(project, ccpr_root):
    (ccpr_root / "regulatory").mkdir()
    (ccpr_root / "regulatory" / "gdpr.md").write_text(
        "---\n"
        "id: gdpr\n"
        "title: GDPR\n"
        "criteria:\n"
        "  - tags: [data-handling]\n"
        "    criterion:\n"
        "      type: manual\n"
        "      check: personal data processing is documented\n"
        "---\n"
        "# GDPR\n"
    )
    source = Source("ccpr", "ccpr", ccpr_root)
    tagged = _manifest("tagged", tags=["data-handling"])
    resolution = _resolution("pb", ["tagged"], {"tagged": tagged}, source=source)
    state = runs.start(resolution, "pb", project, ccpr_root)

    types = gate.criterion_types(resolution, project, state.run, _config(regulatory=["gdpr"]))

    assert types == {"regulatory:gdpr[0]": "manual"}


def test_criterion_types_raises_for_a_closed_run(project, ccpr_root):
    build = _manifest("build")
    two = _manifest("two")
    resolution = _resolution("pb", ["build", "two"], {"build": build, "two": two})
    state = runs.start(resolution, "pb", project, ccpr_root)
    runs.close(project, state.run, "done")

    with pytest.raises(runs.RunNotOpenError):
        gate.criterion_types(resolution, project, state.run, None)


def test_criterion_types_keeps_the_evaluation_order_exit_then_regulatory_then_read_only(project, ccpr_root):
    (ccpr_root / "regulatory").mkdir()
    (ccpr_root / "regulatory" / "gdpr.md").write_text(
        "---\n"
        "id: gdpr\n"
        "title: GDPR\n"
        "criteria:\n"
        "  - tags: [data-handling]\n"
        "    criterion:\n"
        "      type: manual\n"
        "      check: personal data processing is documented\n"
        "---\n"
        "# GDPR\n"
    )
    source = Source("ccpr", "ccpr", ccpr_root)
    manifest = _manifest(
        "tagged",
        tags=["data-handling"],
        exit=[ManualCriterion(type="manual", check="human ok"), ReviewCriterion(type="review", by="qa", check="ok")],
        read_only=True,
    )
    resolution = _resolution("pb", ["tagged"], {"tagged": manifest}, source=source)
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(regulatory=["gdpr"])

    types = gate.criterion_types(resolution, project, state.run, config)
    report = evaluate_report(resolution, project, state.run, config)

    expected = ["exit[0]", "exit[1]", "regulatory:gdpr[0]", "read-only"]
    assert list(types) == expected
    assert [c.id for c in report.criteria] == expected
    assert [c.type for c in report.criteria] == list(types.values())


# -- workitems: epic-bound / mode later ---------------------------------------


def test_evaluate_workitems_epic_bound_passes_when_the_run_has_an_epic_bound(project, ccpr_root):
    epic = FilesWorkItemProvider(project).create_item(title="Ship v2", type="epic", priority="high")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-bound")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="later")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "pass"
    assert epic.fields.id in report.criteria[0].detail


def test_evaluate_workitems_epic_bound_fails_while_no_work_item_is_bound(project, ccpr_root):
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-bound")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="later")
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert "no work item" in report.criteria[0].detail


def test_evaluate_workitems_epic_bound_fails_when_the_bound_item_is_not_an_epic(project, ccpr_root):
    story = FilesWorkItemProvider(project).create_item(title="Not an epic", type="story", priority="medium")
    resolution_before = _resolution("pb", ["review"], {"review": _manifest("review")}, work_item_mode="later")
    state = runs.start(
        resolution_before, "pb", project, ccpr_root, work_item=story.fields.id,
        work_items_config=FILES_WORK_ITEMS_CONFIG,
    )
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-bound")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="later")

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert "not an epic" in report.criteria[0].detail


@pytest.mark.parametrize("check", ["epic-done", "epic-planned"])
def test_evaluate_epic_criteria_fail_cleanly_on_a_later_mode_run_with_no_epic_bound(project, ccpr_root, check):
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check=check)])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="later")
    state = runs.start(resolution, "pb", project, ccpr_root)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert "no work item" in report.criteria[0].detail


# ---------------------------------------------------------------------------
# inbox criterion
# ---------------------------------------------------------------------------


def _file_finding(project, name, summary):
    incoming = project / ".ccpr-state" / "inbox" / "incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    (incoming / name).write_text(
        "---\n"
        'timestamp: "2026-01-01T00:00:00+00:00"\n'
        "source:\n  agent: dev\n"
        f"kind: bug\nseverity: low\nlocation: some/file.py:1\nsummary: {summary}\n"
        "---\nDetails.\n",
        encoding="utf-8",
    )


def _inbox_gate(project, ccpr_root):
    manifest = _manifest("triage-inbox", exit=[InboxCriterion(type="inbox")])
    resolution = _resolution("pb", ["triage-inbox"], {"triage-inbox": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)
    # No config at all: the inbox check must not need a work-item provider.
    return lambda: evaluate_report(resolution, project, state.run, None).criteria[0]


def test_evaluate_inbox_criterion_passes_with_an_empty_inbox(project, ccpr_root):
    result = _inbox_gate(project, ccpr_root)()

    assert (result.type, result.status) == ("inbox", "pass")


def test_evaluate_inbox_criterion_fails_listing_every_open_entry(project, ccpr_root):
    _file_finding(project, "a.md", "First finding.")
    _file_finding(project, "b.md", "Second finding.")
    inbox.ingest(project)
    first, second = (e.fingerprint for e in inbox.list_entries(project))
    evaluate = _inbox_gate(project, ccpr_root)

    failed = evaluate()
    inbox.set_status(project, first, "converted", reference="IC-1")
    one_left = evaluate()
    inbox.set_status(project, second, "rejected", reason="no action needed")
    none_left = evaluate()

    assert failed.status == "fail"
    assert first in failed.detail and second in failed.detail
    assert one_left.status == "fail"
    assert first not in one_left.detail and second in one_left.detail
    assert none_left.status == "pass"


def test_evaluate_inbox_criterion_fails_while_findings_wait_in_incoming(project, ccpr_root):
    _file_finding(project, "a.md", "Not ingested yet.")
    _file_finding(project, "b.md", "Also not ingested.")
    evaluate = _inbox_gate(project, ccpr_root)

    waiting = evaluate()
    inbox.ingest(project)
    for entry in inbox.list_entries(project):
        inbox.set_status(project, entry.fingerprint, "rejected", reason="no action needed")
    done = evaluate()

    assert waiting.status == "fail"
    assert "2 waiting in incoming/" in waiting.detail
    assert "ccpr inbox ingest" in waiting.detail
    assert done.status == "pass"


# ---------------------------------------------------------------------------
# workitems criterion: sprint-planned / sprint-done
# ---------------------------------------------------------------------------

SPRINT = "APP Sprint 1"


def _sprint_gate(project, ccpr_root, check, *, sprint=SPRINT, with_epic=True):
    """`(provider, epic_id, evaluate)`: a run of a one-phase recipe whose exit
    is a `sprint-*` check, bound to a fresh epic, with `sprint` recorded in the
    run file (as `ccpr sprint start` would). `evaluate()` returns the criterion
    result of a fresh gate evaluation.
    """
    provider = FilesWorkItemProvider(project)
    provider.create_sprint(SPRINT)
    provider.create_sprint("APP Sprint 2")
    epic = provider.create_item(title="Ship v2", type="epic", priority="high") if with_epic else None
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check=check)])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional" if epic else "later")
    state = runs.start(
        resolution,
        "pb",
        project,
        ccpr_root,
        work_item=epic.fields.id if epic else None,
        work_items_config=FILES_WORK_ITEMS_CONFIG,
    )
    if sprint is not None:
        runs.update(project, state.run, "test", sprint=sprint)

    def evaluate():
        return evaluate_report(resolution, project, state.run, _config()).criteria[0]

    return provider, (epic.fields.id if epic else None), evaluate


def _story(provider, epic_id, title, *, sprint=SPRINT, state="open"):
    return provider.create_item(
        title=title, type="story", priority="medium", parent=epic_id, sprint=sprint, state=state
    )


def test_sprint_planned_passes_when_an_item_of_the_epic_carries_the_sprint(project, ccpr_root):
    provider, epic_id, evaluate = _sprint_gate(project, ccpr_root, "sprint-planned")
    _story(provider, epic_id, "Planned story")

    result = evaluate()

    assert result.status == "pass"
    assert result.type == "workitems"
    assert SPRINT in result.detail


def test_sprint_planned_fails_when_no_sprint_is_recorded_for_the_iteration(project, ccpr_root):
    provider, epic_id, evaluate = _sprint_gate(project, ccpr_root, "sprint-planned", sprint=None)
    _story(provider, epic_id, "Planned story")

    result = evaluate()

    assert result.status == "fail"
    assert "no sprint" in result.detail
    assert "sprint start" in result.detail


def test_sprint_planned_fails_when_the_run_has_no_epic_bound(project, ccpr_root):
    _provider, _epic_id, evaluate = _sprint_gate(project, ccpr_root, "sprint-planned", with_epic=False)

    result = evaluate()

    assert result.status == "fail"
    assert "epic" in result.detail


def test_sprint_planned_fails_when_no_item_carries_the_sprint(project, ccpr_root):
    provider, epic_id, evaluate = _sprint_gate(project, ccpr_root, "sprint-planned")
    _story(provider, epic_id, "Later story", sprint="APP Sprint 2")
    _story(provider, epic_id, "Unplanned story", sprint=None)

    result = evaluate()

    assert result.status == "fail"
    assert "nothing planned" in result.detail
    assert SPRINT in result.detail


def test_sprint_planned_still_passes_at_the_end_of_the_sprint_when_every_item_is_finished(project, ccpr_root):
    provider, epic_id, evaluate = _sprint_gate(project, ccpr_root, "sprint-planned")
    _story(provider, epic_id, "Shipped story", state="done")
    _story(provider, epic_id, "Dropped story", state="wont-do")

    result = evaluate()

    assert result.status == "pass"
    assert "2 item(s)" in result.detail


def test_sprint_planned_fails_once_every_item_has_left_the_sprint(project, ccpr_root):
    provider, epic_id, evaluate = _sprint_gate(project, ccpr_root, "sprint-planned")
    story = _story(provider, epic_id, "Shipped story", state="done")
    provider.update_item(story.fields.id, sprint=None)

    assert evaluate().status == "fail"


def test_sprint_done_passes_in_the_same_end_of_sprint_state_sprint_planned_passes_in(project, ccpr_root):
    provider, epic_id, evaluate = _sprint_gate(project, ccpr_root, "sprint-done")
    _story(provider, epic_id, "Shipped story", state="done")

    assert evaluate().status == "pass"


def test_sprint_done_fails_while_an_item_is_resolved_but_not_accepted(project, ccpr_root):
    provider, epic_id, evaluate = _sprint_gate(project, ccpr_root, "sprint-done")
    _story(provider, epic_id, "Shipped story", state="done")
    _story(provider, epic_id, "Waiting for acceptance", state="resolved")

    result = evaluate()

    assert result.status == "fail"
    assert "Waiting for acceptance" in result.detail


def test_sprint_done_fails_while_an_item_is_ready_but_not_built(project, ccpr_root):
    provider, epic_id, evaluate = _sprint_gate(project, ccpr_root, "sprint-done")
    _story(provider, epic_id, "Defined, not built", state="ready")

    assert evaluate().status == "fail"


def test_sprint_planned_does_not_count_items_of_another_epic(project, ccpr_root):
    provider, _epic_id, evaluate = _sprint_gate(project, ccpr_root, "sprint-planned")
    other_epic = provider.create_item(title="Other epic", type="epic", priority="low")
    _story(provider, other_epic.fields.id, "Story of another epic")

    assert evaluate().status == "fail"


def test_sprint_done_passes_when_every_item_of_the_sprint_is_finished(project, ccpr_root):
    provider, epic_id, evaluate = _sprint_gate(project, ccpr_root, "sprint-done")
    _story(provider, epic_id, "Shipped story", state="done")
    _story(provider, epic_id, "Dropped story", state="wont-do")

    result = evaluate()

    assert result.status == "pass"
    assert "Shipped story" in result.detail
    assert "Dropped story" in result.detail


def test_sprint_done_lists_every_item_of_the_sprint_with_its_state_one_line_each(project, ccpr_root):
    provider, epic_id, evaluate = _sprint_gate(project, ccpr_root, "sprint-done")
    shipped = _story(provider, epic_id, "Shipped story", state="done")
    dropped = _story(provider, epic_id, "Dropped story", state="wont-do")

    lines = evaluate().detail.splitlines()

    item_lines = [line for line in lines if line.lstrip().startswith(("-", "*"))]
    assert len(item_lines) == 2
    assert any(shipped.fields.id in line and "done" in line for line in item_lines)
    assert any(dropped.fields.id in line and "wont-do" in line for line in item_lines)


def test_sprint_done_fails_and_names_the_open_items_while_still_listing_every_item(project, ccpr_root):
    provider, epic_id, evaluate = _sprint_gate(project, ccpr_root, "sprint-done")
    shipped = _story(provider, epic_id, "Shipped story", state="done")
    open_item = _story(provider, epic_id, "Open story", state="open")
    in_progress = _story(provider, epic_id, "Busy story", state="in-progress")

    result = evaluate()

    assert result.status == "fail"
    assert "still open" in result.detail
    assert open_item.fields.id in result.detail
    assert in_progress.fields.id in result.detail
    assert shipped.fields.id in result.detail
    item_lines = [line for line in result.detail.splitlines() if line.lstrip().startswith(("-", "*"))]
    assert len(item_lines) == 3


def test_sprint_done_ignores_an_open_item_that_moved_to_a_later_sprint(project, ccpr_root):
    provider, epic_id, evaluate = _sprint_gate(project, ccpr_root, "sprint-done")
    _story(provider, epic_id, "Shipped story", state="done")
    moved = _story(provider, epic_id, "Moved story", state="open")
    provider.update_item(moved.fields.id, sprint="APP Sprint 2")

    result = evaluate()

    assert result.status == "pass"
    assert "Moved story" not in result.detail


def test_sprint_done_ignores_open_items_of_the_epic_outside_the_sprint(project, ccpr_root):
    provider, epic_id, evaluate = _sprint_gate(project, ccpr_root, "sprint-done")
    _story(provider, epic_id, "Shipped story", state="done")
    _story(provider, epic_id, "Backlog story", sprint=None, state="open")

    assert evaluate().status == "pass"


def test_sprint_done_ignores_items_of_another_epic(project, ccpr_root):
    provider, epic_id, evaluate = _sprint_gate(project, ccpr_root, "sprint-done")
    _story(provider, epic_id, "Shipped story", state="done")
    other_epic = provider.create_item(title="Other epic", type="epic", priority="low")
    _story(provider, other_epic.fields.id, "Open story of another epic", state="open")

    assert evaluate().status == "pass"


def test_sprint_done_fails_when_no_sprint_is_recorded_for_the_iteration(project, ccpr_root):
    _provider, _epic_id, evaluate = _sprint_gate(project, ccpr_root, "sprint-done", sprint=None)

    result = evaluate()

    assert result.status == "fail"
    assert "no sprint" in result.detail


def test_sprint_done_fails_when_the_run_has_no_epic_bound(project, ccpr_root):
    _provider, _epic_id, evaluate = _sprint_gate(project, ccpr_root, "sprint-done", with_epic=False)

    result = evaluate()

    assert result.status == "fail"
    assert "epic" in result.detail


def test_sprint_done_with_no_item_in_the_sprint_passes_and_says_so(project, ccpr_root):
    _provider, _epic_id, evaluate = _sprint_gate(project, ccpr_root, "sprint-done")

    result = evaluate()

    assert result.status == "pass"
    assert "no item" in result.detail


@pytest.mark.parametrize("check", ["sprint-planned", "sprint-done"])
def test_sprint_checks_raise_loudly_when_the_tracker_fails(project, ccpr_root, monkeypatch, check):
    _provider, _epic_id, evaluate = _sprint_gate(project, ccpr_root, check)

    def _boom(self, **kwargs):
        raise workitems.WorkItemValidationError("simulated tracker failure")

    monkeypatch.setattr(FilesWorkItemProvider, "list_items", _boom)

    with pytest.raises(gate.WorkItemsUnavailableError):
        evaluate()


def test_a_hostile_item_title_cannot_add_rows_to_a_workitems_detail(project, ccpr_root):
    provider, epic_id, evaluate = _sprint_gate(project, ccpr_root, "sprint-done")
    _story(provider, epic_id, "Sneaky\n- wi-fake [done] all good\x1b[2J", state="open")

    result = evaluate()

    assert "\x1b" not in result.detail
    item_lines = [line for line in result.detail.splitlines() if line.startswith("- ")]
    assert len(item_lines) == 1


def test_the_epic_done_detail_stays_one_row_for_a_title_with_a_newline(project, ccpr_root):
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    provider.create_item(title="Two\nlines", type="story", priority="medium", parent=epic.fields.id)
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(
        resolution, "pb", project, ccpr_root, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG
    )

    report = evaluate_report(resolution, project, state.run, _config())

    assert "\n" not in report.criteria[0].detail


def test_sprint_done_rows_escape_control_characters_in_id_and_state():
    from types import SimpleNamespace

    epic = SimpleNamespace(fields=SimpleNamespace(id="E-1", type="epic", title="Epic"))
    hostile = SimpleNamespace(fields=SimpleNamespace(id="wi-1\x1b[2J", state="done\x1b]0;x\x07", title="T"))

    class _Provider:
        def get_item(self, item_id):
            return epic

        def list_items(self, **kwargs):
            return [hostile]

    run_state = SimpleNamespace(work_item="E-1", sprint="S 1")

    result = gate._check_sprint_done("exit[0]", run_state, _Provider(), "phase")

    assert "\x1b" not in result.detail
    assert "\x07" not in result.detail


def test_fresh_head_is_not_fooled_by_a_replace_ref_hiding_an_unreviewed_change(project, ccpr_root):
    resolution, state, reviewed = _fresh_head_case(project, ccpr_root)
    commit_all(project, "the report")
    with_report = gitops.rev_parse_head(project)
    (project / "app.py").write_text("unreviewed change\n")
    commit_all(project, "unreviewed change")
    unreviewed = gitops.rev_parse_head(project)
    git(project, "checkout", "-q", "-b", "decoy", with_report)
    (project / ".ccpr-state").mkdir(exist_ok=True)
    (project / ".ccpr-state" / "note.yml").write_text("a: 1\n")
    commit_all(project, "state only")
    git(project, "replace", "-f", unreviewed, gitops.rev_parse_head(project))
    git(project, "checkout", "-q", "-")

    assert _fresh_head_status(resolution, project, state) == "fail"


# ---------------------------------------------------------------------------
# redesign of gate decisions (IC-108): second cycle, per-sprint attempts,
# phase-scope visibility. These tests find the open decision generically
# (state == "open"), never by its id format.
# ---------------------------------------------------------------------------


def _open_decisions(project, run_id):
    return [d for d in runs.load_run(project, run_id).decisions if d.state == "open"]


def test_a_second_three_strikes_cycle_after_retry_opens_a_new_decidable_decision(project, ccpr_root):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})
    first = _fail_three_times(resolution, project, state.run, config)
    gate.decide(resolution, project, state.run, first.id, "retry")

    for _ in (1, 2, 3):
        record_verdict(resolution, project, state.run, config, judgements={})

    [second] = _open_decisions(project, state.run)
    gate.decide(resolution, project, state.run, second.id, "retry")
    assert _open_decisions(project, state.run) == []
    record_verdict(resolution, project, state.run, config, judgements={})


def test_a_second_cycle_decision_can_be_decided_with_abort(project, ccpr_root):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})
    first = _fail_three_times(resolution, project, state.run, config)
    gate.decide(resolution, project, state.run, first.id, "retry")
    for _ in (1, 2, 3):
        record_verdict(resolution, project, state.run, config, judgements={})
    [second] = _open_decisions(project, state.run)

    gate.decide(resolution, project, state.run, second.id, "abort", config=config)

    assert runs.load_run(project, state.run).status == "closed"


def _per_sprint_gate_setup(project, ccpr_root):
    sprint = _manifest("sprint", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["sprint"], {"sprint": sprint})
    for entry in resolution.recipes["pb"].phases:
        entry.repeat = "per-sprint"
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "test -f ok.flag"})
    return resolution, state.run, config


def test_failed_attempts_do_not_leak_into_the_next_iteration_of_a_per_sprint_phase(project, ccpr_root):
    resolution, run_id, config = _per_sprint_gate_setup(project, ccpr_root)
    for _ in (1, 2):
        assert record_verdict(resolution, project, run_id, config, judgements={}).verdict == "failed"
    (project / "ok.flag").write_text("ok\n")
    assert record_verdict(resolution, project, run_id, config, judgements={}).verdict == "passed"
    [repeat] = _open_decisions(project, run_id)
    decide_repeat(resolution, project, run_id, repeat.id, "next-iteration")
    (project / "ok.flag").unlink()

    report = record_verdict(resolution, project, run_id, config, judgements={})

    assert report.verdict == "failed"
    assert report.attempt == 1
    assert _open_decisions(project, run_id) == []


def test_next_iteration_starts_the_attempt_counter_at_zero(project, ccpr_root):
    resolution, run_id, config = _per_sprint_gate_setup(project, ccpr_root)
    (project / "ok.flag").write_text("ok\n")
    record_verdict(resolution, project, run_id, config, judgements={})
    [repeat] = _open_decisions(project, run_id)
    # a stale counter, whatever left it behind, must not survive the new iteration
    runs.update(project, run_id, "test", gate_attempts=2)
    decide_repeat(resolution, project, run_id, repeat.id, "next-iteration")
    (project / "ok.flag").unlink()

    report = record_verdict(resolution, project, run_id, config, judgements={})

    assert report.attempt == 1
    assert _open_decisions(project, run_id) == []


def test_next_action_reports_an_open_phase_scope_gate_decision_as_pending(project, ccpr_root):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    action = flow.next_action(resolution.recipe("pb"), runs.load_run(project, state.run))

    assert isinstance(action, flow.DecisionPending)
    assert action.decision.id == decision.id


def test_adjust_recipe_is_not_an_option_of_a_gate_decision(project, ccpr_root):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    assert "adjust-recipe" not in decision.options
    with pytest.raises(gate.GateError):
        gate.decide(resolution, project, state.run, decision.id, "adjust-recipe")


def test_an_open_repeat_decision_blocks_the_gate_evaluation(project, ccpr_root):
    sprint = _manifest("sprint")
    resolution = _resolution("pb", ["sprint"], {"sprint": sprint})
    for entry in resolution.recipes["pb"].phases:
        entry.repeat = "per-sprint"
    state = runs.start(resolution, "pb", project, ccpr_root)
    flow.gate_passed(resolution, project, state.run)
    [repeat] = _open_decisions(project, state.run)
    assert repeat.kind == "repeat"

    with pytest.raises(gate.GateDecisionPendingError):
        gate.evaluate(resolution, project, state.run, _config())


def test_recording_a_stale_evaluation_is_refused_and_writes_nothing(project, ccpr_root):
    build = _manifest("build")
    done = _manifest("done", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build", "done"], {"build": build, "done": done})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})
    stale = gate.evaluate(resolution, project, state.run, config)
    record_verdict(resolution, project, state.run, config)  # another session gates the run: build -> done
    before = runs.load_run(project, state.run)
    log_before = _log(project)

    with pytest.raises(gate.NotGateDueError, match="changed"):
        gate.record(stale, config)

    assert runs.load_run(project, state.run) == before
    assert _log(project) == log_before


def test_an_abort_whose_close_fails_leaves_the_decision_open_and_the_abort_re_runnable(project, ccpr_root):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project, ccpr_root)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)
    before = runs.load_run(project, state.run)
    hook = project / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)

    with pytest.raises(gitops.GitError):
        gate.decide(resolution, project, state.run, decision.id, "abort", config=config)

    assert runs.load_run(project, state.run) == before
    hook.unlink()
    gate.decide(resolution, project, state.run, decision.id, "abort", config=config)
    assert runs.load_run(project, state.run).status == "closed"
    close_message = git(project, "log", "-1", "--format=%B")
    assert f"decision: {decision.id} -> abort" in close_message


# ---------------------------------------------------------------------------
# unchanged criterion
# ---------------------------------------------------------------------------


def _unchanged_run(project, ccpr_root, paths=("guarded/",), *, dod=None, exit_criteria=True):
    (project / "guarded").mkdir(exist_ok=True)
    (project / "guarded" / "keep.md").write_text("keep\n")
    commit_all(project, "guarded fixtures")
    criterion = UnchangedCriterion(type="unchanged", paths=list(paths))
    manifest = _manifest("build", exit=[criterion] if exit_criteria else [])
    resolution = _resolution("pb", ["build"], {"build": manifest}, dod=dod)
    state = runs.start(resolution, "pb", project, ccpr_root)
    return resolution, state


def _unchanged_result(resolution, project, run_id, criterion_id="exit[0]"):
    report = evaluate_report(resolution, project, run_id, None)
    return next(c for c in report.criteria if c.id == criterion_id)


def test_unchanged_criterion_passes_when_nothing_under_its_paths_changed(project, ccpr_root):
    resolution, state = _unchanged_run(project, ccpr_root)

    result = _unchanged_result(resolution, project, state.run)

    assert (result.type, result.status) == ("unchanged", "pass")


def test_unchanged_criterion_fails_on_a_modified_file_and_names_it(project, ccpr_root):
    resolution, state = _unchanged_run(project, ccpr_root)
    (project / "guarded" / "keep.md").write_text("edited\n")

    result = _unchanged_result(resolution, project, state.run)

    assert result.status == "fail"
    assert "guarded/keep.md" in result.detail


def test_unchanged_criterion_fails_on_a_deleted_file(project, ccpr_root):
    resolution, state = _unchanged_run(project, ccpr_root)
    (project / "guarded" / "keep.md").unlink()

    assert _unchanged_result(resolution, project, state.run).status == "fail"


def test_unchanged_criterion_fails_on_a_new_untracked_file(project, ccpr_root):
    resolution, state = _unchanged_run(project, ccpr_root)
    (project / "guarded" / "new.md").write_text("new\n")

    result = _unchanged_result(resolution, project, state.run)

    assert result.status == "fail"
    assert "guarded/new.md" in result.detail


def test_unchanged_criterion_fails_on_a_change_committed_during_the_phase(project, ccpr_root):
    resolution, state = _unchanged_run(project, ccpr_root)
    (project / "guarded" / "keep.md").write_text("edited\n")
    commit_all(project, "edit during the phase")

    assert _unchanged_result(resolution, project, state.run).status == "fail"


def test_unchanged_criterion_ignores_a_change_outside_its_paths(project, ccpr_root):
    resolution, state = _unchanged_run(project, ccpr_root)
    (project / "README.md").write_text("changed\n")
    (project / "other.md").write_text("new\n")

    assert _unchanged_result(resolution, project, state.run).status == "pass"


def test_unchanged_criterion_errors_when_the_run_recorded_no_base(project, ccpr_root):
    resolution, state = _unchanged_run(project, ccpr_root)
    runs.update(project, state.run, "test", iteration_base=None, iteration_content_base=None)

    result = _unchanged_result(resolution, project, state.run)

    assert result.status == "error"
    assert "base" in result.detail


def test_unchanged_criterion_in_the_dod_is_measured_from_the_run_base(project, ccpr_root):
    dod = [UnchangedCriterion(type="unchanged", paths=["guarded/"])]
    resolution, state = _unchanged_run(project, ccpr_root, exit_criteria=False, dod=dod)
    (project / "guarded" / "keep.md").write_text("edited\n")
    commit_all(project, "edit during the run")
    runs.update(project, state.run, "test", iteration_base=gitops.rev_parse_head(project))
    flow.gate_passed(resolution, project, state.run)

    result = _unchanged_result(resolution, project, state.run, "dod[0]")

    assert result.status == "fail"


def test_unchanged_criterion_is_known_to_criterion_types_as_unchanged(project, ccpr_root):
    resolution, state = _unchanged_run(project, ccpr_root)

    assert gate.criterion_types(resolution, project, state.run, None)["exit[0]"] == "unchanged"


# ---------------------------------------------------------------------------
# default unchanged check for phases with subagents
# ---------------------------------------------------------------------------


def _default_unchanged_run(project, ccpr_root, *, team=("senior-developer",), read_only=False, may_change=None):
    (project / ".ccpr-local").mkdir()
    (project / ".ccpr-local" / "recipe.md").write_text("recipe\n")
    (project / ".claude" / "rules").mkdir(parents=True)
    (project / ".claude" / "rules" / "one.md").write_text("one\n")
    (project / "ccpr.config.yml").write_text("version: 1\n")
    commit_all(project, "protected fixtures")
    manifest = _manifest("build", team=list(team), read_only=read_only, may_change=may_change)
    resolution = _resolution("pb", ["build"], {"build": manifest})
    return resolution, runs.start(resolution, "pb", project, ccpr_root)


def _default_result(resolution, project, run_id):
    report = evaluate_report(resolution, project, run_id, None)
    return next((c for c in report.criteria if c.id == "unchanged"), None)


def test_a_phase_with_subagents_passes_the_default_check_when_the_protected_paths_are_untouched(project, ccpr_root):
    resolution, state = _default_unchanged_run(project, ccpr_root)

    assert _default_result(resolution, project, state.run).status == "pass"


@pytest.mark.parametrize(
    "relative_path",
    [
        ".ccpr-local/recipe.md",
        ".ccpr-local/new/phase.md",
        "ccpr.config.yml",
        ".claude/rules/one.md",
        ".claude/rules/deep/new.md",
    ],
)
def test_a_phase_with_subagents_fails_the_default_check_when_a_protected_path_changes(project, ccpr_root, relative_path):
    resolution, state = _default_unchanged_run(project, ccpr_root)
    target = project / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("changed\n")

    result = _default_result(resolution, project, state.run)

    assert result.status == "fail"
    assert relative_path in result.detail


def test_the_default_check_does_not_cover_other_files(project, ccpr_root):
    resolution, state = _default_unchanged_run(project, ccpr_root)
    (project / "src.py").write_text("x = 1\n")
    (project / "docs").mkdir()
    (project / "docs" / "note.md").write_text("note\n")

    assert _default_result(resolution, project, state.run).status == "pass"


def test_a_phase_without_subagents_has_no_default_check(project, ccpr_root):
    resolution, state = _default_unchanged_run(project, ccpr_root, team=())
    (project / "ccpr.config.yml").write_text("version: 2\n")

    assert _default_result(resolution, project, state.run) is None


def test_a_read_only_phase_has_no_separate_default_check(project, ccpr_root):
    resolution, state = _default_unchanged_run(project, ccpr_root, read_only=True)

    assert _default_result(resolution, project, state.run) is None


def test_a_declared_exception_lets_the_phase_change_that_path(project, ccpr_root):
    resolution, state = _default_unchanged_run(project, ccpr_root, may_change=["ccpr.config.yml"])
    (project / "ccpr.config.yml").write_text("version: 2\n")

    assert _default_result(resolution, project, state.run).status == "pass"


def test_an_exception_for_one_file_keeps_its_siblings_protected(project, ccpr_root):
    resolution, state = _default_unchanged_run(project, ccpr_root, may_change=[".claude/rules/constitution.md"])
    (project / ".claude" / "rules" / "constitution.md").write_text("rules\n")
    assert _default_result(resolution, project, state.run).status == "pass"

    (project / ".claude" / "rules" / "one.md").write_text("one, edited\n")

    assert _default_result(resolution, project, state.run).status == "fail"


def _start_with_edits_before_entry(project, ccpr_root, **kwargs):
    """A team phase started while a protected file is modified and another one is untracked."""
    (project / "ccpr.config.yml").write_text("version: 1\n")
    commit_all(project, "config")
    (project / "ccpr.config.yml").write_text("version: 1\nedited: before entry\n")
    (project / ".claude" / "rules").mkdir(parents=True)
    (project / ".claude" / "rules" / "x.md").write_text("untracked before entry\n")
    manifest = _manifest("build", team=["senior-developer"], **kwargs)
    resolution = _resolution("pb", ["build"], {"build": manifest})
    return resolution, runs.start(resolution, "pb", project, ccpr_root)


def test_edits_already_present_at_phase_entry_do_not_fail_the_default_check(project, ccpr_root):
    resolution, state = _start_with_edits_before_entry(project, ccpr_root)

    assert _default_result(resolution, project, state.run).status == "pass"


def test_a_further_edit_after_phase_entry_still_fails_the_default_check(project, ccpr_root):
    resolution, state = _start_with_edits_before_entry(project, ccpr_root)
    (project / ".claude" / "rules" / "x.md").write_text("edited during the phase\n")

    result = _default_result(resolution, project, state.run)

    assert result.status == "fail"
    assert ".claude/rules/x.md" in result.detail


def test_committing_an_edit_present_at_entry_does_not_fail_the_default_check(project, ccpr_root):
    resolution, state = _start_with_edits_before_entry(project, ccpr_root)
    commit_all(project, "commit what was edited before the phase")

    assert _default_result(resolution, project, state.run).status == "pass"


def test_a_run_file_without_a_content_base_falls_back_to_the_commit_base(project, ccpr_root):
    resolution, state = _start_with_edits_before_entry(project, ccpr_root)
    runs.update(project, state.run, "test", iteration_content_base=None)

    result = _default_result(resolution, project, state.run)

    assert result.status == "fail"
    assert "ccpr.config.yml" in result.detail


def test_an_explicit_unchanged_criterion_ignores_an_edit_present_at_phase_entry(project, ccpr_root):
    (project / "guarded").mkdir()
    (project / "guarded" / "keep.md").write_text("keep\n")
    commit_all(project, "guarded fixtures")
    (project / "guarded" / "keep.md").write_text("edited before entry\n")
    manifest = _manifest("build", exit=[UnchangedCriterion(type="unchanged", paths=["guarded/"])])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project, ccpr_root)

    assert _unchanged_result(resolution, project, state.run).status == "pass"

    (project / "guarded" / "keep.md").write_text("edited during the phase\n")

    assert _unchanged_result(resolution, project, state.run).status == "fail"


def test_a_dod_unchanged_criterion_ignores_an_edit_present_at_run_start(project, ccpr_root):
    (project / "guarded").mkdir()
    (project / "guarded" / "keep.md").write_text("keep\n")
    commit_all(project, "guarded fixtures")
    (project / "guarded" / "keep.md").write_text("edited before the run\n")
    dod = [UnchangedCriterion(type="unchanged", paths=["guarded/"])]
    manifest = _manifest("build", exit=[])
    resolution = _resolution("pb", ["build"], {"build": manifest}, dod=dod)
    state = runs.start(resolution, "pb", project, ccpr_root)
    flow.gate_passed(resolution, project, state.run)

    assert _unchanged_result(resolution, project, state.run, "dod[0]").status == "pass"

    (project / "guarded" / "keep.md").write_text("edited during the run\n")

    assert _unchanged_result(resolution, project, state.run, "dod[0]").status == "fail"


def test_the_changed_paths_in_the_detail_carry_no_terminal_control_characters(project, ccpr_root):
    resolution, state = _unchanged_run(project, ccpr_root)
    (project / "guarded" / "evil\x1b[31mred.md").write_text("x\n")

    result = _unchanged_result(resolution, project, state.run)

    assert result.status == "fail"
    assert "\x1b" not in result.detail


def test_a_glob_exception_lets_the_phase_add_a_nested_file_but_keeps_the_other_paths_protected(project, ccpr_root):
    resolution, state = _default_unchanged_run(project, ccpr_root, may_change=[".claude/rules/**"])
    (project / ".claude" / "rules" / "deep").mkdir()
    (project / ".claude" / "rules" / "deep" / "new.md").write_text("new nested rule\n")
    (project / ".claude" / "rules" / "one.md").write_text("one, edited\n")
    assert _default_result(resolution, project, state.run).status == "pass"

    (project / "ccpr.config.yml").write_text("version: 2\n")

    result = _default_result(resolution, project, state.run)
    assert result.status == "fail"
    assert "ccpr.config.yml" in result.detail
    assert ".claude/rules" not in result.detail


def test_the_default_check_is_listed_by_criterion_types(project, ccpr_root):
    resolution, state = _default_unchanged_run(project, ccpr_root)

    assert gate.criterion_types(resolution, project, state.run, None)["unchanged"] == "unchanged"
