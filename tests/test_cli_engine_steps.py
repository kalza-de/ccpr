"""Tests for `ccpr step done` and `ccpr outcome`."""

from _cli_engine_test_helpers import make_project, run_ccpr


def test_step_done_marks_the_step_and_advances_next_action(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")

    result = run_ccpr(project_root, "step", "done", "investigate")

    assert result.returncode == 0

    status = run_ccpr(project_root, "next")
    assert "record an outcome" in status.stdout.lower()


def test_step_done_for_a_step_outside_the_current_phase_is_rejected(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")

    result = run_ccpr(project_root, "step", "done", "implement")  # belongs to a later phase

    assert result.returncode == 1
    assert "implement" in result.stderr


def test_step_done_twice_for_the_same_step_is_rejected(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")
    run_ccpr(project_root, "step", "done", "investigate")

    result = run_ccpr(project_root, "step", "done", "investigate")

    assert result.returncode == 1
    assert "already done" in result.stderr.lower()


def test_outcome_before_steps_done_is_rejected(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")

    result = run_ccpr(project_root, "outcome", "bug")

    assert result.returncode == 1


def test_outcome_records_a_declared_option(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")
    run_ccpr(project_root, "step", "done", "investigate")

    result = run_ccpr(project_root, "outcome", "bug")

    assert result.returncode == 0
    status = run_ccpr(project_root, "next")
    assert "gate" in status.stdout.lower()


def test_outcome_with_an_undeclared_option_is_rejected(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")
    run_ccpr(project_root, "step", "done", "investigate")

    result = run_ccpr(project_root, "outcome", "not-a-real-outcome")

    assert result.returncode == 1
    assert "not-a-real-outcome" in result.stderr
