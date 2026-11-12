"""The review range of a run through the real CLI (`ccpr status`): the commits that are the run's own.
A run without a worktree keeps `run_base..HEAD`; a run in a worktree reviews `<integration>..run/<run id>`,
so what other runs land on the integration branch, or a pull brings in, is not in it (ADR 0013, cases 1 and 2).
"""

import json

from _cli_engine_test_helpers import git, run_ccpr
from _run_worktree_test_helpers import project as _project, start as _start, worktree_of as _wt


def _commit_in(tree, name):
    (tree / name).write_text(f"{name}\n", encoding="utf-8")
    git(tree, "add", name)
    git(tree, "commit", "-q", "-m", f"add {name}")


def _range(root, run_id):
    result = run_ccpr(root, "status", "--run", run_id, "--json")
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["review_range"]


def _subjects(root, review_range):
    out = git(root, "log", "--format=%s", f"{review_range['base']}..{review_range['head']}")
    return out.splitlines()


def test_a_run_without_a_worktree_keeps_run_base_to_head(tmp_path):
    root = _project(tmp_path)
    started = _start(root, "plain")
    _commit_in(root, "own.txt")

    review_range = _range(root, started["run"])

    assert review_range == {"base": started["run_base"], "head": "HEAD"}
    assert _subjects(root, review_range) == ["add own.txt", f"chore(ccpr): {started['run']} start"]


def test_a_run_in_a_worktree_reviews_its_own_branch_against_the_integration_branch(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root)["run"]
    _commit_in(_wt(root, run_id), "own.txt")

    review_range = _range(root, run_id)

    assert review_range == {"base": "refs/heads/main", "head": f"refs/heads/run/{run_id}"}
    assert _subjects(root, review_range) == ["add own.txt"]


def test_another_run_landing_on_the_integration_branch_in_between_is_not_in_the_range(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root)["run"]
    _commit_in(_wt(root, run_id), "own.txt")
    other = _start(root, "plain")["run"]
    _commit_in(root, "other-runs-code.txt")
    git(root, "commit", "--allow-empty", "-q", "-m", f"chore(ccpr): {other} close")

    review_range = _range(root, run_id)

    assert _subjects(root, review_range) == ["add own.txt"]
    diff = git(root, "diff", "--name-only", f"{review_range['base']}...{review_range['head']}").split()
    assert diff == ["own.txt"]


def test_a_pull_of_the_integration_branch_during_the_run_is_not_in_the_range(tmp_path):
    root = _project(tmp_path)
    origin = tmp_path / "origin.git"
    git(tmp_path, "clone", "-q", "--bare", str(root), str(origin))
    git(root, "remote", "add", "origin", str(origin))
    run_id = _start(root)["run"]
    _commit_in(_wt(root, run_id), "own.txt")
    git(root, "push", "-q", "origin", "main")
    other_clone = tmp_path / "other-clone"
    git(tmp_path, "clone", "-q", str(origin), str(other_clone))
    git(other_clone, "config", "user.email", "o@example.com")
    git(other_clone, "config", "user.name", "O")
    _commit_in(other_clone, "pulled.txt")
    git(other_clone, "push", "-q", "origin", "HEAD:main")
    git(root, "pull", "-q", "--ff-only", "origin", "main")

    review_range = _range(root, run_id)

    assert (root / "pulled.txt").exists()
    assert _subjects(root, review_range) == ["add own.txt"]


def test_status_prints_the_range_in_plain_output_right_after_the_worktree_line(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root)["run"]

    lines = run_ccpr(root, "status", "--run", run_id).stdout.splitlines()

    index = next(i for i, line in enumerate(lines) if line.startswith("worktree:"))
    assert lines[index + 1] == f"review range: refs/heads/main..refs/heads/run/{run_id}"


def test_status_prints_the_range_of_a_run_without_a_worktree_as_run_base_to_head(tmp_path):
    root = _project(tmp_path)
    started = _start(root, "plain")

    lines = run_ccpr(root, "status", "--run", started["run"]).stdout.splitlines()

    index = next(i for i, line in enumerate(lines) if line.startswith("run base:"))
    assert lines[index + 1] == f"review range: {started['run_base']}..HEAD"


def test_status_of_a_worktree_run_fails_clearly_on_a_detached_head_of_the_main_checkout(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root)["run"]
    git(root, "checkout", "-q", "--detach")

    result = run_ccpr(root, "status", "--run", run_id)

    assert result.returncode != 0
    assert "detached HEAD" in result.stderr
    assert "Traceback" not in result.stderr


def test_status_of_a_worktree_run_fails_clearly_when_the_run_branch_is_gone(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root)["run"]
    git(root, "worktree", "remove", "--force", str(_wt(root, run_id)))
    git(root, "branch", "-D", f"run/{run_id}")

    result = run_ccpr(root, "status", "--run", run_id)

    assert result.returncode != 0
    assert f"run/{run_id}" in result.stderr and "does not exist" in result.stderr
    assert "Traceback" not in result.stderr


def test_status_of_a_worktree_run_names_the_integration_branch_whatever_it_is_called(tmp_path):
    root = _project(tmp_path)
    git(root, "checkout", "-q", "-b", "develop")
    run_id = _start(root)["run"]

    assert _range(root, run_id)["base"] == "refs/heads/develop"
