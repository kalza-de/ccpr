"""A writing `ccpr` command refuses to run while the main checkout has an `item/*`
branch checked out: the engine commits its state on whatever branch is checked
out. Ordinary branches and linked worktrees stay supported.
"""

import json
import subprocess

from _cli_engine_test_helpers import git, make_project, run_ccpr


def _head(root):
    return git(root, "rev-parse", "HEAD").strip()


def _project_with_sprint_item(tmp_path):
    project_root = make_project(tmp_path)
    assert run_ccpr(project_root, "sprint", "list").returncode == 0
    added = run_ccpr(project_root, "item", "add", "--title", "t", "--type", "task", "--priority", "medium", "--json")
    assert added.returncode == 0, added.stderr
    return project_root, json.loads(added.stdout)["fields"]["id"]


def test_a_writing_command_refuses_on_an_item_branch_and_commits_nothing(tmp_path):
    project_root, item = _project_with_sprint_item(tmp_path)
    git(project_root, "checkout", "-q", "-b", "item/" + item)
    before = _head(project_root)

    result = run_ccpr(project_root, "item", "set", item, "--title", "changed")

    assert result.returncode == 1
    assert str(project_root.resolve()) in result.stderr
    assert "main checkout" in result.stderr and "item/" + item in result.stderr
    assert "never in an item's worktree" not in result.stderr
    assert _head(project_root) == before
    assert "changed" not in run_ccpr(project_root, "item", "show", item).stdout


def test_read_only_commands_still_work_on_an_item_branch(tmp_path):
    project_root, item = _project_with_sprint_item(tmp_path)
    git(project_root, "checkout", "-q", "-b", "item/" + item)

    assert run_ccpr(project_root, "item", "show", item).returncode == 0
    assert run_ccpr(project_root, "item", "list").returncode == 0
    assert run_ccpr(project_root, "sprint", "list").returncode == 0


def test_a_writing_command_works_on_an_ordinary_branch_and_on_a_detached_head(tmp_path):
    project_root, item = _project_with_sprint_item(tmp_path)

    git(project_root, "checkout", "-q", "-b", "feature/item-notes")
    assert run_ccpr(project_root, "item", "set", item, "--title", "one").returncode == 0
    git(project_root, "checkout", "-q", "--detach")
    assert run_ccpr(project_root, "item", "set", item, "--title", "two").returncode == 0


def test_ccpr_run_against_an_item_worktree_acts_on_the_main_checkout_and_commits_nothing_on_the_item_branch(tmp_path):
    # The reviewer's discriminator: `cd <worktree> && ccpr item set <id> ...`.
    # The project root is the main checkout, so the write lands there.
    project_root, item = _project_with_sprint_item(tmp_path)
    worktree = tmp_path / "wt"
    git(project_root, "worktree", "add", "-q", "-b", "item/" + item, str(worktree), "HEAD")
    before_worktree, before_main = _head(worktree), _head(project_root)

    result = run_ccpr(project_root, "item", "set", item, "--title", "from the worktree", "--project", str(worktree))

    assert result.returncode == 0, result.stderr
    assert _head(worktree) == before_worktree
    assert _head(project_root) != before_main
    assert "from the worktree" in run_ccpr(project_root, "item", "show", item).stdout


def test_a_linked_worktree_on_another_branch_stays_supported(tmp_path):
    project_root, item = _project_with_sprint_item(tmp_path)
    worktree = tmp_path / "wt"
    git(project_root, "worktree", "add", "-q", "-b", "scratch", str(worktree), "HEAD")

    before_main = _head(project_root)

    result = run_ccpr(project_root, "item", "set", item, "--title", "ok", "--project", str(worktree))

    assert result.returncode == 0, result.stderr
    assert _head(project_root) != before_main
    assert subprocess.run(
        ["git", "-C", str(project_root), "log", "-1", "--format=%s"], capture_output=True, text=True
    ).stdout.startswith("chore(ccpr)")
