"""What a cleanup commit on the integration branch does to the `landed` check of a run in a worktree that was
started before it: removed release and publication logs count as changes the run branch lacks, removed review,
retro, triage and test environment reports do not (other runs commit those themselves). The way out is
`ccpr runs land`.
"""

import pytest
from _cleanup_test_helpers import run_file_text, run_path
from _cli_engine_test_helpers import git
from _run_worktree_test_helpers import commit_file, project, start, worktree_of
from ccpr.engine import cleanup, landing, runs


def _run_started_after(tmp_path, closed_run_files):
    root = project(tmp_path, setup=None)
    commit_file(root, run_path("release-aaaa"), run_file_text("release-aaaa"))
    for name in closed_run_files:
        commit_file(root, name, "report\n")
    run_id = start(root)["run"]
    return root, run_id, runs.load_run(root, run_id)


def test_a_cleanup_that_removes_a_release_log_makes_the_run_not_landed_and_runs_land_fixes_it(tmp_path):
    root, run_id, run_state = _run_started_after(tmp_path, [".ccpr-docs/releases/release-aaaa-close.md"])
    assert landing.not_landed_reason(root, run_state) is None
    cleanup.remove(root, cleanup.plan(root))

    reason = landing.not_landed_reason(root, run_state)

    assert reason is not None and "run `ccpr runs land`" in reason
    landing.land(root, run_state)
    assert landing.not_landed_reason(root, run_state) is None
    assert not (worktree_of(root, run_id) / ".ccpr-docs/releases/release-aaaa-close.md").exists()


@pytest.mark.parametrize(
    "report",
    [
        ".ccpr-docs/reviews/release-aaaa-review.md",
        ".ccpr-docs/bugfix/release-aaaa-triage.md",
        ".ccpr-docs/retros/release-aaaa-retro-0.md",
        ".ccpr-docs/test-env/release-aaaa-test-env.md",
    ],
)
def test_a_cleanup_that_removes_only_reports_other_runs_commit_themselves_leaves_the_run_landed(tmp_path, report):
    root, _run_id, run_state = _run_started_after(tmp_path, [report])
    removed = cleanup.plan(root)
    assert report in removed.reports
    cleanup.remove(root, removed)
    assert git(root, "ls-files", report) == ""

    assert landing.not_landed_reason(root, run_state) is None
