"""Tests for `ccpr.engine.integrity`: tamper detection for run files.

Defense in depth alongside the state guard (`hooks/state_guard.py`,
which denies `Write`/`Edit`/`Bash` writes to `.ccpr-state/runs/**` at
the tool-call layer): even if a write somehow bypasses that guard, the
engine itself must refuse to trust a run file whose content it cannot
account for. See `ccpr.engine.integrity`'s module docstring: `HEAD` is the
only trust anchor, and only the YAML frontmatter text is in scope, never the
free-form body.
"""

import subprocess
import warnings

import pytest

from ccpr.engine import gitops, integrity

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


def _write_and_commit_run_file(project_root, relative_path, frontmatter_text, message, body="Handover notes.\n"):
    path = project_root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_run_file_text(frontmatter_text, body=body))
    git(project_root, "add", "--", relative_path)
    git(project_root, "commit", "-q", "-m", message)


def test_verify_accepts_frontmatter_matching_the_committed_head(project):
    _write_and_commit_run_file(project, "state/runs/run-abcd.md", "phase: p5\n", "chore(ccpr): run-abcd start")

    integrity.verify(project, "run-abcd", "state/runs/run-abcd.md", "phase: p5\n")


def test_verify_raises_for_a_run_file_that_differs_from_the_last_commit_and_names_the_way_out(project):
    _write_and_commit_run_file(project, "state/runs/run-abcd.md", "phase: p5\n", "chore(ccpr): run-abcd start")

    with pytest.raises(integrity.RunTamperedError) as excinfo:
        integrity.verify(project, "run-abcd", "state/runs/run-abcd.md", "phase: p5\ngate_passed: true\n")

    message = str(excinfo.value)
    assert "state/runs/run-abcd.md differs from the last commit" in message
    assert "git diff -- state/runs/run-abcd.md" in message
    assert "git checkout -- state/runs/run-abcd.md" in message
    assert "human" in message  # the Bash guard blocks .ccpr-state for the agent: the human runs the commands


def test_verify_raises_for_a_run_file_that_was_never_committed_and_says_so(project):
    with pytest.raises(integrity.RunTamperedError) as excinfo:
        integrity.verify(project, "run-never", "state/runs/run-never.md", "phase: p5\n")

    assert "state/runs/run-never.md is not committed" in str(excinfo.value)
    assert "human" in str(excinfo.value)


def test_verify_raises_for_a_hand_edit_of_a_previously_committed_run_file(project):
    _write_and_commit_run_file(project, "state/runs/run-abcd.md", "phase: p5\n", "chore(ccpr): run-abcd start")
    _write_and_commit_run_file(project, "state/runs/run-abcd.md", "phase: p6\n", "chore(ccpr): run-abcd gate-pass")

    with pytest.raises(integrity.RunTamperedError):
        integrity.verify(project, "run-abcd", "state/runs/run-abcd.md", "phase: p5\n")  # an older version is no witness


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
    """The write side's YAML text (`yaml.safe_dump()`) always ends in `\\n`, the
    read side's (`extract_frontmatter().text`) never does; without normalizing
    both the same way every legitimate read would look tampered.
    """
    _write_and_commit_run_file(project, "state/runs/run-abcd.md", "phase: p5\n", "chore(ccpr): run-abcd start")

    integrity.verify(project, "run-abcd", "state/runs/run-abcd.md", "phase: p5")  # no trailing newline


RUN_PATH = "state/runs/run-abcd.md"


def _verify_collecting_warnings(project):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        integrity.verify(project, "run-abcd", RUN_PATH, "phase: p5\n")
    return [w for w in caught if issubclass(w.category, integrity.UnverifiedRunCommitWarning)]


def test_verify_accepts_but_warns_when_the_head_commit_subject_is_not_the_engines(project):
    """A human `git commit -am` can legitimately sweep an engine-modified run
    file into a non-engine commit, so the content is accepted; the warning
    tells the reader who committed it.
    """
    _write_and_commit_run_file(project, RUN_PATH, "phase: p5\n", "wip")

    caught = _verify_collecting_warnings(project)

    assert len(caught) == 1
    assert "'wip'" in str(caught[0].message)


def test_verify_warns_when_the_engine_subject_belongs_to_another_run(project):
    _write_and_commit_run_file(project, RUN_PATH, "phase: p5\n", "chore(ccpr): run-other start")

    assert len(_verify_collecting_warnings(project)) == 1


def test_verify_keeps_warning_on_every_read_until_the_engine_commits_the_file(project):
    """A hook usually reads first and its stderr is not seen; the warning must
    survive until a CLI command can show it, so a read does not silence it.
    """
    _write_and_commit_run_file(project, RUN_PATH, "phase: p5\n", "wip")

    assert len(_verify_collecting_warnings(project)) == 1
    assert len(_verify_collecting_warnings(project)) == 1

    _write_and_commit_run_file(project, RUN_PATH, "phase: p5\n", "chore(ccpr): run-abcd step-done", body="next\n")

    assert _verify_collecting_warnings(project) == []


def test_verify_never_raises_when_warnings_are_errors(project):
    _write_and_commit_run_file(project, RUN_PATH, "phase: p5\n", "wip")

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        integrity.verify(project, "run-abcd", RUN_PATH, "phase: p5\n")


def test_verify_does_not_warn_for_an_engine_close_subject_with_a_body(project):
    _write_and_commit_run_file(project, RUN_PATH, "phase: p5\n", "chore(ccpr): run-abcd close\n\nresult: done")

    assert _verify_collecting_warnings(project) == []


def test_verify_warns_for_a_hand_merged_conflict_on_the_run_file(project):
    """A merge commit that resolved a conflict on the run file is not an engine commit."""
    _write_and_commit_run_file(project, RUN_PATH, "phase: p1\n", "chore(ccpr): run-abcd start")
    git(project, "checkout", "-q", "-b", "side")
    _write_and_commit_run_file(project, RUN_PATH, "phase: p2\n", "chore(ccpr): run-abcd boundary")
    git(project, "checkout", "-q", "-")
    _write_and_commit_run_file(project, RUN_PATH, "phase: p3\n", "chore(ccpr): run-abcd boundary")
    subprocess.run(["git", "-C", str(project), "merge", "side"], capture_output=True)  # conflicts
    (project / RUN_PATH).write_text(_run_file_text("phase: p5\n"))
    git(project, "add", "--", RUN_PATH)
    git(project, "commit", "-q", "-m", "Merge branch 'side'")

    caught = _verify_collecting_warnings(project)

    assert len(caught) == 1
    assert "Merge branch" in str(caught[0].message)


def test_verify_does_not_warn_for_a_fast_forwarded_teammate_commit(project):
    git(project, "checkout", "-q", "-b", "teammate")
    _write_and_commit_run_file(project, RUN_PATH, "phase: p5\n", "chore(ccpr): run-abcd start")
    git(project, "checkout", "-q", "-")
    git(project, "merge", "-q", "--ff-only", "teammate")

    assert _verify_collecting_warnings(project) == []


def test_verify_still_raises_for_a_forgery_that_matches_nothing_committed(project):
    _write_and_commit_run_file(project, RUN_PATH, "phase: p5\n", "wip")

    with pytest.raises(integrity.RunTamperedError):
        integrity.verify(project, "run-abcd", RUN_PATH, "phase: p5\ngate_passed: true\n")


def test_last_commit_subject_treats_glob_characters_in_the_path_literally(project):
    _write_and_commit_run_file(project, "state/runs/run-[a]*.md", "phase: p5\n", "chore(ccpr): run-x start")
    _write_and_commit_run_file(project, "state/runs/run-ab.md", "phase: p5\n", "other")

    assert gitops.last_commit_subject(project, "state/runs/run-[a]*.md") == "chore(ccpr): run-x start"


def test_last_commit_subject_is_none_in_a_repository_without_commits(tmp_path):
    root = init_repo(tmp_path / "empty")

    assert gitops.last_commit_subject(root, RUN_PATH) is None
