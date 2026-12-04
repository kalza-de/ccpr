"""A worktree in `.ccpr-worktrees/` leaves the main checkout clean: `git status`, `has_uncommitted_changes` and the
content comparison of `unchanged` / `read-only` do not see it, while a worktree git does not ignore is seen.
"""

from ccpr.engine import gitops, readonly

from _cli_engine_test_helpers import git, make_project
from _run_worktree_test_helpers import commit_file, project as run_project, start, worktree_of
from _sprint_worktree_test_helpers import KEYED_CONFIG, started_sprint


def _main_checkout_is_clean(root):
    assert git(root, "status", "--porcelain") == ""
    assert not gitops.has_uncommitted_changes(root)


def test_an_open_worktree_run_leaves_the_main_checkout_clean(tmp_path):
    root = run_project(tmp_path)

    run_id = start(root)["run"]

    assert worktree_of(root, run_id).is_dir()
    _main_checkout_is_clean(root)


def test_an_open_sprint_leaves_the_main_checkout_clean(tmp_path):
    root, _run_id, worktree = started_sprint(tmp_path)

    assert worktree.is_dir()
    _main_checkout_is_clean(root)


def test_a_changed_file_in_the_worktree_does_not_dirty_the_main_checkout(tmp_path):
    root = run_project(tmp_path)
    run_id = start(root)["run"]

    (worktree_of(root, run_id) / "wip.txt").write_text("work in progress\n", encoding="utf-8")
    commit_file(worktree_of(root, run_id), "done.txt", "done\n")

    _main_checkout_is_clean(root)


def test_the_content_comparison_of_a_gate_in_the_main_checkout_ignores_the_worktree(tmp_path):
    root = run_project(tmp_path)
    base = readonly.compute_content_base(root)
    run_id = start(root)["run"]
    (worktree_of(root, run_id) / "wip.txt").write_text("work in progress\n", encoding="utf-8")

    changed = readonly.changed_paths(root, base, ["."])

    assert not [path for path in changed if path.startswith(".ccpr-worktrees")]


def test_a_nested_worktree_that_git_does_not_ignore_is_an_uncommitted_change(tmp_path):
    root = make_project(tmp_path, config=KEYED_CONFIG, ignore_worktrees=False)
    git(root, "worktree", "add", "-q", "-b", "elsewhere", str(root / ".ccpr-worktrees" / "x"))

    assert gitops.has_uncommitted_changes(root)
    assert ".ccpr-worktrees/" in git(root, "status", "--porcelain")
