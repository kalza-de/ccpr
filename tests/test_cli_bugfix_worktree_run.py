"""The shipped `bugfix` recipe builds in a worktree: a run with a real regression test written and committed
there reaches its definition of done in the worktree, runs the command criteria there and closes with a merge
commit; output of the `tests` command that git does not ignore fails the implicit `landed` criterion.
"""

import json
import sys


from _bugfix_recipe_test_helpers import (
    finish_landing_phase,
    finish_retro_phase,
    make_real_project,
    reach_dod_due,
    reach_fix_phase,
    reach_retro_phase,
    judge,
    write_sections,
)
from _cli_engine_test_helpers import git, run_ccpr, run_step_done
from _run_worktree_test_helpers import branches, commit_file, commits, worktree_of

REGRESSION_TEST = "def test_the_bug_is_gone():\n    assert 1 + 1 == 2\n"
DOD_ARGS = ("gate", "--judge", "dod[0]=pass", "--judge", "dod[2]=pass", "--non-interactive", "--json")


def _recording_tests_command(tmp_path):
    """A `tests` command that appends its working directory to `cwd.log` (outside the project)."""
    log = tmp_path / "cwd.log"
    script = tmp_path / "record_cwd.py"
    script.write_text(f"import os\nopen({str(log)!r}, 'a').write(os.getcwd() + '\\n')\n", encoding="utf-8")
    return f"{sys.executable} {script}", log


def _start(root):
    return json.loads(run_ccpr(root, "runs", "start", "bugfix", "--json").stdout)["run"]


def _fix_in_worktree(root, run_id):
    tree = worktree_of(root, run_id)
    commit_file(tree, "tests/test_regression.py", REGRESSION_TEST, "test: the bug")
    commit_file(tree, "fix.txt", "the fix\n", "fix: the bug")


def test_a_bugfix_run_reaches_its_dod_in_the_worktree_and_closes_with_a_merge_commit(tmp_path):
    command, log = _recording_tests_command(tmp_path)
    root = make_real_project(tmp_path, tests_command=command)
    run_id = _start(root)
    tree = worktree_of(root, run_id)
    reach_fix_phase(root, run_id)
    _fix_in_worktree(root, run_id)
    reach_retro_phase(root, run_id)
    finish_retro_phase(root, run_id)
    finish_landing_phase(root)
    own = git(tree, "rev-parse", "HEAD").strip()
    before = git(root, "rev-parse", "HEAD").strip()
    assert set(log.read_text(encoding="utf-8").splitlines()) == {str(tree.resolve())}
    log.write_text("", encoding="utf-8")

    closed = run_ccpr(root, *DOD_ARGS)

    assert closed.returncode == 0, closed.stdout
    report = json.loads(closed.stdout)
    assert report["verdict"] == "passed"
    assert {c["id"]: c["status"] for c in report["criteria"]}["landed"] == "pass"
    assert log.read_text(encoding="utf-8").splitlines() == [str(tree.resolve())]
    merge_subject, merge_parents = commits(root)[1]
    assert merge_subject == f"Merge branch 'run/{run_id}' into main"
    assert merge_parents == [before, own]
    assert (root / "tests" / "test_regression.py").read_text(encoding="utf-8") == REGRESSION_TEST
    assert not tree.exists()
    assert f"run/{run_id}" not in branches(root)


def _tests_command_writing_output_once_marked(tmp_path):
    """A `tests` command that writes `build-output.txt` into its working directory once `write-output` exists."""
    script = tmp_path / "write_output.py"
    script.write_text(
        "import os\nif os.path.exists('write-output'):\n    open('build-output.txt', 'w').write('out')\n",
        encoding="utf-8",
    )
    return f"{sys.executable} {script}"


def _dod_gate_after_the_tests_command_wrote_its_output(tmp_path, ignore_output):
    root = make_real_project(tmp_path, tests_command=_tests_command_writing_output_once_marked(tmp_path))
    run_id = _start(root)
    reach_fix_phase(root, run_id)
    _fix_in_worktree(root, run_id)
    reach_dod_due(root, run_id)
    tree = worktree_of(root, run_id)
    commit_file(tree, "write-output", "", "make the tests write output")
    if ignore_output:
        commit_file(tree, ".gitignore", "build-output.txt\n", "ignore the output")
    return root, run_id, run_ccpr(root, *DOD_ARGS)


def test_output_of_the_tests_command_that_git_does_not_ignore_fails_the_dod_by_landed(tmp_path):
    root, run_id, gate = _dod_gate_after_the_tests_command_wrote_its_output(tmp_path, ignore_output=False)

    assert gate.returncode == 1
    criteria = {c["id"]: c for c in json.loads(gate.stdout)["criteria"]}
    assert criteria["dod[1]"]["status"] == "pass"
    assert criteria["landed"]["status"] == "fail"
    assert "build-output.txt" in criteria["landed"]["detail"]
    assert worktree_of(root, run_id).is_dir() and f"run/{run_id}" in branches(root)


def test_output_of_the_tests_command_that_git_ignores_leaves_the_dod_passing(tmp_path):
    root, run_id, gate = _dod_gate_after_the_tests_command_wrote_its_output(tmp_path, ignore_output=True)

    assert gate.returncode == 0, gate.stdout
    assert not worktree_of(root, run_id).exists()
    assert f"run/{run_id}" not in branches(root)


def test_a_bugfix_run_ended_at_triage_with_uncommitted_work_in_the_worktree_leaves_the_worktree_and_names_it(tmp_path):
    root = make_real_project(tmp_path)
    run_id = _start(root)
    tree = worktree_of(root, run_id)
    (tree / "scratch.txt").write_text("not committed\n", encoding="utf-8")
    write_sections(root, f".ccpr-docs/bugfix/{run_id}-triage.md", ["Reproduction", "Root Cause", "Classification"])
    assert run_step_done(root, "reproduce").returncode == 0
    assert run_ccpr(root, "outcome", "not_reproducible").returncode == 0

    gate = judge(root, "exit[1]")

    assert gate.returncode == 0, gate.stdout
    closed = json.loads(gate.stdout)["worktree_close"]
    assert closed["worktree_removed"] is False and closed["left"]
    assert tree.is_dir() and f"run/{run_id}" in branches(root)


def test_runs_start_of_bugfix_in_a_project_without_commands_setup_warns_about_the_environment(tmp_path):
    root = make_real_project(tmp_path)

    started = run_ccpr(root, "runs", "start", "bugfix", "--json")

    assert started.returncode == 0, started.stderr
    run_id = json.loads(started.stdout)["run"]
    assert json.loads(started.stdout)["warning"] == (
        f"the worktree {worktree_of(root, run_id)} has no environment of its own: this project has no "
        "commands.setup -- if its tests need one (e.g. a virtual environment), add commands.setup with "
        "`ccpr config write`"
    )
