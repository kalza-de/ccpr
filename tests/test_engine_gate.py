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

import yaml
from _sprint_test_helpers import add_sprint
from ccpr import paths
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
    SprintBranchCriterion,
    UnchangedCriterion,
    WorkItemsCriterion,
)
from ccpr.schema.frontmatter import extract_frontmatter
from ccpr.schema.phase import PhaseManifest
from ccpr.schema.recipe import MilestonePolicy, PhaseEntry, Recipe, WorkItemPolicy
from ccpr.schema.run import Decision

from _engine_test_helpers import (
    FILES_WORK_ITEMS_CONFIG,
    commit_all,
    commit_run_file_as_engine,
    decide_repeat,
    evaluate_report,
    git,
    init_repo,
    record_verdict,
)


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


def test_evaluate_artifact_criterion_a_heading_match_is_not_a_substring_match(project):
    (project / "docs").mkdir()
    (project / "docs" / "SECURITY.md").write_text("This document discusses Auth flows, but has no such heading.\n")
    manifest = _manifest(
        "review", exit=[ArtifactCriterion(type="artifact", path="docs/SECURITY.md", sections=["Auth"])]
    )
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].id == "exit[0]"
    assert report.criteria[0].type == "artifact"
    assert report.criteria[0].status == "fail"
    assert "Auth" in report.criteria[0].detail


def test_evaluate_artifact_criterion_passes_on_a_real_heading(project):
    (project / "docs").mkdir()
    (project / "docs" / "SECURITY.md").write_text("# Auth\n\nDetails.\n")
    manifest = _manifest(
        "review", exit=[ArtifactCriterion(type="artifact", path="docs/SECURITY.md", sections=["Auth"])]
    )
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "pass"


def test_evaluate_artifact_criterion_rejects_an_absolute_path(project):
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="/etc/passwd")])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "error"


def test_evaluate_artifact_criterion_rejects_a_path_escaping_the_project(project):
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="../outside.md")])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "error"


def test_evaluate_artifact_criterion_ignores_a_heading_like_line_inside_a_fenced_code_block(project):
    (project / "docs").mkdir()
    (project / "docs" / "SECURITY.md").write_text("Example config:\n\n```yaml\n# Auth\nenabled: true\n```\n")
    manifest = _manifest(
        "review", exit=[ArtifactCriterion(type="artifact", path="docs/SECURITY.md", sections=["Auth"])]
    )
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "fail"


def test_evaluate_artifact_criterion_requires_whitespace_before_a_trailing_hash(project):
    (project / "docs").mkdir()
    (project / "docs" / "SECURITY.md").write_text("# C#\n\nDetails.\n")
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="docs/SECURITY.md", sections=["C#"])])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "pass"


def test_evaluate_artifact_criterion_rejects_an_oversized_file(project):
    (project / "docs").mkdir()
    big = "x" * (gate._MAX_ARTIFACT_READ_SIZE + 1)
    (project / "docs" / "BIG.md").write_text(big)
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="docs/BIG.md", sections=["Auth"])])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "error"


def test_evaluate_artifact_criterion_rejects_a_non_regular_file(project):
    import os

    (project / "docs").mkdir()
    fifo_path = project / "docs" / "FIFO.md"
    os.mkfifo(fifo_path)
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="docs/FIFO.md")])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "error"


def test_evaluate_artifact_criterion_with_no_path_is_pending_review_by_gate_by(project):
    manifest = _manifest(
        "review",
        gate_by="qa",
        exit=[ArtifactCriterion(type="artifact", check="the design doc reads well")],
    )
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "pending"
    assert report.criteria[0].judge == "qa"


# ---------------------------------------------------------------------------
# artifact criterion: path placeholders ({run}/{phase}/{iteration})
# ---------------------------------------------------------------------------


def test_evaluate_artifact_criterion_substitutes_run_phase_iteration_placeholders(project):
    manifest = _manifest(
        "review",
        exit=[ArtifactCriterion(type="artifact", path=".ccpr-docs/reviews/{run}-{phase}-{iteration}.md")],
    )
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)
    (project / ".ccpr-docs" / "reviews").mkdir(parents=True)
    (project / ".ccpr-docs" / "reviews" / f"{state.run}-review-0.md").write_text("the report\n")

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "pass"


def test_evaluate_artifact_criterion_placeholder_path_not_found_is_a_clear_fail(project):
    manifest = _manifest(
        "review",
        exit=[ArtifactCriterion(type="artifact", path=".ccpr-docs/reviews/{run}-{phase}-{iteration}.md")],
    )
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)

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


def test_evaluate_artifact_criterion_fresh_head_passes_when_reviewed_head_is_current(project):
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="docs/REVIEW.md", fresh_head=True)])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)
    _write_report(project, "docs/REVIEW.md", reviewed_head=gitops.rev_parse_head(project))

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "pass"


def test_evaluate_artifact_criterion_fresh_head_fails_when_head_moved_on_since_the_review(project):
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="docs/REVIEW.md", fresh_head=True)])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)
    stale_head = gitops.rev_parse_head(project)
    _write_report(project, "docs/REVIEW.md", reviewed_head=stale_head)
    (project / "CHANGE.md").write_text("one more change after the review\n")
    commit_all(project, "a change after the review")

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "fail"
    assert "stale" in report.criteria[0].detail.lower() or "re-review" in report.criteria[0].detail.lower()


def _fresh_head_case(project):
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="docs/REVIEW.md", fresh_head=True)])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)
    reviewed = gitops.rev_parse_head(project)
    _write_report(project, "docs/REVIEW.md", reviewed_head=reviewed)
    return resolution, state, reviewed


def _fresh_head_status(resolution, project, state):
    return evaluate_report(resolution, project, state.run, None).criteria[0].status


def test_fresh_head_stays_fresh_when_only_engine_state_was_committed_since(project):
    resolution, state, _ = _fresh_head_case(project)
    (project / ".ccpr-state").mkdir(exist_ok=True)
    (project / ".ccpr-state" / "note.yml").write_text("a: 1\n")
    commit_all(project, "engine state")

    assert _fresh_head_status(resolution, project, state) == "pass"


def test_fresh_head_stays_fresh_when_the_report_itself_was_committed(project):
    resolution, state, _ = _fresh_head_case(project)
    commit_all(project, "the report")

    assert _fresh_head_status(resolution, project, state) == "pass"


@pytest.mark.parametrize(
    "stray",
    [".ccpr-statex/f", "sub/.ccpr-state/f", "docs/REVIEW.md.bak", "docs/other.md", "-n", "a b/$(x).md"],
)
def test_fresh_head_is_stale_when_any_other_path_changed(project, stray):
    resolution, state, _ = _fresh_head_case(project)
    target = project / stray
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("x\n")
    commit_all(project, "other change")

    assert _fresh_head_status(resolution, project, state) == "fail"


def test_fresh_head_is_stale_when_another_file_was_deleted_since(project):
    (project / "old.md").write_text("x\n")
    commit_all(project, "add old")
    resolution, state, _ = _fresh_head_case(project)
    git(project, "rm", "-q", "old.md")
    git(project, "commit", "-q", "-m", "delete old")

    assert _fresh_head_status(resolution, project, state) == "fail"


def test_fresh_head_is_stale_when_a_file_was_renamed_out_of_engine_state(project):
    (project / ".ccpr-state").mkdir(exist_ok=True)
    (project / ".ccpr-state" / "n.yml").write_text("a: 1\n")
    commit_all(project, "state file")
    resolution, state, _ = _fresh_head_case(project)
    git(project, "mv", ".ccpr-state/n.yml", "n.yml")
    git(project, "commit", "-q", "-m", "move out")

    assert _fresh_head_status(resolution, project, state) == "fail"


def test_fresh_head_is_stale_when_reviewed_head_is_not_an_ancestor_of_head(project):
    resolution, state, reviewed = _fresh_head_case(project)
    git(project, "checkout", "-q", "--orphan", "other")
    git(project, "commit", "-q", "--allow-empty", "-m", "unrelated")
    side = gitops.rev_parse_head(project)
    git(project, "checkout", "-q", "-f", reviewed)
    _write_report(project, "docs/REVIEW.md", reviewed_head=side)

    assert _fresh_head_status(resolution, project, state) == "fail"


def test_fresh_head_is_stale_when_reviewed_head_is_an_unknown_commit(project):
    resolution, state, _ = _fresh_head_case(project)
    _write_report(project, "docs/REVIEW.md", reviewed_head="0" * 40)

    assert _fresh_head_status(resolution, project, state) == "fail"


def test_evaluate_artifact_criterion_fresh_head_fails_when_the_field_is_missing(project):
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="docs/REVIEW.md", fresh_head=True)])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)
    (project / "docs").mkdir()
    (project / "docs" / "REVIEW.md").write_text("---\nverdict: passed\n---\nNo reviewed_head here.\n")

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "fail"
    assert "reviewed_head" in report.criteria[0].detail


def test_evaluate_artifact_criterion_fresh_head_rejects_a_short_sha_bypass_attempt(project):
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="docs/REVIEW.md", fresh_head=True)])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)
    full_head = gitops.rev_parse_head(project)
    _write_report(project, "docs/REVIEW.md", reviewed_head=full_head[:7])

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "fail"


def test_evaluate_artifact_criterion_fresh_head_fails_with_no_frontmatter_at_all(project):
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="docs/REVIEW.md", fresh_head=True)])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)
    (project / "docs").mkdir()
    (project / "docs" / "REVIEW.md").write_text("Just prose, no frontmatter fences at all.\n")

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "fail"


@pytest.mark.parametrize(
    "second_key",
    [
        pytest.param("d: [1", id="syntax-error"),
        pytest.param("d: 2026-13-45", id="invalid-date"),
        pytest.param("d: " + "[" * 1000 + "]" * 1000, id="deep-nesting"),
    ],
)
def test_evaluate_artifact_criterion_fresh_head_fails_when_the_frontmatter_cannot_be_parsed(project, second_key):
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="docs/REVIEW.md", fresh_head=True)])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)
    (project / "docs").mkdir()
    (project / "docs" / "REVIEW.md").write_text(f"---\nreviewed_head: x\n{second_key}\n---\nBody.\n")

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "fail"
    assert report.criteria[0].detail.startswith("docs/REVIEW.md: fresh_head: true requires valid YAML frontmatter:")


def test_evaluate_artifact_criterion_combines_fresh_head_and_sections_like_holistic_review_does(project):
    """Pins the exact shape the shipped `holistic-review` phase uses:
    one artifact criterion checking both `fresh_head` and `sections` at
    once -- a single read must satisfy both, in either order of defect.
    """
    manifest = _manifest(
        "review",
        exit=[
            ArtifactCriterion(type="artifact", path="docs/REVIEW.md", sections=["Critical", "Verdict"], fresh_head=True)
        ],
    )
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)

    # Fresh HEAD, but missing a required section -- fresh_head alone
    # must not be enough to pass.
    _write_report(project, "docs/REVIEW.md", reviewed_head=gitops.rev_parse_head(project), body="## Critical\nNone.\n")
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


def test_evaluate_command_criterion_pass(project):
    manifest = _manifest("build", exit=[CommandCriterion(type="command", run="ok")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, _config(commands={"ok": "true"}))

    assert report.criteria[0].status == "pass"


def test_evaluate_command_criterion_fail(project):
    manifest = _manifest("build", exit=[CommandCriterion(type="command", run="bad")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, _config(commands={"bad": "false"}))

    assert report.criteria[0].status == "fail"


def test_evaluate_command_criterion_could_not_be_started_is_an_error_not_a_fail(project):
    manifest = _manifest("build", exit=[CommandCriterion(type="command", run="ghost")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project)
    config = _config(commands={"ghost": "this-binary-does-not-exist-anywhere-really"})

    report = evaluate_report(resolution, project, state.run, config)

    assert report.criteria[0].status == "error"


def test_evaluate_command_criterion_unknown_command_name_is_an_error(project):
    manifest = _manifest("build", exit=[CommandCriterion(type="command", run="unregistered")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, _config(commands={"other": "true"}))

    assert report.criteria[0].status == "error"


def test_evaluate_command_criterion_unparseable_command_string_is_an_error(project):
    """A malformed `commands:` entry (e.g. an unterminated quote) makes
    `shlex.split()` raise `ValueError` -- must degrade to an `error`
    criterion, not propagate and crash the whole gate evaluation.
    """
    manifest = _manifest("build", exit=[CommandCriterion(type="command", run="broken")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project)
    config = _config(commands={"broken": "echo 'unterminated"})

    report = evaluate_report(resolution, project, state.run, config)

    assert report.criteria[0].status == "error"
    assert "could not parse" in report.criteria[0].detail


def test_evaluate_command_criterion_blank_command_string_is_an_error(project):
    """A `commands:` entry that's all whitespace parses to an empty
    argv -- distinct from "unknown command name" (no matching config
    entry at all) and from "unparseable" (a shlex syntax error).
    """
    manifest = _manifest("build", exit=[CommandCriterion(type="command", run="blank")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project)
    config = _config(commands={"blank": "   "})

    report = evaluate_report(resolution, project, state.run, config)

    assert report.criteria[0].status == "error"
    assert "empty command" in report.criteria[0].detail


def test_evaluate_command_criterion_no_config_is_an_error(project):
    manifest = _manifest("build", exit=[CommandCriterion(type="command", run="tests")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "error"


# ---------------------------------------------------------------------------
# evaluate(): preview verdict, no state change
# ---------------------------------------------------------------------------


def test_evaluate_does_not_write_to_the_run_file(project):
    manifest = _manifest("build", exit=[ReviewCriterion(type="review", by="reviewer", check="looks good")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project)
    log_before = _log(project)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.verdict is None
    assert runs.load_run(project, state.run).last_gate is None
    assert _log(project) == log_before


def test_evaluate_includes_inbox_counts(project):
    manifest = _manifest("build")
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.inbox == {"open": 0, "high": 0, "new": 0, "incoming": 0}


# ---------------------------------------------------------------------------
# record_verdict(): judgements, passing, advancing
# ---------------------------------------------------------------------------


def test_record_verdict_with_judgements_passes_and_advances_with_one_boundary_commit(project):
    build = _manifest(
        "build",
        exit=[
            ReviewCriterion(type="review", by="reviewer", check="looks good"),
            ManualCriterion(type="manual", check="human ok"),
        ],
    )
    done = _manifest("done")
    resolution = _resolution("pb", ["build", "done"], {"build": build, "done": done})
    state = runs.start(resolution, "pb", project)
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


def test_record_verdict_rejects_a_negative_judgement_and_does_not_advance(project):
    build = _manifest("build", exit=[ReviewCriterion(type="review", by="reviewer", check="looks good")])
    done = _manifest("done")
    resolution = _resolution("pb", ["build", "done"], {"build": build, "done": done})
    state = runs.start(resolution, "pb", project)

    report = record_verdict(resolution, project, state.run, None, judgements={"exit[0]": (False, "not ready")})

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


def test_record_verdict_raises_when_a_pending_criterion_has_no_judgement(project):
    build = _manifest("build", exit=[ReviewCriterion(type="review", by="reviewer", check="looks good")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project)

    with pytest.raises(gate.MissingJudgementError):
        record_verdict(resolution, project, state.run, None, judgements={})

    assert runs.load_run(project, state.run).last_gate is None


def test_record_verdict_never_lets_a_supplied_judgement_override_a_machine_result(project):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="bad")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project)
    config = _config(commands={"bad": "false"})

    report = record_verdict(resolution, project, state.run, config, judgements={"exit[0]": (True, "trust me")})

    assert report.verdict == "failed"
    assert report.criteria[0].status == "fail"


# ---------------------------------------------------------------------------
# DoD
# ---------------------------------------------------------------------------


def test_gate_attempts_do_not_leak_from_the_last_phase_gate_into_dod(project):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build}, dod=[CommandCriterion(type="command", run="checks")])
    state = runs.start(resolution, "pb", project)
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


def test_dod_pass_closes_the_run(project):
    build = _manifest("build")
    resolution = _resolution("pb", ["build"], {"build": build}, dod=[ManualCriterion(type="manual", check="ship it")])
    state = runs.start(resolution, "pb", project)
    record_verdict(resolution, project, state.run, None, judgements={})

    report = evaluate_report(resolution, project, state.run, None)
    assert report.scope == "dod"

    final = record_verdict(resolution, project, state.run, None, judgements={"dod[0]": (True, "shipped")})

    assert final.verdict == "passed"
    assert final.closed is True
    assert final.result == "done"
    assert final.handoff is None
    assert runs.load_run(project, state.run).status == "closed"


def test_dod_pass_mirrors_the_work_item_to_done(project):
    """`_advance()`'s `config` threading (IC-17) reaches
    `runs.close()`'s `work_items_config` all the way from
    `record_verdict()`'s own `config` argument.
    """
    build = _manifest("build")
    resolution = _resolution(
        "pb",
        ["build"],
        {"build": build},
        dod=[ManualCriterion(type="manual", check="ship it")],
        work_item_mode="optional",
    )
    config = _config()
    item = FilesWorkItemProvider(project).create_item(title="ship it", type="task", priority="medium")
    state = runs.start(resolution, "pb", project, work_item=item.fields.id, work_items_config=config.work_items)
    record_verdict(resolution, project, state.run, config, judgements={})

    record_verdict(resolution, project, state.run, config, judgements={"dod[0]": (True, "shipped")})

    assert FilesWorkItemProvider(project).get_item(item.fields.id).fields.state == "done"


def test_dod_with_multiple_criteria_evaluates_every_one_of_them(project):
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
    state = runs.start(resolution, "pb", project)
    record_verdict(resolution, project, state.run, None, judgements={})

    report = evaluate_report(resolution, project, state.run, None)

    assert report.scope == "dod"
    assert [c.id for c in report.criteria] == ["dod[0]", "dod[1]"]


def test_a_dod_close_that_fails_its_own_preflight_leaves_the_run_file_committed_and_untouched(project):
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
    state = runs.start(resolution, "pb", project, work_item=item.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG)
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


def test_evaluate_reports_closed_as_false_before_any_verdict_is_recorded(project):
    build = _manifest("build")
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.closed is False
    assert report.result is None
    assert report.handoff is None


def test_record_verdict_with_an_end_outcome_closes_the_run_and_reports_it(project):
    triage = _manifest("triage")
    resolution = _resolution("pb", ["triage"], {"triage": triage}, outcomes={"triage": {"reject": "end:rejected"}})
    state = runs.start(resolution, "pb", project)
    flow.record_outcome(resolution, project, state.run, "reject")

    report = record_verdict(resolution, project, state.run, None, judgements={})

    assert report.verdict == "passed"
    assert report.closed is True
    assert report.result == "rejected"
    assert report.handoff is None
    assert runs.load_run(project, state.run).status == "closed"


def test_record_verdict_with_a_handoff_outcome_reports_the_handoff_target(project):
    triage = _manifest("triage")
    resolution = _resolution(
        "pb", ["triage"], {"triage": triage}, outcomes={"triage": {"escalate": "handoff:incident-response"}}
    )
    state = runs.start(resolution, "pb", project)
    flow.record_outcome(resolution, project, state.run, "escalate")

    report = record_verdict(resolution, project, state.run, None, judgements={})

    assert report.closed is True
    assert report.result == "handoff"
    assert report.handoff == "incident-response"


def test_record_verdict_with_a_continuing_outcome_does_not_close_the_run(project):
    triage = _manifest("triage")
    build = _manifest("build")
    resolution = _resolution(
        "pb",
        ["triage", "build"],
        {"triage": triage, "build": build},
        outcomes={"triage": {"bug": "continue"}},
    )
    state = runs.start(resolution, "pb", project)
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


def _open_item(project):
    item = FilesWorkItemProvider(project).create_item(title="follow-up", type="task", priority="medium")
    return item.fields.id


def _fail_three_times(resolution, project, run_id, config):
    for attempt in (1, 2, 3):
        report = record_verdict(resolution, project, run_id, config, judgements={})
        assert report.verdict == "failed"
        assert report.attempt == attempt
    updated = runs.load_run(project, run_id)
    open_decisions = [d for d in updated.decisions if d.state == "open"]
    assert len(open_decisions) == 1
    return open_decisions[0]


def test_three_failures_open_a_decision_then_pass_with_conditions_links_an_item(project):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    done = _manifest("done", exit=[ManualCriterion(type="manual", check="final check")])
    resolution = _resolution("pb", ["build", "done"], {"build": build, "done": done})
    state = runs.start(resolution, "pb", project)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)
    linked = _open_item(project)

    with pytest.raises(gate.GateDecisionPendingError):
        evaluate_report(resolution, project, state.run, config)

    gate.decide(
        resolution,
        project,
        state.run,
        decision.id,
        "pass-with-conditions",
        items=[linked],
        config=config,
    )

    updated = runs.load_run(project, state.run)
    assert updated.phase == "done"
    assert updated.gate_attempts == 0
    assert updated.last_gate.verdict == "passed_with_conditions"
    assert (updated.last_gate.phase, updated.last_gate.iteration) == ("build", 0)
    assert updated.deferred_items == [linked]


def test_pass_with_conditions_records_every_linked_item_in_order(project):
    first, second = _open_item(project), _open_item(project)
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    gate.decide(
        resolution,
        project,
        state.run,
        decision.id,
        "pass-with-conditions",
        items=[second, first],
        config=config,
    )

    assert runs.load_run(project, state.run).deferred_items == [second, first]


def test_pass_with_conditions_links_an_existing_open_item_without_modifying_it(project):
    provider = FilesWorkItemProvider(project)
    existing = provider.create_item(title="already tracked", type="bug", priority="high", state="open")

    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    gate.decide(
        resolution,
        project,
        state.run,
        decision.id,
        "pass-with-conditions",
        items=[existing.fields.id],
        config=config,
    )

    updated = runs.load_run(project, state.run)
    assert updated.deferred_items == [existing.fields.id]
    unchanged = provider.get_item(existing.fields.id)
    assert unchanged == existing  # decide() never reparents/re-sources a linked item


def test_pass_with_conditions_at_dod_scope_closes_a_run_with_no_work_item(project):
    """Regression (fix pass #2 follow-up, found by the full-suite run
    after item 1): `decide()`'s pass-with-conditions resolves a
    provider unconditionally (for --item, regardless of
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
    resolution = _resolution("pb", ["build"], {"build": build}, dod=[CommandCriterion(type="command", run="checks")])
    state = runs.start(resolution, "pb", project)
    config_fail = _config(commands={"checks": "false"})
    record_verdict(resolution, project, state.run, config_fail, judgements={})
    decision = _fail_three_times(resolution, project, state.run, config_fail)
    assert decision.kind == "dod-gate"

    gate.decide(
        resolution,
        project,
        state.run,
        decision.id,
        "pass-with-conditions",
        items=[_open_item(project)],
        config=config_fail,
    )

    assert runs.load_run(project, state.run).status == "closed"


def test_pass_with_conditions_at_dod_scope_marks_the_runs_epic_done(project):
    build = _manifest("build")
    resolution = _resolution(
        "pb",
        ["build"],
        {"build": build},
        dod=[CommandCriterion(type="command", run="checks")],
        work_item_mode="optional",
    )
    config = _config(commands={"checks": "false"})
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    state = runs.start(resolution, "pb", project, work_item=epic.fields.id, work_items_config=config.work_items)
    record_verdict(resolution, project, state.run, config, judgements={})
    decision = _fail_three_times(resolution, project, state.run, config)
    linked = _open_item(project)

    gate.decide(resolution, project, state.run, decision.id, "pass-with-conditions", items=[linked], config=config)

    assert runs.load_run(project, state.run).status == "closed"
    assert provider.get_item(epic.fields.id).fields.state == "done"
    assert provider.get_item(linked).fields.state == "open"


def test_pass_with_conditions_at_dod_scope_does_not_health_check_the_provider_twice(project, monkeypatch):
    """Regression (IC-17 fix pass #2, item 1): `decide()` already
    resolves+health-checks the provider once (`provider = _workitems_provider(...)`)
    before creating/linking any item; `_advance()`'s DoD-scope branch
    used to ignore that and let `runs.close()` health-check it *again*
    from scratch. Count `health_check()` calls to prove there is now
    only one.
    """
    build = _manifest("build")
    resolution = _resolution(
        "pb",
        ["build"],
        {"build": build},
        work_item_mode="optional",
        dod=[CommandCriterion(type="command", run="checks")],
    )
    item = FilesWorkItemProvider(project).create_item(title="t", type="task", priority="medium")
    state = runs.start(resolution, "pb", project, work_item=item.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG)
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
        resolution,
        project,
        state.run,
        decision.id,
        "pass-with-conditions",
        items=[_open_item(project)],
        config=config_fail,
    )

    assert len(calls) == 1


@pytest.mark.parametrize(
    "failure",
    [gitops.GitError("simulated git-hook rejection"), OSError("simulated full disk"), runs.RunFileError("simulated")],
    ids=["git-error", "os-error", "engine-error"],
)
def test_pass_with_conditions_at_dod_scope_names_the_linked_items_when_the_close_itself_fails(
    project, monkeypatch, failure
):
    """A DoD-scope pass-with-conditions commits its own "gate-decision"
    boundary (decision decided, linked items recorded) *before* `_advance()`
    attempts to actually close the run. If that close then fails (a hook
    rejection, a full disk), the run is left open with the decision already
    "decided". The error must name the linked item(s) and say how to recover.
    """
    build = _manifest("build")
    resolution = _resolution(
        "pb",
        ["build"],
        {"build": build},
        work_item_mode="optional",
        dod=[CommandCriterion(type="command", run="checks")],
    )
    item = FilesWorkItemProvider(project).create_item(title="t", type="task", priority="medium")
    state = runs.start(resolution, "pb", project, work_item=item.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG)
    config_fail = _config(commands={"checks": "false"})
    record_verdict(resolution, project, state.run, config_fail, judgements={})
    decision = _fail_three_times(resolution, project, state.run, config_fail)

    real_commit_only = gitops.commit_only

    def _boom(repo_root, path, message):
        if " close" in message.splitlines()[0]:
            raise failure
        return real_commit_only(repo_root, path, message)

    with monkeypatch.context() as patched:
        patched.setattr(runs.gitops, "commit_only", _boom)
        with pytest.raises(gate.PassWithConditionsRunNotClosedError) as excinfo:
            gate.decide(
                resolution,
                project,
                state.run,
                decision.id,
                "pass-with-conditions",
                items=[_open_item(project)],
                config=config_fail,
            )

    updated = runs.load_run(project, state.run)
    assert updated.status == "open"
    assert next(d for d in updated.decisions if d.id == decision.id).state == "decided"
    assert len(updated.deferred_items) == 1
    created_id = updated.deferred_items[0]
    assert created_id in str(excinfo.value)
    assert "--item" in str(excinfo.value)

    # Recover: fix the underlying problem
    # and the DoD criterion for real, then retry with an ordinary
    # gate call -- never another pass-with-conditions for this decision.
    config_pass = _config(commands={"checks": "true"})
    report = record_verdict(resolution, project, state.run, config_pass, judgements={})

    assert report.closed is True
    assert runs.load_run(project, state.run).status == "closed"
    assert FilesWorkItemProvider(project).get_item(created_id).fields.state == "open"


def test_pass_with_conditions_rejects_a_linked_item_that_is_not_open(project):
    provider = FilesWorkItemProvider(project)
    finished = provider.create_item(title="already finished", type="bug", priority="high", state="done")

    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    with pytest.raises(gate.LinkedWorkItemNotOpenError, match="open/ready/in-progress/resolved"):
        gate.decide(
            resolution,
            project,
            state.run,
            decision.id,
            "pass-with-conditions",
            items=[finished.fields.id],
            config=config,
        )

    updated = runs.load_run(project, state.run)
    assert next(d for d in updated.decisions if d.id == decision.id).state == "open"
    assert updated.deferred_items == []


def test_pass_with_conditions_rejects_an_unknown_linked_item(project):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    with pytest.raises(workitems.WorkItemNotFoundError):
        gate.decide(
            resolution,
            project,
            state.run,
            decision.id,
            "pass-with-conditions",
            items=["wi-doesnotexist"],
            config=config,
        )

    updated = runs.load_run(project, state.run)
    assert next(d for d in updated.decisions if d.id == decision.id).state == "open"


def test_pass_with_conditions_without_a_work_items_config_leaves_the_decision_open(project):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    with pytest.raises(gate.WorkItemsUnavailableError):
        gate.decide(
            resolution,
            project,
            state.run,
            decision.id,
            "pass-with-conditions",
            items=[_open_item(project)],
            config=None,
        )

    updated = runs.load_run(project, state.run)
    assert next(d for d in updated.decisions if d.id == decision.id).state == "open"
    assert updated.deferred_items == []


def test_pass_with_conditions_requires_at_least_one_item(project):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    with pytest.raises(gate.PassWithConditionsRequiresConditionsError):
        gate.decide(resolution, project, state.run, decision.id, "pass-with-conditions", config=config)

    updated = runs.load_run(project, state.run)
    assert next(d for d in updated.decisions if d.id == decision.id).state == "open"


def test_pass_with_conditions_on_a_phase_with_an_ending_outcome_is_rejected(project):
    """`pass-with-conditions` links work items and then proceeds
    exactly like an ordinary pass (see decide()'s docstring) -- but
    for a phase whose recorded outcome targets `end:.../handoff:...`,
    "proceeds like an ordinary pass" means `flow.gate_passed()` closes
    the run in the very same call (IC-47). Reject this combination up
    front, before anything is written.
    """
    triage = _manifest("triage", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["triage"], {"triage": triage}, outcomes={"triage": {"reject": "end:rejected"}})
    state = runs.start(resolution, "pb", project)
    flow.record_outcome(resolution, project, state.run, "reject")
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)
    before = runs.load_run(project, state.run)

    with pytest.raises(gate.PassWithConditionsClosesTheRunError):
        gate.decide(
            resolution,
            project,
            state.run,
            decision.id,
            "pass-with-conditions",
            items=[_open_item(project)],
            config=config,
        )

    # Nothing was written: the decision is still open and the run is still open.
    after = runs.load_run(project, state.run)
    assert after == before


def test_retry_resets_attempts_and_stays_in_the_phase(project):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project)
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


def test_abort_closes_the_run(project):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project)
    config = _config(commands={"checks": "false"})

    for _ in (1, 2, 3):
        record_verdict(resolution, project, state.run, config, judgements={})

    updated = runs.load_run(project, state.run)
    decision = next(d for d in updated.decisions if d.state == "open")

    gate.decide(resolution, project, state.run, decision.id, "abort")

    assert runs.load_run(project, state.run).status == "closed"


def test_abort_mirrors_the_work_item_back_to_open(project):
    """`decide()`'s `config` threading (IC-17) reaches
    `runs.close()`'s `work_items_config` for the `abort` branch too.
    """
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build}, work_item_mode="optional")
    config = _config(commands={"checks": "false"})
    item = FilesWorkItemProvider(project).create_item(title="in flight", type="task", priority="medium")
    state = runs.start(resolution, "pb", project, work_item=item.fields.id, work_items_config=config.work_items)

    for _ in (1, 2, 3):
        record_verdict(resolution, project, state.run, config, judgements={})

    updated = runs.load_run(project, state.run)
    decision = next(d for d in updated.decisions if d.state == "open")

    gate.decide(resolution, project, state.run, decision.id, "abort", config=config)

    assert FilesWorkItemProvider(project).get_item(item.fields.id).fields.state == "open"


def test_decide_gate_retry_returns_a_decide_outcome_wrapping_the_updated_run_state(project):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    config = _config(commands={"checks": "false"})
    state = runs.start(resolution, "pb", project)
    decision = _fail_three_times(resolution, project, state.run, config)

    outcome = gate.decide(resolution, project, state.run, decision.id, "retry")

    assert outcome.run_state.gate_attempts == 0


def test_abort_leaves_the_decision_open_and_the_run_untouched_when_the_mirror_preflight_fails(project):
    """`abort` writes nothing before `runs.close()`, which resolves and
    health-checks the mirror provider first. A provider failure therefore
    leaves the decision `open`, ready for the same `abort` call to be
    retried once the tracker is fixed.
    """
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build}, work_item_mode="optional")
    config = _config(commands={"checks": "false"})
    item = FilesWorkItemProvider(project).create_item(title="in flight", type="task", priority="medium")
    state = runs.start(resolution, "pb", project, work_item=item.fields.id, work_items_config=config.work_items)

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

    state_tagged = runs.start(resolution_tagged, "pb", project)
    report_tagged = evaluate_report(resolution_tagged, project, state_tagged.run, config)
    assert any(c.id.startswith("regulatory:gdpr[") for c in report_tagged.criteria)

    state_untagged = runs.start(resolution_untagged, "pb2", project)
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
    state = runs.start(resolution, "pb", project)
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
    state = runs.start(resolution, "pb", project)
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
    state = runs.start(resolution, "pb", project)
    config = _config(regulatory=["gdpr"])

    report = evaluate_report(resolution, project, state.run, config)

    result = next(c for c in report.criteria if c.id.startswith("regulatory:gdpr["))
    assert result.status == "error"


def test_unknown_regulatory_pack_name_is_an_error(project, ccpr_root):
    source = Source("ccpr", "ccpr", ccpr_root)
    manifest = _manifest("build", tags=["data-handling"])
    resolution = _resolution("pb", ["build"], {"build": manifest}, source=source)
    state = runs.start(resolution, "pb", project)
    config = _config(regulatory=["does-not-exist"])

    with pytest.raises(gate.UnknownRegulatoryPackError):
        evaluate_report(resolution, project, state.run, config)


# ---------------------------------------------------------------------------
# project regulatory packs (.ccpr-custom/regulatory/)
# ---------------------------------------------------------------------------


def _pack_text(pack_id, *, by=None, tags="data-handling"):
    criterion = "type: manual\n      check: the audit trail is complete\n"
    if by is not None:
        criterion = f"type: review\n      by: {by}\n      check: the audit trail is complete\n"
    return f"---\nid: {pack_id}\ntitle: Pack\ncriteria:\n  - tags: [{tags}]\n    criterion:\n      {criterion}---\n# Pack\n"


def _write_project_pack(project, name, text):
    path = project / ".ccpr-custom" / "regulatory" / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def _project_pack_gate(project, pack_names, *, shipped_root=None, team=None):
    shipped = Source("ccpr", "ccpr", shipped_root or paths.data_root())
    local = Source(".ccpr-custom", "local", project / ".ccpr-custom")
    manifest = _manifest("build", tags=["data-handling"], team=team)
    resolution = _resolution("pb", ["build"], {"build": manifest}, source=shipped)
    resolution.sources.append(local)
    state = runs.start(resolution, "pb", project)
    return resolution, state, _config(regulatory=pack_names)


def _evaluate_project_packs(project, pack_names, **kwargs):
    resolution, state, config = _project_pack_gate(project, pack_names, **kwargs)
    return evaluate_report(resolution, project, state.run, config)


def test_project_regulatory_pack_criteria_are_applied_at_a_matching_phase_gate(project):
    _write_project_pack(project, "nis2", _pack_text("nis2"))

    report = _evaluate_project_packs(project, ["nis2"])

    assert [c.id for c in report.criteria if c.id.startswith("regulatory:")] == ["regulatory:nis2[0]"]


def test_project_pack_with_a_shipped_pack_id_is_refused_naming_both_files(project):
    path = _write_project_pack(project, "gdpr", _pack_text("gdpr"))
    shipped = paths.data_root() / "regulatory" / "gdpr.md"

    with pytest.raises(gate.UnknownRegulatoryPackError) as excinfo:
        _evaluate_project_packs(project, ["gdpr"])

    assert str(path) in str(excinfo.value)
    assert str(shipped) in str(excinfo.value)
    assert "rename" in str(excinfo.value)


def test_project_pack_with_an_unknown_judge_is_refused_with_the_file_path(project):
    path = _write_project_pack(project, "nis2", _pack_text("nis2", by="auditor-of-nis2"))

    with pytest.raises(gate.UnknownRegulatoryPackError) as excinfo:
        _evaluate_project_packs(project, ["nis2"])

    assert str(path) in str(excinfo.value)
    assert "auditor-of-nis2" in str(excinfo.value)


def test_project_pack_with_a_shipped_judge_is_accepted(project):
    _write_project_pack(project, "nis2", _pack_text("nis2", by="security-master"))

    report = _evaluate_project_packs(project, ["nis2"])

    assert any(c.id == "regulatory:nis2[0]" for c in report.criteria)


def test_project_pack_whose_id_differs_from_its_file_name_is_refused_with_the_file_path(project):
    path = _write_project_pack(project, "nis2", _pack_text("gobd"))

    with pytest.raises(gate.UnknownRegulatoryPackError) as excinfo:
        _evaluate_project_packs(project, ["nis2"])

    assert str(path) in str(excinfo.value)
    assert "'gobd'" in str(excinfo.value)


def test_project_pack_with_a_schema_error_is_refused_with_the_file_path(project):
    path = _write_project_pack(project, "nis2", "---\nid: nis2\ntitle: Pack\n---\n# Pack\n")

    with pytest.raises(gate.UnknownRegulatoryPackError) as excinfo:
        _evaluate_project_packs(project, ["nis2"])

    assert str(path) in str(excinfo.value)
    assert "criteria" in str(excinfo.value)


def test_project_pack_name_with_a_traversal_segment_is_refused(project):
    outside = project / ".ccpr-custom" / "outside.md"
    (outside.parent / "regulatory").mkdir(parents=True)
    outside.write_text(_pack_text("../outside"))

    with pytest.raises(gate.UnknownRegulatoryPackError) as excinfo:
        _evaluate_project_packs(project, ["../outside"])

    assert str(outside) not in str(excinfo.value), str(excinfo.value)


def test_project_pack_that_is_a_symlink_is_refused(project, tmp_path):
    target = tmp_path / "elsewhere.md"
    target.write_text(_pack_text("nis2"))
    link = project / ".ccpr-custom" / "regulatory" / "nis2.md"
    link.parent.mkdir(parents=True)
    link.symlink_to(target)

    with pytest.raises(gate.UnknownRegulatoryPackError) as excinfo:
        _evaluate_project_packs(project, ["nis2"])

    assert str(link) in str(excinfo.value)


def test_unknown_pack_name_message_names_both_searched_locations(project):
    with pytest.raises(gate.UnknownRegulatoryPackError) as excinfo:
        _evaluate_project_packs(project, ["nis2"])

    assert str(paths.data_root() / "regulatory" / "nis2.md") in str(excinfo.value)
    assert str(project / ".ccpr-custom" / "regulatory" / "nis2.md") in str(excinfo.value)


def test_project_review_judge_in_the_effective_team_is_an_error(project):
    _write_project_pack(project, "nis2", _pack_text("nis2", by="security-master"))

    report = _evaluate_project_packs(project, ["nis2"], team=["security-master", "senior-developer"])

    result = next(c for c in report.criteria if c.id == "regulatory:nis2[0]")
    assert result.status == "error"


def test_shipped_pack_whose_id_differs_from_its_file_name_is_refused(project, ccpr_root):
    (ccpr_root / "regulatory").mkdir()
    path = ccpr_root / "regulatory" / "gdpr.md"
    path.write_text(_pack_text("other"))

    with pytest.raises(gate.UnknownRegulatoryPackError) as excinfo:
        _evaluate_project_packs(project, ["gdpr"], shipped_root=ccpr_root)

    assert str(path) in str(excinfo.value)
    assert "'other'" in str(excinfo.value)


# ---------------------------------------------------------------------------
# read-only phases
# ---------------------------------------------------------------------------


def test_read_only_phase_gate_fails_on_a_change_outside_ccpr_state(project):
    ro = _manifest("review", read_only=True)
    resolution = _resolution("pb", ["review"], {"review": ro})
    state = runs.start(resolution, "pb", project)

    (project / "orchestrator-edit.md").write_text("oops\n")

    report = evaluate_report(resolution, project, state.run, None)
    result = next(c for c in report.criteria if c.id == "read-only")
    assert result.status == "fail"


def test_read_only_phase_gate_failure_names_the_changed_file(project):
    ro = _manifest("review", read_only=True)
    resolution = _resolution("pb", ["review"], {"review": ro})
    state = runs.start(resolution, "pb", project)

    (project / "orchestrator-edit.md").write_text("oops\n")

    report = evaluate_report(resolution, project, state.run, None)
    result = next(c for c in report.criteria if c.id == "read-only")
    assert "orchestrator-edit.md" in result.detail


def test_read_only_phase_gate_passes_on_a_change_inside_ccpr_state(project):
    ro = _manifest("review", read_only=True)
    resolution = _resolution("pb", ["review"], {"review": ro})
    state = runs.start(resolution, "pb", project)

    incoming = project / ".ccpr-state" / "inbox" / "incoming"
    incoming.mkdir(parents=True, exist_ok=True)
    (incoming / "finding.md").write_text("---\nkind: bug\n---\n")

    report = evaluate_report(resolution, project, state.run, None)
    result = next(c for c in report.criteria if c.id == "read-only")
    assert result.status == "pass"


def test_non_read_only_phase_has_no_read_only_criterion(project):
    manifest = _manifest("review", read_only=False)
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, None)

    assert not any(c.id == "read-only" for c in report.criteria)


def test_read_only_phase_gate_errors_when_no_baseline_is_recorded(project):
    """`_evaluate_read_only()`'s guard (`baseline is None or baseline.phase
    != run_state.phase`) has never been exercised: every existing
    read-only test relies on `start()`'s own baseline computation, which
    always leaves a baseline for the current phase. Force the "no
    baseline recorded" branch directly.
    """
    ro = _manifest("review", read_only=True)
    resolution = _resolution("pb", ["review"], {"review": ro})
    state = runs.start(resolution, "pb", project)
    runs.update(project, state.run, "test", read_only_baseline=None)

    report = evaluate_report(resolution, project, state.run, None)

    result = next(c for c in report.criteria if c.id == "read-only")
    assert result.status == "error"
    assert "no read-only baseline" in result.detail


def test_read_only_phase_gate_errors_when_the_baseline_is_for_a_different_phase(project):
    ro = _manifest("review", read_only=True)
    resolution = _resolution("pb", ["review"], {"review": ro})
    state = runs.start(resolution, "pb", project)
    stale = dataclasses.replace(state.read_only_baseline, phase="some-other-phase")
    runs.update(project, state.run, "test", read_only_baseline=stale)

    report = evaluate_report(resolution, project, state.run, None)

    result = next(c for c in report.criteria if c.id == "read-only")
    assert result.status == "error"
    assert "no read-only baseline" in result.detail


def test_gate_evaluate_rejects_a_run_file_with_a_pre_ic_75_read_only_baseline_shape(project):
    """A run file predating IC-75 can still carry the old `head`/
    `status_hash` baseline shape on disk (no migration shim, pre-1.0).
    `gate.evaluate()` must never report the read-only criterion as
    `pass` (or even reach a criterion result at all) for it -- it
    fails to even load the run, the same clean `RunFileError` every
    other schema-invalid run file produces.
    """
    ro = _manifest("review", read_only=True)
    resolution = _resolution("pb", ["review"], {"review": ro})
    state = runs.start(resolution, "pb", project)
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


def test_decide_gate_with_no_decisions_at_all_raises_gate_error_not_stopiteration(project):
    """`decide()` looks up the decision via `next((...), None)` and
    raises `GateError` when it's `None` -- without the `None` default,
    an empty/non-matching decisions list would instead let a bare
    `StopIteration` escape.
    """
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project)

    with pytest.raises(gate.GateError):
        gate.decide(resolution, project, state.run, "no-such-decision", "retry")


def test_decide_gate_with_a_different_open_decision_raises_gate_error(project):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project)
    config = _config(commands={"checks": "false"})
    for _ in (1, 2, 3):
        record_verdict(resolution, project, state.run, config, judgements={})
    updated = runs.load_run(project, state.run)
    open_decision = next(d for d in updated.decisions if d.state == "open")

    with pytest.raises(gate.GateError):
        gate.decide(resolution, project, state.run, "not-" + open_decision.id, "retry")


def test_decide_gate_only_updates_the_targeted_decision_leaves_other_decisions_untouched(project):
    """`new_decisions = [decided if d.id == decision_id else d for d in
    run_state.decisions]` must only replace the one decision matching
    `decision_id` -- every existing test only ever has a single decision
    on a run, so a `replace-predicate always true` mutant would go
    unnoticed.
    """
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project)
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


def test_pass_with_conditions_tolerates_a_recorded_outcome_when_the_phase_has_no_outcomes_map(project):
    """`decide()`'s `entry is not None and entry.outcomes and
    run_state.outcome is not None` guard must short-circuit on
    `entry.outcomes` before ever indexing `entry.outcomes[run_state.outcome]`.
    A phase can have a `run_state.outcome` set from before the recipe
    was revised to drop its `outcomes:` map entirely -- this must still
    proceed like an ordinary pass, not crash.
    """
    triage = _manifest("triage", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["triage"], {"triage": triage})  # no outcomes declared
    state = runs.start(resolution, "pb", project)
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
        items=[_open_item(project)],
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
    state = runs.start(resolution, "pb", project)
    config = _config(regulatory=["gdpr"])

    with pytest.raises(gate.UnknownRegulatoryPackError):
        evaluate_report(resolution, project, state.run, config)


# ---------------------------------------------------------------------------
# artifact criterion: fresh_head edge cases (non-mapping frontmatter,
# blank reviewed_head), and the exact-size-cap boundary
# ---------------------------------------------------------------------------


def test_evaluate_artifact_criterion_fresh_head_fails_cleanly_when_frontmatter_is_not_a_mapping(project):
    """`reviewed_head = data.get("reviewed_head") if isinstance(data, dict)
    else None` must not call `.get()` on frontmatter that parsed to a
    non-mapping YAML value (e.g. a bare list) -- must degrade to the
    "missing reviewed_head" message, not crash with AttributeError.
    """
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="docs/REVIEW.md", fresh_head=True)])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)
    (project / "docs").mkdir()
    (project / "docs" / "REVIEW.md").write_text("---\n- a\n- b\n---\nNo mapping here.\n")

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "fail"
    assert "requires a 'reviewed_head' field" in report.criteria[0].detail


def test_evaluate_artifact_criterion_fresh_head_fails_on_an_empty_reviewed_head_value(project):
    """`not isinstance(reviewed_head, str) or not reviewed_head` must
    still catch a `reviewed_head: ""` value (a `str`, but blank) -- an
    AND swap here would fall through to the SHA-format check instead
    and report a different, less accurate message.
    """
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="docs/REVIEW.md", fresh_head=True)])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)
    _write_report(project, "docs/REVIEW.md", reviewed_head='""')

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "fail"
    assert "requires a 'reviewed_head' field" in report.criteria[0].detail


def test_evaluate_artifact_criterion_accepts_a_file_at_exactly_the_size_cap(project):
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
    manifest = _manifest("review", exit=[ArtifactCriterion(type="artifact", path="docs/EXACT.md", sections=["Body"])])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0].status == "pass"


def test_record_verdict_fails_when_a_criterion_errors_not_just_when_it_fails(project):
    """`_compute_verdict()`'s `any(c.status in ("fail", "error") ...)`
    must treat an `"error"`-status criterion as a failed verdict too --
    every existing verdict test only ever drives `"failed"` via a
    `"fail"`-status criterion (a failing command), never via `"error"`
    (an unresolvable command name).
    """
    build = _manifest("build", exit=[CommandCriterion(type="command", run="unregistered")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project)

    report = record_verdict(resolution, project, state.run, _config(commands={"other": "true"}), judgements={})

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


def test_evaluate_artifact_criterion_reports_the_full_criterion_result(project):
    (project / "docs").mkdir()
    (project / "docs" / "SECURITY.md").write_text("# Auth\n\nDetails.\n")
    manifest = _manifest(
        "review", exit=[ArtifactCriterion(type="artifact", path="docs/SECURITY.md", sections=["Auth"])]
    )
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0] == gate.CriterionResult(
        "exit[0]", "artifact", "pass", detail="docs/SECURITY.md: all sections present"
    )


def test_evaluate_command_criterion_reports_the_full_criterion_result(project):
    manifest = _manifest("build", exit=[CommandCriterion(type="command", run="ok")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, _config(commands={"ok": "true"}))

    log = gitops.common_dir(project) / "ccpr" / "gate" / state.run / "exit_0_.log"
    assert report.criteria[0] == gate.CriterionResult(
        "exit[0]", "command", "pass", detail=f"exit 0\nfull output: {log}"
    )


def test_evaluate_review_criterion_reports_the_full_criterion_result(project):
    manifest = _manifest("build", exit=[ReviewCriterion(type="review", by="reviewer", check="looks good")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0] == gate.CriterionResult(
        "exit[0]", "review", "pending", detail="looks good", judge="reviewer"
    )


def test_evaluate_manual_criterion_reports_the_full_criterion_result(project):
    manifest = _manifest("build", gate_by="qa", exit=[ManualCriterion(type="manual", check="human ok")])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, None)

    assert report.criteria[0] == gate.CriterionResult("exit[0]", "manual", "pending", detail="human ok", judge="qa")


def test_evaluate_read_only_criterion_reports_the_full_criterion_result(project):
    ro = _manifest("review", read_only=True)
    resolution = _resolution("pb", ["review"], {"review": ro})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, None)

    result = next(c for c in report.criteria if c.id == "read-only")
    assert result == gate.CriterionResult("read-only", "read-only", "pass", detail="unchanged since the phase began")


# ---------------------------------------------------------------------------
# workitems criterion
# ---------------------------------------------------------------------------


def test_evaluate_workitems_milestone_exists_passes_when_a_milestone_exists(project):
    FilesWorkItemProvider(project).create_milestone("release-1")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-exists")])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "pass"
    assert report.criteria[0].type == "workitems"


def test_evaluate_workitems_epic_done_passes_when_the_epic_has_no_open_items(project):
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    provider.create_item(title="Done story", type="story", priority="medium", parent=epic.fields.id, state="done")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(resolution, "pb", project, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "pass"


def test_evaluate_workitems_epic_done_fails_while_an_item_is_resolved_but_not_accepted(project):
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    provider.create_item(title="Built story", type="story", priority="medium", parent=epic.fields.id, state="resolved")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(resolution, "pb", project, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"


def test_evaluate_workitems_epic_done_passes_when_the_epic_has_no_items(project):
    # Unlike epic-planned (PO decision: an epic with nothing in it has
    # nothing "planned" yet, so that check fails), epic-done's question
    # -- "is anything still open?" -- is vacuously true of an empty
    # epic, so it keeps passing.
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(resolution, "pb", project, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "pass"


def test_evaluate_workitems_epic_done_fails_and_names_the_open_items(project):
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    story = provider.create_item(title="Fix bug", type="story", priority="medium", parent=epic.fields.id)
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(resolution, "pb", project, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert story.fields.id in report.criteria[0].detail
    assert "Fix bug" in report.criteria[0].detail


def test_evaluate_workitems_epic_done_fails_when_the_run_has_no_work_item(project):
    # runs.start() itself now refuses a run with no work item when its
    # own resolution already declares an epic-done criterion (IC-17
    # fix pass, M4) -- start under an *older* resolution that doesn't
    # have the criterion yet, exercising the scenario the fallback
    # below still guards: a recipe revised after the run started to
    # add the criterion, on a run that predates it.
    resolution_before = _resolution("pb", ["review"], {"review": _manifest("review")}, work_item_mode="optional")
    state = runs.start(resolution_before, "pb", project)

    manifest_after = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution_after = _resolution("pb", ["review"], {"review": manifest_after}, work_item_mode="optional")

    report = evaluate_report(resolution_after, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert "no work item" in report.criteria[0].detail


def test_evaluate_workitems_epic_done_fails_when_the_work_item_is_not_an_epic(project):
    # runs.start() itself now refuses a non-epic work item when its own
    # resolution already declares an epic-done criterion (IC-17 fix
    # pass #2, item 4) -- start under an *older* resolution that
    # doesn't have the criterion yet, exercising the scenario the
    # fallback below still guards: a recipe revised after the run
    # started to add the criterion, on a run that predates it.
    provider = FilesWorkItemProvider(project)
    story = provider.create_item(title="Not an epic", type="story", priority="medium")
    resolution_before = _resolution("pb", ["review"], {"review": _manifest("review")}, work_item_mode="optional")
    state = runs.start(
        resolution_before,
        "pb",
        project,
        work_item=story.fields.id,
        work_items_config=FILES_WORK_ITEMS_CONFIG,
    )

    manifest_after = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution_after = _resolution("pb", ["review"], {"review": manifest_after}, work_item_mode="optional")

    report = evaluate_report(resolution_after, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert "not an epic" in report.criteria[0].detail


def test_evaluate_workitems_epic_done_fails_when_the_work_item_no_longer_exists(project):
    # runs.start() itself now validates the work item exists (S1), so a
    # run can no longer be *started* against an unknown id -- this
    # simulates the item disappearing from the tracker after the run
    # already started (a hand-edit/deletion), which is the only way
    # _resolve_epic()'s own "not found" fail path is still reachable.
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(resolution, "pb", project, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG)
    (project / ".ccpr-state" / "workitems" / f"{epic.fields.id}.md").unlink()

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert epic.fields.id in report.criteria[0].detail


def test_evaluate_workitems_epic_done_ignores_items_moved_to_another_epic(project):
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    other_epic = provider.create_item(title="Other epic", type="epic", priority="high")
    provider.create_item(title="Moved away", type="story", priority="medium", parent=other_epic.fields.id)
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(resolution, "pb", project, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "pass"


def test_evaluate_workitems_epic_done_ignores_an_item_whose_parent_was_cleared(project):
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    child = provider.create_item(title="Detached later", type="story", priority="medium", parent=epic.fields.id)
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(resolution, "pb", project, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG)
    assert evaluate_report(resolution, project, state.run, _config()).criteria[0].status == "fail"

    provider.update_item(child.fields.id, parent=None)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "pass"


def test_evaluate_workitems_epic_planned_passes_when_every_item_has_a_milestone(project):
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    provider.create_item(title="Story", type="story", priority="medium", parent=epic.fields.id, milestone="release-1")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-planned")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(resolution, "pb", project, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "pass"


def test_evaluate_workitems_epic_planned_fails_when_the_epic_has_no_items(project):
    # PO decision: an epic with zero children hasn't had any planning
    # done on it at all -- that's a distinct, more suspicious situation
    # than "every child already has a milestone", so it fails instead
    # of vacuously passing (unlike epic-done, see the mirror test above).
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-planned")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(resolution, "pb", project, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert "nothing planned" in report.criteria[0].detail


def test_evaluate_workitems_epic_planned_ignores_wont_do_children(project):
    # PO decision: a `wont-do` child needs no milestone (there is
    # nothing left to plan for it) -- but a `done` child still does,
    # since it *was* planned and executed, just already finished.
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    provider.create_item(title="Cancelled", type="story", priority="medium", parent=epic.fields.id, state="wont-do")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-planned")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(resolution, "pb", project, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "pass"


def test_evaluate_workitems_epic_planned_still_requires_a_milestone_on_a_done_child(project):
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    done = provider.create_item(
        title="Finished, unplanned", type="story", priority="medium", parent=epic.fields.id, state="done"
    )
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-planned")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(resolution, "pb", project, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert done.fields.id in report.criteria[0].detail


def test_evaluate_workitems_epic_planned_fails_and_names_the_unplanned_items(project):
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    story = provider.create_item(title="No milestone yet", type="story", priority="medium", parent=epic.fields.id)
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-planned")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(resolution, "pb", project, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert story.fields.id in report.criteria[0].detail
    assert "No milestone yet" in report.criteria[0].detail


def test_evaluate_workitems_milestone_done_fails_when_the_run_has_no_milestone(project):
    # Same rationale as the epic-done test above (IC-17 fix pass, M4):
    # start under a resolution without the criterion yet, then evaluate
    # under one that has since added it.
    resolution_before = _resolution("pb", ["review"], {"review": _manifest("review")})
    state = runs.start(resolution_before, "pb", project)

    manifest_after = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-done")])
    resolution_after = _resolution("pb", ["review"], {"review": manifest_after})

    report = evaluate_report(resolution_after, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert "no milestone" in report.criteria[0].detail


def test_evaluate_workitems_milestone_done_fails_when_the_milestone_no_longer_exists(project):
    # runs.start() itself now validates the milestone exists (S1), so a
    # run can no longer be *started* against an unknown one -- mirrors
    # the epic-done "no longer exists" test above by having it
    # disappear from the tracker after the run already started.
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, milestone_mode="optional")
    state = runs.start(resolution, "pb", project, milestone="release-1", work_items_config=FILES_WORK_ITEMS_CONFIG)
    (project / ".ccpr-state" / "milestones.yml").write_text("milestones: []\n", encoding="utf-8")

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert "release-1" in report.criteria[0].detail


def test_evaluate_workitems_milestone_done_passes_when_no_open_item_has_the_milestone(project):
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    provider.create_item(title="Done story", type="story", priority="medium", milestone="release-1", state="done")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, milestone_mode="optional")
    state = runs.start(resolution, "pb", project, milestone="release-1", work_items_config=FILES_WORK_ITEMS_CONFIG)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "pass"


def test_evaluate_workitems_milestone_done_passes_when_the_only_other_item_is_wont_do(project):
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    provider.create_item(title="Dropped", type="story", priority="medium", milestone="release-1", state="wont-do")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, milestone_mode="optional")
    state = runs.start(resolution, "pb", project, milestone="release-1", work_items_config=FILES_WORK_ITEMS_CONFIG)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "pass"


def test_evaluate_workitems_milestone_done_fails_while_an_item_is_resolved_but_not_accepted(project):
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    provider.create_item(title="Built story", type="story", priority="medium", milestone="release-1", state="resolved")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, milestone_mode="optional")
    state = runs.start(resolution, "pb", project, milestone="release-1", work_items_config=FILES_WORK_ITEMS_CONFIG)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"


def test_evaluate_workitems_milestone_done_fails_and_names_the_open_items(project):
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    story = provider.create_item(title="Still open", type="story", priority="medium", milestone="release-1")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, milestone_mode="optional")
    state = runs.start(resolution, "pb", project, milestone="release-1", work_items_config=FILES_WORK_ITEMS_CONFIG)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert story.fields.id in report.criteria[0].detail
    assert "Still open" in report.criteria[0].detail


def test_evaluate_workitems_milestone_done_excludes_the_runs_own_work_item_at_dod_scope(project):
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
        "pb",
        ["build"],
        {"build": build},
        work_item_mode="optional",
        milestone_mode="optional",
        dod=[WorkItemsCriterion(type="workitems", check="milestone-done")],
    )
    item = provider.create_item(title="This run's own item", type="task", priority="medium", milestone="release-1")
    state = runs.start(
        resolution,
        "pb",
        project,
        work_item=item.fields.id,
        milestone="release-1",
        work_items_config=FILES_WORK_ITEMS_CONFIG,
    )
    assert provider.get_item(item.fields.id).fields.state == "in-progress"
    record_verdict(resolution, project, state.run, _config(), judgements={})  # trivially passes "build"

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.scope == "dod"
    assert report.criteria[0].status == "pass"


def test_evaluate_workitems_milestone_done_at_dod_scope_still_fails_for_a_different_open_item(project):
    """The exclusion is scoped to the run's *own* work item only -- a
    different item still open under the same milestone must still fail
    the criterion.
    """
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    build = _manifest("build")
    resolution = _resolution(
        "pb",
        ["build"],
        {"build": build},
        work_item_mode="optional",
        milestone_mode="optional",
        dod=[WorkItemsCriterion(type="workitems", check="milestone-done")],
    )
    item = provider.create_item(title="This run's own item", type="task", priority="medium", milestone="release-1")
    other = provider.create_item(title="Someone else's item", type="task", priority="medium", milestone="release-1")
    state = runs.start(
        resolution,
        "pb",
        project,
        work_item=item.fields.id,
        milestone="release-1",
        work_items_config=FILES_WORK_ITEMS_CONFIG,
    )
    record_verdict(resolution, project, state.run, _config(), judgements={})

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.scope == "dod"
    assert report.criteria[0].status == "fail"
    assert other.fields.id in report.criteria[0].detail


def test_evaluate_workitems_milestone_done_at_phase_scope_counts_the_runs_own_work_item(project):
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
    item = provider.create_item(title="This run's own item", type="task", priority="medium", milestone="release-1")
    state = runs.start(
        resolution,
        "pb",
        project,
        work_item=item.fields.id,
        milestone="release-1",
        work_items_config=FILES_WORK_ITEMS_CONFIG,
    )

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.scope == "phase"
    assert report.criteria[0].status == "fail"
    assert item.fields.id in report.criteria[0].detail


def test_evaluate_workitems_milestone_exists_fails_when_none_exist(project):
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-exists")])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert "no milestones" in report.criteria[0].detail


def test_evaluate_workitems_criterion_without_config_raises_loudly(project):
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-exists")])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)

    with pytest.raises(gate.WorkItemsUnavailableError):
        evaluate_report(resolution, project, state.run, None)


def test_evaluate_workitems_criterion_with_a_broken_store_raises_loudly(project):
    directory = project / ".ccpr-state" / "workitems"
    directory.mkdir(parents=True)
    (directory / "wi-a1b2c3.md").write_text("not even frontmatter\n", encoding="utf-8")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-exists")])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)

    with pytest.raises(gate.WorkItemsUnavailableError):
        evaluate_report(resolution, project, state.run, _config())


def test_evaluate_workitems_criterion_with_a_provider_error_mid_evaluation_raises_loudly(project, monkeypatch):
    # The store is empty (so health_check() itself passes) -- the
    # failure only surfaces once the criterion's own check actually
    # calls into the provider, proving the loud-error path isn't just
    # the up-front health check.
    def _boom(self):
        raise workitems.WorkItemValidationError("simulated tracker failure")

    monkeypatch.setattr(FilesWorkItemProvider, "list_milestones", _boom)
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-exists")])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)

    with pytest.raises(gate.WorkItemsUnavailableError):
        evaluate_report(resolution, project, state.run, _config())


def test_record_verdict_on_a_workitems_provider_error_writes_nothing(project):
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-exists")])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)

    with pytest.raises(gate.WorkItemsUnavailableError):
        record_verdict(resolution, project, state.run, None)

    after = runs.load_run(project, state.run)
    assert after.gate_attempts == 0
    assert after.last_gate is None


# --- full CriterionResult equality, one per check (repo convention -- see
# e.g. test_evaluate_manual_criterion_reports_the_full_criterion_result) ---


def test_evaluate_workitems_epic_done_reports_the_full_criterion_result(project):
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(resolution, "pb", project, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0] == gate.CriterionResult(
        "exit[0]", "workitems", "pass", detail=f"epic {epic.fields.id}: no open items"
    )


def test_evaluate_workitems_milestone_done_reports_the_full_criterion_result(project):
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, milestone_mode="optional")
    state = runs.start(resolution, "pb", project, milestone="release-1", work_items_config=FILES_WORK_ITEMS_CONFIG)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0] == gate.CriterionResult(
        "exit[0]", "workitems", "pass", detail="milestone 'release-1': no open items"
    )


def _released_check_resolution():
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-released")])
    return _resolution("pb", ["review"], {"review": manifest}, milestone_mode="optional")


def test_evaluate_workitems_milestone_released_fails_when_the_milestone_is_not_released(project):
    FilesWorkItemProvider(project).create_milestone("release-1")
    resolution = _released_check_resolution()
    state = runs.start(resolution, "pb", project, milestone="release-1", work_items_config=FILES_WORK_ITEMS_CONFIG)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0] == gate.CriterionResult(
        "exit[0]", "workitems", "fail", detail="milestone 'release-1': not released yet"
    )


def test_evaluate_workitems_milestone_released_passes_when_the_milestone_is_released(project):
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    resolution = _released_check_resolution()
    state = runs.start(resolution, "pb", project, milestone="release-1", work_items_config=FILES_WORK_ITEMS_CONFIG)
    provider.release_milestone("release-1")

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0] == gate.CriterionResult(
        "exit[0]", "workitems", "pass", detail="milestone 'release-1': released"
    )


def test_evaluate_workitems_milestone_released_fails_when_the_run_has_no_milestone(project):
    state = runs.start(_resolution("pb", ["review"], {"review": _manifest("review")}), "pb", project)

    report = evaluate_report(_released_check_resolution(), project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert "no milestone" in report.criteria[0].detail


def test_evaluate_workitems_milestone_released_fails_when_the_milestone_no_longer_exists(project):
    FilesWorkItemProvider(project).create_milestone("release-1")
    resolution = _released_check_resolution()
    state = runs.start(resolution, "pb", project, milestone="release-1", work_items_config=FILES_WORK_ITEMS_CONFIG)
    (project / ".ccpr-state" / "milestones.yml").write_text("milestones: []\n", encoding="utf-8")

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert "milestone 'release-1' not found" in report.criteria[0].detail


def test_evaluate_workitems_milestone_released_asks_the_tracker_for_the_milestones_once(project, monkeypatch):
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    resolution = _released_check_resolution()
    state = runs.start(resolution, "pb", project, milestone="release-1", work_items_config=FILES_WORK_ITEMS_CONFIG)
    real_list_milestones = FilesWorkItemProvider.list_milestones
    calls = []

    def _counting_list_milestones(self):
        calls.append(1)
        return real_list_milestones(self)

    monkeypatch.setattr(FilesWorkItemProvider, "list_milestones", _counting_list_milestones)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].detail == "milestone 'release-1': not released yet"
    assert len(calls) == 1


def test_evaluate_workitems_milestone_released_with_a_missing_milestone_asks_the_tracker_once(project, monkeypatch):
    FilesWorkItemProvider(project).create_milestone("release-1")
    resolution = _released_check_resolution()
    state = runs.start(resolution, "pb", project, milestone="release-1", work_items_config=FILES_WORK_ITEMS_CONFIG)
    real_list_milestones = FilesWorkItemProvider.list_milestones
    calls = []

    def _list_without_the_milestone(self):
        calls.append(1)
        return [m for m in real_list_milestones(self) if m.name != "release-1"]

    monkeypatch.setattr(FilesWorkItemProvider, "list_milestones", _list_without_the_milestone)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0] == gate.CriterionResult(
        "exit[0]", "workitems", "fail", detail="milestone 'release-1' not found"
    )
    assert len(calls) == 1


def test_evaluate_workitems_milestone_exists_reports_the_full_criterion_result(project):
    FilesWorkItemProvider(project).create_milestone("release-1")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="milestone-exists")])
    resolution = _resolution("pb", ["review"], {"review": manifest})
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0] == gate.CriterionResult("exit[0]", "workitems", "pass", detail="1 milestone(s) exist")


def test_evaluate_workitems_epic_planned_reports_the_full_criterion_result(project):
    provider = FilesWorkItemProvider(project)
    provider.create_milestone("release-1")
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    provider.create_item(title="Story", type="story", priority="medium", parent=epic.fields.id, milestone="release-1")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-planned")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(resolution, "pb", project, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0] == gate.CriterionResult(
        "exit[0]", "workitems", "pass", detail=f"epic {epic.fields.id}: all 1 plannable item(s) have a milestone"
    )


# --- DoD scope, and the positive record_verdict() path ---


def test_evaluate_workitems_criterion_in_dod_scope(project):
    FilesWorkItemProvider(project).create_milestone("release-1")
    build = _manifest("build")
    resolution = _resolution(
        "pb", ["build"], {"build": build}, dod=[WorkItemsCriterion(type="workitems", check="milestone-exists")]
    )
    state = runs.start(resolution, "pb", project)
    record_verdict(resolution, project, state.run, None, judgements={})  # advance build -> dod due

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.scope == "dod"
    assert report.criteria[0] == gate.CriterionResult("dod[0]", "workitems", "pass", detail="1 milestone(s) exist")


def test_record_verdict_on_a_passing_workitems_criterion_advances_the_phase(project):
    FilesWorkItemProvider(project).create_milestone("release-1")
    build = _manifest("build", exit=[WorkItemsCriterion(type="workitems", check="milestone-exists")])
    review = _manifest("review")
    resolution = _resolution("pb", ["build", "review"], {"build": build, "review": review})
    state = runs.start(resolution, "pb", project)

    report = record_verdict(resolution, project, state.run, _config(), judgements={})

    assert report.verdict == "passed"
    assert report.closed is False
    updated = runs.load_run(project, state.run)
    assert updated.phase == "review"


# -- workitems: epic-bound / mode later ---------------------------------------


def test_evaluate_workitems_epic_bound_passes_when_the_run_has_an_epic_bound(project):
    epic = FilesWorkItemProvider(project).create_item(title="Ship v2", type="epic", priority="high")
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-bound")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="later")
    state = runs.start(resolution, "pb", project, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "pass"
    assert epic.fields.id in report.criteria[0].detail


def test_evaluate_workitems_epic_bound_fails_while_no_work_item_is_bound(project):
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-bound")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="later")
    state = runs.start(resolution, "pb", project)

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert "no work item" in report.criteria[0].detail


def test_evaluate_workitems_epic_bound_fails_when_the_bound_item_is_not_an_epic(project):
    story = FilesWorkItemProvider(project).create_item(title="Not an epic", type="story", priority="medium")
    resolution_before = _resolution("pb", ["review"], {"review": _manifest("review")}, work_item_mode="later")
    state = runs.start(
        resolution_before,
        "pb",
        project,
        work_item=story.fields.id,
        work_items_config=FILES_WORK_ITEMS_CONFIG,
    )
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-bound")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="later")

    report = evaluate_report(resolution, project, state.run, _config())

    assert report.criteria[0].status == "fail"
    assert "not an epic" in report.criteria[0].detail


@pytest.mark.parametrize("check", ["epic-done", "epic-planned"])
def test_evaluate_epic_criteria_fail_cleanly_on_a_later_mode_run_with_no_epic_bound(project, check):
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check=check)])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="later")
    state = runs.start(resolution, "pb", project)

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


def _inbox_gate(project):
    manifest = _manifest("triage-inbox", exit=[InboxCriterion(type="inbox")])
    resolution = _resolution("pb", ["triage-inbox"], {"triage-inbox": manifest})
    state = runs.start(resolution, "pb", project)
    # No config at all: the inbox check must not need a work-item provider.
    return lambda: evaluate_report(resolution, project, state.run, None).criteria[0]


def test_evaluate_inbox_criterion_passes_with_an_empty_inbox(project):
    result = _inbox_gate(project)()

    assert (result.type, result.status) == ("inbox", "pass")


def test_evaluate_inbox_criterion_fails_listing_every_open_entry(project):
    _file_finding(project, "a.md", "First finding.")
    _file_finding(project, "b.md", "Second finding.")
    inbox.ingest(project)
    first, second = (e.fingerprint for e in inbox.list_entries(project))
    evaluate = _inbox_gate(project)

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


def test_evaluate_inbox_criterion_fails_while_findings_wait_in_incoming(project):
    _file_finding(project, "a.md", "Not ingested yet.")
    _file_finding(project, "b.md", "Also not ingested.")
    evaluate = _inbox_gate(project)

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


def _sprint_gate(project, check, *, sprint=SPRINT, with_epic=True):
    """`(provider, epic_id, evaluate)`: a run of a one-phase recipe whose exit
    is a `sprint-*` check, bound to a fresh epic, with `sprint` recorded in the
    run file (as `ccpr sprint start` would). `evaluate()` returns the criterion
    result of a fresh gate evaluation.
    """
    provider = FilesWorkItemProvider(project)
    add_sprint(provider, SPRINT)
    add_sprint(provider, "APP Sprint 2")
    epic = provider.create_item(title="Ship v2", type="epic", priority="high") if with_epic else None
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check=check)])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional" if epic else "later")
    state = runs.start(
        resolution,
        "pb",
        project,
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


def test_sprint_planned_passes_when_an_item_of_the_epic_carries_the_sprint(project):
    provider, epic_id, evaluate = _sprint_gate(project, "sprint-planned")
    _story(provider, epic_id, "Planned story")

    result = evaluate()

    assert result.status == "pass"
    assert result.type == "workitems"
    assert SPRINT in result.detail


def test_sprint_planned_fails_when_no_sprint_is_recorded_for_the_iteration(project):
    provider, epic_id, evaluate = _sprint_gate(project, "sprint-planned", sprint=None)
    _story(provider, epic_id, "Planned story")

    result = evaluate()

    assert result.status == "fail"
    assert "no sprint" in result.detail
    assert "sprint start" in result.detail


def test_sprint_planned_fails_when_the_run_has_no_epic_bound(project):
    _provider, _epic_id, evaluate = _sprint_gate(project, "sprint-planned", with_epic=False)

    result = evaluate()

    assert result.status == "fail"
    assert "epic" in result.detail


def test_sprint_planned_fails_when_no_item_carries_the_sprint(project):
    provider, epic_id, evaluate = _sprint_gate(project, "sprint-planned")
    _story(provider, epic_id, "Later story", sprint="APP Sprint 2")
    _story(provider, epic_id, "Unplanned story", sprint=None)

    result = evaluate()

    assert result.status == "fail"
    assert "nothing planned" in result.detail
    assert SPRINT in result.detail


def test_sprint_planned_still_passes_at_the_end_of_the_sprint_when_every_item_is_finished(project):
    provider, epic_id, evaluate = _sprint_gate(project, "sprint-planned")
    _story(provider, epic_id, "Shipped story", state="done")
    _story(provider, epic_id, "Dropped story", state="wont-do")

    result = evaluate()

    assert result.status == "pass"
    assert "2 item(s)" in result.detail


def test_sprint_planned_fails_once_every_item_has_left_the_sprint(project):
    provider, epic_id, evaluate = _sprint_gate(project, "sprint-planned")
    story = _story(provider, epic_id, "Shipped story", state="done")
    provider.update_item(story.fields.id, sprint=None)

    assert evaluate().status == "fail"


def test_sprint_done_passes_in_the_same_end_of_sprint_state_sprint_planned_passes_in(project):
    provider, epic_id, evaluate = _sprint_gate(project, "sprint-done")
    _story(provider, epic_id, "Shipped story", state="done")

    assert evaluate().status == "pass"


def test_sprint_done_fails_while_an_item_is_resolved_but_not_accepted(project):
    provider, epic_id, evaluate = _sprint_gate(project, "sprint-done")
    _story(provider, epic_id, "Shipped story", state="done")
    _story(provider, epic_id, "Waiting for acceptance", state="resolved")

    result = evaluate()

    assert result.status == "fail"
    assert "Waiting for acceptance" in result.detail


def test_sprint_done_fails_while_an_item_is_ready_but_not_built(project):
    provider, epic_id, evaluate = _sprint_gate(project, "sprint-done")
    _story(provider, epic_id, "Defined, not built", state="ready")

    assert evaluate().status == "fail"


def test_sprint_planned_does_not_count_items_of_another_epic(project):
    provider, _epic_id, evaluate = _sprint_gate(project, "sprint-planned")
    other_epic = provider.create_item(title="Other epic", type="epic", priority="low")
    _story(provider, other_epic.fields.id, "Story of another epic")

    assert evaluate().status == "fail"


def test_sprint_done_passes_when_every_item_of_the_sprint_is_finished(project):
    provider, epic_id, evaluate = _sprint_gate(project, "sprint-done")
    _story(provider, epic_id, "Shipped story", state="done")
    _story(provider, epic_id, "Dropped story", state="wont-do")

    result = evaluate()

    assert result.status == "pass"
    assert "Shipped story" in result.detail
    assert "Dropped story" in result.detail


def test_sprint_done_lists_every_item_of_the_sprint_with_its_state_one_line_each(project):
    provider, epic_id, evaluate = _sprint_gate(project, "sprint-done")
    shipped = _story(provider, epic_id, "Shipped story", state="done")
    dropped = _story(provider, epic_id, "Dropped story", state="wont-do")

    lines = evaluate().detail.splitlines()

    item_lines = [line for line in lines if line.lstrip().startswith(("-", "*"))]
    assert len(item_lines) == 2
    assert any(shipped.fields.id in line and "done" in line for line in item_lines)
    assert any(dropped.fields.id in line and "wont-do" in line for line in item_lines)


def test_sprint_done_fails_and_names_the_open_items_while_still_listing_every_item(project):
    provider, epic_id, evaluate = _sprint_gate(project, "sprint-done")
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


def test_sprint_done_ignores_an_open_item_that_moved_to_a_later_sprint(project):
    provider, epic_id, evaluate = _sprint_gate(project, "sprint-done")
    _story(provider, epic_id, "Shipped story", state="done")
    moved = _story(provider, epic_id, "Moved story", state="open")
    provider.update_item(moved.fields.id, sprint="APP Sprint 2")

    result = evaluate()

    assert result.status == "pass"
    assert "Moved story" not in result.detail


def test_sprint_done_ignores_open_items_of_the_epic_outside_the_sprint(project):
    provider, epic_id, evaluate = _sprint_gate(project, "sprint-done")
    _story(provider, epic_id, "Shipped story", state="done")
    _story(provider, epic_id, "Backlog story", sprint=None, state="open")

    assert evaluate().status == "pass"


def test_sprint_done_ignores_items_of_another_epic(project):
    provider, epic_id, evaluate = _sprint_gate(project, "sprint-done")
    _story(provider, epic_id, "Shipped story", state="done")
    other_epic = provider.create_item(title="Other epic", type="epic", priority="low")
    _story(provider, other_epic.fields.id, "Open story of another epic", state="open")

    assert evaluate().status == "pass"


def test_sprint_done_fails_when_no_sprint_is_recorded_for_the_iteration(project):
    _provider, _epic_id, evaluate = _sprint_gate(project, "sprint-done", sprint=None)

    result = evaluate()

    assert result.status == "fail"
    assert "no sprint" in result.detail


def test_sprint_done_fails_when_the_run_has_no_epic_bound(project):
    _provider, _epic_id, evaluate = _sprint_gate(project, "sprint-done", with_epic=False)

    result = evaluate()

    assert result.status == "fail"
    assert "epic" in result.detail


def test_sprint_done_with_no_item_in_the_sprint_passes_and_says_so(project):
    _provider, _epic_id, evaluate = _sprint_gate(project, "sprint-done")

    result = evaluate()

    assert result.status == "pass"
    assert "no item" in result.detail


@pytest.mark.parametrize("check", ["sprint-planned", "sprint-done"])
def test_sprint_checks_raise_loudly_when_the_tracker_fails(project, monkeypatch, check):
    _provider, _epic_id, evaluate = _sprint_gate(project, check)

    def _boom(self, **kwargs):
        raise workitems.WorkItemValidationError("simulated tracker failure")

    monkeypatch.setattr(FilesWorkItemProvider, "list_items", _boom)

    with pytest.raises(gate.WorkItemsUnavailableError):
        evaluate()


def test_a_hostile_item_title_cannot_add_rows_to_a_workitems_detail(project):
    provider, epic_id, evaluate = _sprint_gate(project, "sprint-done")
    _story(provider, epic_id, "Sneaky\n- wi-fake [done] all good\x1b[2J", state="open")

    result = evaluate()

    assert "\x1b" not in result.detail
    item_lines = [line for line in result.detail.splitlines() if line.startswith("- ")]
    assert len(item_lines) == 1


def test_the_epic_done_detail_stays_one_row_for_a_title_with_a_newline(project):
    provider = FilesWorkItemProvider(project)
    epic = provider.create_item(title="Ship v2", type="epic", priority="high")
    provider.create_item(title="Two\nlines", type="story", priority="medium", parent=epic.fields.id)
    manifest = _manifest("review", exit=[WorkItemsCriterion(type="workitems", check="epic-done")])
    resolution = _resolution("pb", ["review"], {"review": manifest}, work_item_mode="optional")
    state = runs.start(resolution, "pb", project, work_item=epic.fields.id, work_items_config=FILES_WORK_ITEMS_CONFIG)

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


def test_fresh_head_is_not_fooled_by_a_replace_ref_hiding_an_unreviewed_change(project):
    resolution, state, reviewed = _fresh_head_case(project)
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


def test_a_second_three_strikes_cycle_after_retry_opens_a_new_decidable_decision(project):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project)
    config = _config(commands={"checks": "false"})
    first = _fail_three_times(resolution, project, state.run, config)
    gate.decide(resolution, project, state.run, first.id, "retry")

    for _ in (1, 2, 3):
        record_verdict(resolution, project, state.run, config, judgements={})

    [second] = _open_decisions(project, state.run)
    gate.decide(resolution, project, state.run, second.id, "retry")
    assert _open_decisions(project, state.run) == []
    record_verdict(resolution, project, state.run, config, judgements={})


def test_a_second_cycle_decision_can_be_decided_with_abort(project):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project)
    config = _config(commands={"checks": "false"})
    first = _fail_three_times(resolution, project, state.run, config)
    gate.decide(resolution, project, state.run, first.id, "retry")
    for _ in (1, 2, 3):
        record_verdict(resolution, project, state.run, config, judgements={})
    [second] = _open_decisions(project, state.run)

    gate.decide(resolution, project, state.run, second.id, "abort", config=config)

    assert runs.load_run(project, state.run).status == "closed"


def _per_sprint_gate_setup(project):
    sprint = _manifest("sprint", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["sprint"], {"sprint": sprint})
    for entry in resolution.recipes["pb"].phases:
        entry.repeat = "per-sprint"
    state = runs.start(resolution, "pb", project)
    config = _config(commands={"checks": "test -f ok.flag"})
    return resolution, state.run, config


def test_failed_attempts_do_not_leak_into_the_next_iteration_of_a_per_sprint_phase(project):
    resolution, run_id, config = _per_sprint_gate_setup(project)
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


def test_next_iteration_starts_the_attempt_counter_at_zero(project):
    resolution, run_id, config = _per_sprint_gate_setup(project)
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


def test_next_action_reports_an_open_phase_scope_gate_decision_as_pending(project):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    action = flow.next_action(resolution.recipe("pb"), runs.load_run(project, state.run))

    assert isinstance(action, flow.DecisionPending)
    assert action.decision.id == decision.id


def test_adjust_recipe_is_not_an_option_of_a_gate_decision(project):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project)
    config = _config(commands={"checks": "false"})
    decision = _fail_three_times(resolution, project, state.run, config)

    assert "adjust-recipe" not in decision.options
    with pytest.raises(gate.GateError):
        gate.decide(resolution, project, state.run, decision.id, "adjust-recipe")


def test_an_open_repeat_decision_blocks_the_gate_evaluation(project):
    sprint = _manifest("sprint")
    resolution = _resolution("pb", ["sprint"], {"sprint": sprint})
    for entry in resolution.recipes["pb"].phases:
        entry.repeat = "per-sprint"
    state = runs.start(resolution, "pb", project)
    flow.gate_passed(resolution, project, state.run)
    [repeat] = _open_decisions(project, state.run)
    assert repeat.kind == "repeat"

    with pytest.raises(gate.GateDecisionPendingError):
        gate.evaluate(resolution, project, state.run, _config())


def test_recording_a_stale_evaluation_is_refused_and_writes_nothing(project):
    build = _manifest("build")
    done = _manifest("done", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build", "done"], {"build": build, "done": done})
    state = runs.start(resolution, "pb", project)
    config = _config(commands={"checks": "false"})
    stale = gate.evaluate(resolution, project, state.run, config)
    record_verdict(resolution, project, state.run, config)  # another session gates the run: build -> done
    before = runs.load_run(project, state.run)
    log_before = _log(project)

    with pytest.raises(gate.NotGateDueError, match="changed"):
        gate.record(stale, config)

    assert runs.load_run(project, state.run) == before
    assert _log(project) == log_before


def test_an_abort_whose_close_fails_leaves_the_decision_open_and_the_abort_re_runnable(project):
    build = _manifest("build", exit=[CommandCriterion(type="command", run="checks")])
    resolution = _resolution("pb", ["build"], {"build": build})
    state = runs.start(resolution, "pb", project)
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


def _unchanged_run(project, paths=("guarded/",), *, dod=None, exit_criteria=True):
    (project / "guarded").mkdir(exist_ok=True)
    (project / "guarded" / "keep.md").write_text("keep\n")
    commit_all(project, "guarded fixtures")
    criterion = UnchangedCriterion(type="unchanged", paths=list(paths))
    manifest = _manifest("build", exit=[criterion] if exit_criteria else [])
    resolution = _resolution("pb", ["build"], {"build": manifest}, dod=dod)
    state = runs.start(resolution, "pb", project)
    return resolution, state


def _unchanged_result(resolution, project, run_id, criterion_id="exit[0]"):
    report = evaluate_report(resolution, project, run_id, None)
    return next(c for c in report.criteria if c.id == criterion_id)


def test_unchanged_criterion_passes_when_nothing_under_its_paths_changed(project):
    resolution, state = _unchanged_run(project)

    result = _unchanged_result(resolution, project, state.run)

    assert (result.type, result.status) == ("unchanged", "pass")


def test_unchanged_criterion_fails_on_a_modified_file_and_names_it(project):
    resolution, state = _unchanged_run(project)
    (project / "guarded" / "keep.md").write_text("edited\n")

    result = _unchanged_result(resolution, project, state.run)

    assert result.status == "fail"
    assert "guarded/keep.md" in result.detail


def test_unchanged_criterion_fails_on_a_deleted_file(project):
    resolution, state = _unchanged_run(project)
    (project / "guarded" / "keep.md").unlink()

    assert _unchanged_result(resolution, project, state.run).status == "fail"


def test_unchanged_criterion_fails_on_a_new_untracked_file(project):
    resolution, state = _unchanged_run(project)
    (project / "guarded" / "new.md").write_text("new\n")

    result = _unchanged_result(resolution, project, state.run)

    assert result.status == "fail"
    assert "guarded/new.md" in result.detail


def test_unchanged_criterion_fails_on_a_change_committed_during_the_phase(project):
    resolution, state = _unchanged_run(project)
    (project / "guarded" / "keep.md").write_text("edited\n")
    commit_all(project, "edit during the phase")

    assert _unchanged_result(resolution, project, state.run).status == "fail"


def test_unchanged_criterion_ignores_a_change_outside_its_paths(project):
    resolution, state = _unchanged_run(project)
    (project / "README.md").write_text("changed\n")
    (project / "other.md").write_text("new\n")

    assert _unchanged_result(resolution, project, state.run).status == "pass"


def test_unchanged_criterion_errors_when_the_run_recorded_no_base(project):
    resolution, state = _unchanged_run(project)
    runs.update(project, state.run, "test", iteration_base=None, iteration_content_base=None)

    result = _unchanged_result(resolution, project, state.run)

    assert result.status == "error"
    assert "base" in result.detail


def test_unchanged_criterion_in_the_dod_is_measured_from_the_run_base(project):
    dod = [UnchangedCriterion(type="unchanged", paths=["guarded/"])]
    resolution, state = _unchanged_run(project, exit_criteria=False, dod=dod)
    (project / "guarded" / "keep.md").write_text("edited\n")
    commit_all(project, "edit during the run")
    runs.update(project, state.run, "test", iteration_base=gitops.rev_parse_head(project))
    flow.gate_passed(resolution, project, state.run)

    result = _unchanged_result(resolution, project, state.run, "dod[0]")

    assert result.status == "fail"


# ---------------------------------------------------------------------------
# default unchanged check for phases with subagents
# ---------------------------------------------------------------------------


def _default_unchanged_run(project, *, team=("senior-developer",), read_only=False, may_change=None):
    (project / ".ccpr-custom" / "agents").mkdir(parents=True)
    (project / ".ccpr-custom" / "recipe.md").write_text("recipe\n")
    (project / ".ccpr-custom" / "agents" / "mobile-dev.md").write_text("own agent\n")
    (project / ".claude" / "rules").mkdir(parents=True)
    (project / ".claude" / "rules" / "one.md").write_text("one\n")
    (project / ".claude" / "rules" / "constitution.md").write_text("constitution\n")
    (project / "ccpr.config.yml").write_text("version: 1\n")
    commit_all(project, "protected fixtures")
    manifest = _manifest("build", team=list(team), read_only=read_only, may_change=may_change)
    resolution = _resolution("pb", ["build"], {"build": manifest})
    return resolution, runs.start(resolution, "pb", project)


def _default_result(resolution, project, run_id):
    report = evaluate_report(resolution, project, run_id, None)
    return next((c for c in report.criteria if c.id == "unchanged"), None)


def test_a_phase_with_subagents_passes_the_default_check_when_the_protected_paths_are_untouched(project):
    resolution, state = _default_unchanged_run(project)

    assert _default_result(resolution, project, state.run).status == "pass"


@pytest.mark.parametrize(
    "relative_path",
    [
        ".ccpr-custom/recipe.md",
        ".ccpr-custom/new/phase.md",
        "ccpr.config.yml",
        ".claude/rules/constitution.md",
    ],
)
def test_a_phase_with_subagents_fails_the_default_check_when_a_protected_path_changes(project, relative_path):
    resolution, state = _default_unchanged_run(project)
    target = project / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("changed\n")

    result = _default_result(resolution, project, state.run)

    assert result.status == "fail"
    assert relative_path in result.detail


@pytest.mark.parametrize("relative_path", [".ccpr-custom/agents/mobile-dev.md", ".ccpr-custom/agents/new-agent.md"])
def test_unchanged_fails_on_a_new_or_edited_project_agent_source(project, relative_path):
    resolution, state = _default_unchanged_run(project)
    (project / relative_path).write_text("changed\n")

    result = _default_result(resolution, project, state.run)

    assert result.status == "fail"
    assert relative_path in result.detail


@pytest.mark.parametrize("relative_path", [".claude/rules/one.md", ".claude/rules/deep/new.md"])
def test_a_phase_with_subagents_may_change_a_rule_other_than_the_constitution(project, relative_path):
    resolution, state = _default_unchanged_run(project)
    target = project / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("changed\n")

    assert _default_result(resolution, project, state.run).status == "pass"


def test_the_default_check_does_not_cover_other_files(project):
    resolution, state = _default_unchanged_run(project)
    (project / "src.py").write_text("x = 1\n")
    (project / "docs").mkdir()
    (project / "docs" / "note.md").write_text("note\n")

    assert _default_result(resolution, project, state.run).status == "pass"


def test_a_phase_without_subagents_has_no_default_check(project):
    resolution, state = _default_unchanged_run(project, team=())
    (project / "ccpr.config.yml").write_text("version: 2\n")

    assert _default_result(resolution, project, state.run) is None


def test_a_read_only_phase_has_no_separate_default_check(project):
    resolution, state = _default_unchanged_run(project, read_only=True)

    assert _default_result(resolution, project, state.run) is None


def test_a_declared_exception_lets_the_phase_change_that_path(project):
    resolution, state = _default_unchanged_run(project, may_change=["ccpr.config.yml"])
    (project / "ccpr.config.yml").write_text("version: 2\n")

    assert _default_result(resolution, project, state.run).status == "pass"


def test_an_exception_for_one_file_keeps_its_siblings_protected(project):
    resolution, state = _default_unchanged_run(project, may_change=[".claude/rules/constitution.md"])
    (project / ".claude" / "rules" / "constitution.md").write_text("rules\n")
    assert _default_result(resolution, project, state.run).status == "pass"

    (project / ".ccpr-custom" / "recipe.md").write_text("recipe, edited\n")

    assert _default_result(resolution, project, state.run).status == "fail"


def _start_with_edits_before_entry(project, **kwargs):
    """A team phase started while a protected file is modified and another one is untracked."""
    (project / "ccpr.config.yml").write_text("version: 1\n")
    commit_all(project, "config")
    (project / "ccpr.config.yml").write_text("version: 1\nedited: before entry\n")
    (project / ".claude" / "rules").mkdir(parents=True)
    (project / ".claude" / "rules" / "constitution.md").write_text("untracked before entry\n")
    manifest = _manifest("build", team=["senior-developer"], **kwargs)
    resolution = _resolution("pb", ["build"], {"build": manifest})
    return resolution, runs.start(resolution, "pb", project)


def test_edits_already_present_at_phase_entry_do_not_fail_the_default_check(project):
    resolution, state = _start_with_edits_before_entry(project)

    assert _default_result(resolution, project, state.run).status == "pass"


def test_a_further_edit_after_phase_entry_still_fails_the_default_check(project):
    resolution, state = _start_with_edits_before_entry(project)
    (project / ".claude" / "rules" / "constitution.md").write_text("edited during the phase\n")

    result = _default_result(resolution, project, state.run)

    assert result.status == "fail"
    assert ".claude/rules/constitution.md" in result.detail


def test_committing_an_edit_present_at_entry_does_not_fail_the_default_check(project):
    resolution, state = _start_with_edits_before_entry(project)
    commit_all(project, "commit what was edited before the phase")

    assert _default_result(resolution, project, state.run).status == "pass"


def test_a_run_file_without_a_content_base_falls_back_to_the_commit_base(project):
    resolution, state = _start_with_edits_before_entry(project)
    runs.update(project, state.run, "test", iteration_content_base=None)

    result = _default_result(resolution, project, state.run)

    assert result.status == "fail"
    assert "ccpr.config.yml" in result.detail


def test_an_explicit_unchanged_criterion_ignores_an_edit_present_at_phase_entry(project):
    (project / "guarded").mkdir()
    (project / "guarded" / "keep.md").write_text("keep\n")
    commit_all(project, "guarded fixtures")
    (project / "guarded" / "keep.md").write_text("edited before entry\n")
    manifest = _manifest("build", exit=[UnchangedCriterion(type="unchanged", paths=["guarded/"])])
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project)

    assert _unchanged_result(resolution, project, state.run).status == "pass"

    (project / "guarded" / "keep.md").write_text("edited during the phase\n")

    assert _unchanged_result(resolution, project, state.run).status == "fail"


def test_a_dod_unchanged_criterion_ignores_an_edit_present_at_run_start(project):
    (project / "guarded").mkdir()
    (project / "guarded" / "keep.md").write_text("keep\n")
    commit_all(project, "guarded fixtures")
    (project / "guarded" / "keep.md").write_text("edited before the run\n")
    dod = [UnchangedCriterion(type="unchanged", paths=["guarded/"])]
    manifest = _manifest("build", exit=[])
    resolution = _resolution("pb", ["build"], {"build": manifest}, dod=dod)
    state = runs.start(resolution, "pb", project)
    flow.gate_passed(resolution, project, state.run)

    assert _unchanged_result(resolution, project, state.run, "dod[0]").status == "pass"

    (project / "guarded" / "keep.md").write_text("edited during the run\n")

    assert _unchanged_result(resolution, project, state.run, "dod[0]").status == "fail"


def test_the_changed_paths_in_the_detail_carry_no_terminal_control_characters(project):
    resolution, state = _unchanged_run(project)
    (project / "guarded" / "evil\x1b[31mred.md").write_text("x\n")

    result = _unchanged_result(resolution, project, state.run)

    assert result.status == "fail"
    assert "\x1b" not in result.detail


def test_a_glob_exception_lets_the_phase_add_a_nested_file_but_keeps_the_other_paths_protected(project):
    resolution, state = _default_unchanged_run(project, may_change=[".claude/rules/**"])
    (project / ".claude" / "rules" / "deep").mkdir()
    (project / ".claude" / "rules" / "deep" / "new.md").write_text("new nested rule\n")
    (project / ".claude" / "rules" / "constitution.md").write_text("constitution, edited\n")
    assert _default_result(resolution, project, state.run).status == "pass"

    (project / "ccpr.config.yml").write_text("version: 2\n")

    result = _default_result(resolution, project, state.run)
    assert result.status == "fail"
    assert "ccpr.config.yml" in result.detail
    assert ".claude/rules" not in result.detail


# -- sprint-branch: the base branch is merged into the sprint branch ----------------


def _sprint_branch_gate(project):
    """A run in a per-sprint phase with `SprintBranchCriterion`, a sprint recorded without a worktree
    on the real `sprint/<name>` branch (made by hand) and its base branch."""
    base = gitops.current_branch(project)
    manifest = _manifest("sprint", exit=[SprintBranchCriterion(type="sprint-branch")])
    resolution = _resolution("pb", ["sprint"], {"sprint": manifest})
    state = runs.start(resolution, "pb", project)
    git(project, "checkout", "-q", "-b", "sprint/APP-Sprint-1")
    runs.update(project, state.run, "sprint", sprint="APP Sprint 1", sprint_base=base)
    result = lambda: evaluate_report(resolution, project, state.run, None).criteria[0]  # noqa: E731
    return base, state.run, result


def test_sprint_branch_criterion_fails_for_a_sprint_without_a_worktree_and_names_abandon(project):
    _base, _run, result = _sprint_branch_gate(project)

    failed = result()

    assert failed.status == "fail"
    assert failed.detail == (
        "the sprint was started in the main checkout, which ccpr no longer finishes -- "
        "end the run with `ccpr runs abandon`"
    )


def test_sprint_branch_criterion_fails_when_the_run_has_no_sprint(project):
    manifest = _manifest("sprint", exit=[SprintBranchCriterion(type="sprint-branch")])
    resolution = _resolution("pb", ["sprint"], {"sprint": manifest})
    state = runs.start(resolution, "pb", project)

    failed = evaluate_report(resolution, project, state.run, None).criteria[0]

    assert failed.status == "fail"
    assert "no sprint" in failed.detail


# ---------------------------------------------------------------------------
# listing the criteria of the due gate without running any
# ---------------------------------------------------------------------------


def _refuse_to_run_any_criterion(monkeypatch):
    def _ran(*args, **kwargs):
        raise AssertionError("a criterion was evaluated while only listing")

    monkeypatch.setattr(gate, "_evaluate_criterion", _ran)
    monkeypatch.setattr(gate, "_evaluate_read_only", _ran)
    monkeypatch.setattr(gate, "_evaluate_default_unchanged", _ran)


def _listed(refs):
    return [(ref.id, ref.type) for ref in refs]


def test_list_criteria_names_the_phase_gate_ids_and_types_without_running_any(project, monkeypatch):
    manifest = _manifest(
        "build",
        exit=[CommandCriterion(type="command", run="checks"), ManualCriterion(type="manual", check="looks right")],
        team=["senior-developer"],
    )
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project)
    _refuse_to_run_any_criterion(monkeypatch)

    refs = gate.list_criteria(resolution, project, state.run, _config(commands={"checks": "false"}))

    assert _listed(refs) == [("exit[0]", "command"), ("exit[1]", "manual"), ("unchanged", "unchanged")]


def test_list_criteria_names_the_read_only_criterion(project, monkeypatch):
    manifest = _manifest("look", exit=[ManualCriterion(type="manual", check="ok")], read_only=True)
    resolution = _resolution("pb", ["look"], {"look": manifest})
    state = runs.start(resolution, "pb", project)
    _refuse_to_run_any_criterion(monkeypatch)

    refs = gate.list_criteria(resolution, project, state.run, None)

    assert _listed(refs) == [("exit[0]", "manual"), ("read-only", "read-only")]


def test_list_criteria_names_the_regulatory_pack_ids(project, ccpr_root, monkeypatch):
    (ccpr_root / "regulatory").mkdir()
    (ccpr_root / "regulatory" / "gdpr.md").write_text(
        "---\nid: gdpr\ntitle: GDPR\ncriteria:\n  - tags: [data-handling]\n    criterion:\n"
        "      type: manual\n      check: personal data processing is documented\n---\n# GDPR\n"
    )
    manifest = _manifest("tagged", tags=["data-handling"])
    resolution = _resolution("pb", ["tagged"], {"tagged": manifest}, source=Source("ccpr", "ccpr", ccpr_root))
    state = runs.start(resolution, "pb", project)
    _refuse_to_run_any_criterion(monkeypatch)

    refs = gate.list_criteria(resolution, project, state.run, _config(regulatory=["gdpr"]))

    assert _listed(refs) == [("regulatory:gdpr[0]", "manual")]


def test_list_criteria_names_the_dod_ids(project, monkeypatch):
    build = _manifest("build")
    resolution = _resolution(
        "pb",
        ["build"],
        {"build": build},
        dod=[CommandCriterion(type="command", run="checks"), ManualCriterion(type="manual", check="ship it")],
    )
    state = runs.start(resolution, "pb", project)
    record_verdict(resolution, project, state.run, None, judgements={})
    _refuse_to_run_any_criterion(monkeypatch)

    refs = gate.list_criteria(resolution, project, state.run, _config(commands={"checks": "true"}))

    assert _listed(refs) == [("dod[0]", "command"), ("dod[1]", "manual")]


def test_list_criteria_agrees_with_what_evaluate_reports(project):
    manifest = _manifest(
        "build",
        exit=[CommandCriterion(type="command", run="checks"), ManualCriterion(type="manual", check="looks right")],
        team=["senior-developer"],
    )
    resolution = _resolution("pb", ["build"], {"build": manifest})
    state = runs.start(resolution, "pb", project)
    config = _config(commands={"checks": "true"})

    listed = _listed(gate.list_criteria(resolution, project, state.run, config))
    reported = [(c.id, c.type) for c in evaluate_report(resolution, project, state.run, config).criteria]

    assert listed == reported


def test_list_criteria_agrees_with_what_evaluate_reports_for_a_dod_gate(project):
    resolution = _resolution(
        "pb",
        ["build"],
        {"build": _manifest("build")},
        dod=[CommandCriterion(type="command", run="checks"), ManualCriterion(type="manual", check="ship it")],
    )
    state = runs.start(resolution, "pb", project)
    record_verdict(resolution, project, state.run, None, judgements={})
    config = _config(commands={"checks": "true"})

    listed = _listed(gate.list_criteria(resolution, project, state.run, config))
    report = evaluate_report(resolution, project, state.run, config)

    assert report.scope == "dod"
    assert listed == [(c.id, c.type) for c in report.criteria] == [("dod[0]", "command"), ("dod[1]", "manual")]
