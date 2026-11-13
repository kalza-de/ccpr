"""Engine-level checks of `ccpr.engine.landing` that a real git fixture cannot reach through the CLI."""

import pytest

from ccpr.engine import landing, runs

from _cli_engine_test_helpers import git
from _run_worktree_test_helpers import commit_file, project, start, worktree_of


def _started(tmp_path):
    root = project(tmp_path, setup=None)
    run_id = start(root)["run"]
    return root, run_id, runs.load_run(root, run_id)


def test_a_protected_change_that_only_shows_after_the_merge_is_refused_and_the_merge_stays(tmp_path, monkeypatch):
    root, run_id, run_state = _started(tmp_path)
    commit_file(root, "other.txt", "other\n")
    real = landing._protected_changes
    calls = []

    def second_look_finds_one(project_root, run_range):
        calls.append(1)
        return real(project_root, run_range) if len(calls) == 1 else [("a" * 40, "ccpr.config.yml", True)]

    monkeypatch.setattr(landing, "_protected_changes", second_look_finds_one)

    with pytest.raises(landing.LandingError, match="aaaaaaa ccpr.config.yml"):
        landing.land(root, run_state)

    assert len(calls) == 2
    assert (
        git(worktree_of(root, run_id), "log", "-1", "--format=%s").strip() == f"Merge branch 'main' into run/{run_id}"
    )
