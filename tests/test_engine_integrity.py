"""Tests for `ccpr.engine.integrity`: tamper detection for run files.

Defense in depth alongside the state guard (`hooks/state_guard.py`,
which denies `Write`/`Edit`/`Bash` writes to `.ccpr-state/runs/**` at
the tool-call layer): even if a write somehow bypasses that guard, the
engine itself must refuse to trust a run file whose content it cannot
account for. See `ccpr.engine.integrity`'s module docstring for the
two things that make a read trustworthy (this engine's own last
recorded write, or the last git-committed version), and for why only
the YAML frontmatter text is in scope, never the free-form body.
"""

import subprocess

import pytest

from ccpr.engine import integrity

from _engine_test_helpers import commit_all, git, init_repo


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


def _run_file_text(frontmatter_text, body="Handover notes.\n"):
    return f"---\n{frontmatter_text}---\n{body}"


def _write_and_commit_run_file(project_root, relative_path, frontmatter_text, message):
    path = project_root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_run_file_text(frontmatter_text))
    git(project_root, "add", "--", relative_path)
    git(project_root, "commit", "-q", "-m", message)


def test_verify_accepts_frontmatter_matching_the_last_recorded_write(project):
    integrity.record_write(project, "run-abcd", "phase: p5\n")

    integrity.verify(project, "run-abcd", "state/runs/run-abcd.md", "phase: p5\n")


def test_verify_raises_for_frontmatter_matching_neither_a_recorded_write_nor_git_head(project):
    integrity.record_write(project, "run-abcd", "phase: p5\n")

    with pytest.raises(integrity.RunTamperedError):
        integrity.verify(project, "run-abcd", "state/runs/run-abcd.md", "phase: p5\ngate_passed: true\n")


def test_verify_raises_for_frontmatter_with_no_recorded_write_and_nothing_committed(project):
    with pytest.raises(integrity.RunTamperedError):
        integrity.verify(project, "run-never-recorded", "state/runs/run-never-recorded.md", "phase: p5\n")


def test_verify_accepts_frontmatter_matching_the_committed_head_even_without_a_local_record(project):
    """A teammate's `git pull` legitimately updates the working tree to a
    commit their own engine produced -- this machine never called
    `record_write()` for it locally, but the committed frontmatter is
    authoritative too.
    """
    _write_and_commit_run_file(project, "state/runs/run-abcd.md", "phase: p5\n", "chore(ccpr): run-abcd start")

    integrity.verify(project, "run-abcd", "state/runs/run-abcd.md", "phase: p5\n")


def test_verify_self_heals_the_local_record_after_accepting_a_committed_version(project):
    """Once a committed-version match is accepted, the local record is
    updated to match -- proven black-box here by committing a *second*,
    different version and confirming the first frontmatter is still
    accepted (only possible if it's now trusted via the local record,
    since the committed HEAD content no longer matches it).
    """
    _write_and_commit_run_file(project, "state/runs/run-abcd.md", "phase: p5\n", "chore(ccpr): run-abcd start")
    integrity.verify(project, "run-abcd", "state/runs/run-abcd.md", "phase: p5\n")

    _write_and_commit_run_file(project, "state/runs/run-abcd.md", "phase: p6\n", "chore(ccpr): run-abcd boundary")

    # "phase: p5\n" no longer matches HEAD ("phase: p6\n" does) -- still
    # accepted because verify() self-healed a local record for it on
    # the first call above.
    integrity.verify(project, "run-abcd", "state/runs/run-abcd.md", "phase: p5\n")


def test_verify_raises_for_a_hand_edit_of_a_previously_committed_run_file(project):
    _write_and_commit_run_file(project, "state/runs/run-abcd.md", "phase: p5\n", "chore(ccpr): run-abcd start")
    integrity.verify(project, "run-abcd", "state/runs/run-abcd.md", "phase: p5\n")

    with pytest.raises(integrity.RunTamperedError):
        integrity.verify(project, "run-abcd", "state/runs/run-abcd.md", "phase: p5\ngate_passed: true\n")


def test_verify_ignores_a_body_only_edit_of_the_committed_run_file(project):
    """The Markdown body is free-form handover prose `ccpr.engine.runs`
    carries over verbatim regardless of who last touched it -- only the
    frontmatter is in this module's scope (see its docstring's
    "Scope"). A committed run file whose *body* changed, with the exact
    same frontmatter, still verifies.
    """
    path = project / "state" / "runs" / "run-abcd.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_run_file_text("phase: p5\n", body="Original notes.\n"))
    git(project, "add", "--", "state/runs/run-abcd.md")
    git(project, "commit", "-q", "-m", "chore(ccpr): run-abcd start")
    path.write_text(_run_file_text("phase: p5\n", body="Original notes.\n\nMore notes.\n"))
    git(project, "add", "--", "state/runs/run-abcd.md")
    git(project, "commit", "-q", "-m", "chore(ccpr): run-abcd boundary")

    integrity.verify(project, "run-abcd", "state/runs/run-abcd.md", "phase: p5\n")


def test_verify_treats_a_trailing_newline_difference_as_equal(project):
    """Regression test for a bug found mid-implementation: the write
    side (`ccpr.engine.runs._frontmatter_yaml_text()`, built from
    `yaml.safe_dump()`) always ends its text in `\\n`; the read side
    (`ccpr.schema.frontmatter.extract_frontmatter().text`, built by
    `"\\n".join()`ing the lines strictly between the two fences) never
    does. Without normalizing both sides the same way before hashing,
    the exact same frontmatter recorded on write would never match
    itself as read back -- every legitimate read would look tampered.
    Covered indirectly by every round-trip test in
    `test_engine_runs.py`, but pinned here directly at the
    integrity-module level so the specific incident survives even if a
    future refactor changes how `runs.py` calls this module.
    """
    integrity.record_write(project, "run-abcd", "phase: p5\n")

    integrity.verify(project, "run-abcd", "state/runs/run-abcd.md", "phase: p5")  # no trailing newline


def test_record_write_is_scoped_per_run_id(project):
    integrity.record_write(project, "run-one", "phase: p1\n")
    integrity.record_write(project, "run-two", "phase: p2\n")

    with pytest.raises(integrity.RunTamperedError):
        # run-two's frontmatter was never recorded/committed for run-one's id.
        integrity.verify(project, "run-one", "state/runs/run-one.md", "phase: p2\n")


def test_verify_raises_for_committed_forgery_whose_commit_subject_is_not_the_engines(project):
    """Someone hand-edits the run file and `git commit -am wip`: the content
    matches HEAD, but the commit was not made by the engine.
    """
    _write_and_commit_run_file(project, "state/runs/run-abcd.md", "phase: p5\ngate_passed: true\n", "wip")

    with pytest.raises(integrity.RunTamperedError, match="wip"):
        integrity.verify(project, "run-abcd", "state/runs/run-abcd.md", "phase: p5\ngate_passed: true\n")


def test_verify_raises_when_the_engine_subject_belongs_to_another_run(project):
    _write_and_commit_run_file(project, "state/runs/run-abcd.md", "phase: p5\n", "chore(ccpr): run-other start")

    with pytest.raises(integrity.RunTamperedError):
        integrity.verify(project, "run-abcd", "state/runs/run-abcd.md", "phase: p5\n")


def test_verify_accepts_a_close_commit_subject_with_a_body(project):
    _write_and_commit_run_file(
        project, "state/runs/run-abcd.md", "phase: p5\n", "chore(ccpr): run-abcd close\n\nresult: done"
    )

    integrity.verify(project, "run-abcd", "state/runs/run-abcd.md", "phase: p5\n")


def test_verify_raises_for_a_hand_merged_conflict_on_the_run_file(project):
    """A merge commit that resolves a conflict on the run file is not an engine commit."""
    path = "state/runs/run-abcd.md"
    _write_and_commit_run_file(project, path, "phase: p1\n", "chore(ccpr): run-abcd start")
    git(project, "checkout", "-q", "-b", "side")
    _write_and_commit_run_file(project, path, "phase: p2\n", "chore(ccpr): run-abcd boundary")
    git(project, "checkout", "-q", "-")
    _write_and_commit_run_file(project, path, "phase: p3\n", "chore(ccpr): run-abcd boundary")
    subprocess.run(["git", "-C", str(project), "merge", "side"], capture_output=True)  # conflicts
    (project / path).write_text(_run_file_text("phase: p9\n"))
    git(project, "add", "--", path)
    git(project, "commit", "-q", "-m", "Merge branch 'side'")

    with pytest.raises(integrity.RunTamperedError, match="Merge branch"):
        integrity.verify(project, "run-abcd", path, "phase: p9\n")


def test_verify_accepts_a_fast_forwarded_teammate_commit(project):
    path = "state/runs/run-abcd.md"
    git(project, "checkout", "-q", "-b", "teammate")
    _write_and_commit_run_file(project, path, "phase: p5\n", "chore(ccpr): run-abcd start")
    git(project, "checkout", "-q", "-")
    git(project, "merge", "-q", "--ff-only", "teammate")

    integrity.verify(project, "run-abcd", path, "phase: p5\n")
