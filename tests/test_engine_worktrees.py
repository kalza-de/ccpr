"""`prepare_item_worktree` on real git repositories: the four cases of an item's
worktree (none, branch only, foreign occupant, both), and `run_setup`.
"""

import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from ccpr.engine import gitops, sprintrun, worktrees
from ccpr.engine.worktrees import WorktreeError, WorktreeSetupError, prepare_item_worktree, run_setup

from _cli_engine_test_helpers import commit_all, git, init_repo

ITEM = "IC-1"


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "base.txt").write_text("base\n", encoding="utf-8")
    (root / ".gitignore").write_text("setup-ran\nseen\nargv\nshell-ran\n", encoding="utf-8")
    commit_all(root, "base")
    return root


def _wt(project, item=ITEM):
    return worktrees.worktrees_dir(project) / item


def _commit(root, name, text, message):
    (Path(root) / name).write_text(text, encoding="utf-8")
    git(root, "add", name)
    git(root, "commit", "-q", "-m", message)


def _integration(project):
    return gitops.current_branch(project)


def _head(root):
    return git(root, "rev-parse", "HEAD").strip()


def _item_branch_with_commit(project, name="item.txt"):
    """Branch item/IC-1 one commit ahead of the base; the main checkout stays on its branch."""
    integration = _integration(project)
    git(project, "checkout", "-q", "-b", f"item/{ITEM}")
    _commit(project, name, "item\n", "feat: item work")
    git(project, "checkout", "-q", integration)


def _registered_paths(project):
    out = git(project, "worktree", "list", "--porcelain")
    return [Path(line.split(" ", 1)[1]).resolve() for line in out.splitlines() if line.startswith("worktree ")]


def test_the_worktree_path_the_runner_names_is_the_one_the_command_creates_for_a_symlinked_project(project, tmp_path):
    link = tmp_path / "linked-project"
    link.symlink_to(project)

    result = prepare_item_worktree(link, ITEM)

    assert sprintrun.item_worktree(link, ITEM) == result.worktree
    assert sprintrun.item_worktree(link, ITEM) == str(worktrees.worktrees_dir(link) / ITEM)


# -- case 1: neither branch nor worktree -----------------------------------


def test_a_new_item_gets_a_worktree_on_a_new_branch_from_the_integration_branch(project):
    result = prepare_item_worktree(project, ITEM)

    assert Path(result.worktree) == _wt(project)
    assert result.branch == f"item/{ITEM}"
    assert result.integration_branch == _integration(project)
    assert result.created is True and result.rebased is False
    assert gitops.current_branch(_wt(project)) == f"item/{ITEM}"
    assert _head(_wt(project)) == _head(project)
    assert result.commits == []
    assert result.setup is None


def test_the_worktrees_directory_is_inside_the_project(project, tmp_path):
    link = tmp_path / "linked-project"
    link.symlink_to(project)

    prepare_item_worktree(project, ITEM)

    assert worktrees.worktrees_dir(project) == project.resolve() / ".ccpr-worktrees"
    assert worktrees.worktrees_dir(link) == project.resolve() / ".ccpr-worktrees"
    assert _wt(project).parent == project / ".ccpr-worktrees"
    assert not (project.parent / "project.worktrees").exists()
    assert _wt(project).resolve() in _registered_paths(project)


# -- case 2: the branch exists, the worktree does not ----------------------


def test_an_existing_branch_without_a_worktree_is_checked_out_and_rebased(project):
    _item_branch_with_commit(project)
    _commit(project, "later.txt", "later\n", "feat: integration moved on")
    old_item_head = git(project, "rev-parse", f"item/{ITEM}").strip()

    result = prepare_item_worktree(project, ITEM)

    assert result.created is True and result.rebased is True
    assert (_wt(project) / "later.txt").exists() and (_wt(project) / "item.txt").exists()
    assert [c["subject"] for c in result.commits] == ["feat: item work"]
    assert result.commits[0]["hash"] == _head(_wt(project)) != old_item_head


def test_an_existing_branch_already_on_the_integration_branch_is_not_rebased(project):
    _item_branch_with_commit(project)

    result = prepare_item_worktree(project, ITEM)

    assert result.created is True and result.rebased is False


def test_a_conflict_when_rebasing_a_fresh_checkout_aborts_and_leaves_the_branch(project):
    _item_branch_with_commit(project, name="clash.txt")
    _commit(project, "clash.txt", "integration\n", "feat: same file")
    before = git(project, "rev-parse", f"item/{ITEM}").strip()

    with pytest.raises(WorktreeError, match="clash.txt"):
        prepare_item_worktree(project, ITEM)

    assert git(project, "rev-parse", f"item/{ITEM}").strip() == before


def _tag_named_like_the_integration_branch_on_an_older_commit(project):
    older = _head(project)
    _commit(project, "later.txt", "later\n", "feat: integration moved on")
    git(project, "tag", _integration(project), older)
    return older


def test_a_tag_named_like_the_integration_branch_does_not_become_the_base_of_a_new_branch(project):
    _tag_named_like_the_integration_branch_on_an_older_commit(project)

    prepare_item_worktree(project, ITEM)

    assert _head(_wt(project)) == _head(project)


def test_a_tag_named_like_the_integration_branch_does_not_change_rebase_or_commit_list(project):
    integration = _integration(project)
    older = _tag_named_like_the_integration_branch_on_an_older_commit(project)
    git(project, "branch", f"item/{ITEM}", older)
    git(project, "checkout", "-q", f"item/{ITEM}")
    _commit(project, "item.txt", "item\n", "feat: item work")
    git(project, "switch", "-q", integration)

    result = prepare_item_worktree(project, ITEM)

    assert result.rebased is True
    assert [c["subject"] for c in result.commits] == ["feat: item work"]


def test_a_failing_worktree_listing_refuses_with_gits_error_and_creates_nothing(project, monkeypatch):
    real_run_git = gitops.run_git

    def failing_listing(argv, **kwargs):
        if argv[3:5] == ["worktree", "list"]:
            return subprocess.CompletedProcess(argv, 128, stdout=b"", stderr=b"fatal: listing is broken\nmore\n")
        return real_run_git(argv, **kwargs)

    monkeypatch.setattr(gitops, "run_git", failing_listing)

    with pytest.raises(WorktreeError) as caught:
        prepare_item_worktree(project, ITEM)

    assert str(caught.value) == "cannot list the git worktrees: fatal: listing is broken"
    assert not _wt(project).exists()
    assert not gitops.branch_exists(project, f"item/{ITEM}")


# -- case 3: something else is at the worktree path ------------------------


def test_a_branch_line_before_any_worktree_line_is_not_taken_for_a_checkout(project, monkeypatch):
    real = gitops.run_git

    def listing(argv, **kwargs):
        if "list" in argv:
            return subprocess.CompletedProcess(argv, 0, b"branch refs/heads/item/IC-1\0worktree /nowhere\0", b"")
        return real(argv, **kwargs)

    monkeypatch.setattr(gitops, "run_git", listing)

    assert worktrees._registered_worktrees(project) == {Path("/nowhere").resolve(): None}


def test_a_worktree_on_another_branch_at_the_path_is_refused_and_left_alone(project):
    git(project, "worktree", "add", "-q", "-b", "other", str(_wt(project)))

    with pytest.raises(WorktreeError) as caught:
        prepare_item_worktree(project, ITEM)

    message = str(caught.value)
    assert str(_wt(project)) in message and "other" in message
    assert gitops.current_branch(_wt(project)) == "other"
    assert not gitops.branch_exists(project, f"item/{ITEM}")


def test_a_detached_worktree_at_the_path_is_refused_and_says_so(project):
    git(project, "worktree", "add", "-q", "--detach", str(_wt(project)))

    with pytest.raises(WorktreeError, match="detached HEAD"):
        prepare_item_worktree(project, ITEM)

    assert not gitops.branch_exists(project, f"item/{ITEM}")


def test_a_directory_at_the_path_that_is_no_worktree_is_refused_and_untouched(project):
    _wt(project).mkdir(parents=True)
    (_wt(project) / "keep.txt").write_text("mine\n", encoding="utf-8")

    with pytest.raises(WorktreeError, match="not a git worktree"):
        prepare_item_worktree(project, ITEM)

    assert (_wt(project) / "keep.txt").read_text(encoding="utf-8") == "mine\n"
    assert not gitops.branch_exists(project, f"item/{ITEM}")


def test_a_file_at_the_path_is_refused(project):
    _wt(project).parent.mkdir(parents=True)
    _wt(project).write_text("a file\n", encoding="utf-8")

    with pytest.raises(WorktreeError, match="not a git worktree"):
        prepare_item_worktree(project, ITEM)


def test_an_empty_directory_at_the_path_gets_the_worktree(project):
    _wt(project).mkdir(parents=True)

    result = prepare_item_worktree(project, ITEM)

    assert result.created is True
    assert gitops.current_branch(_wt(project)) == f"item/{ITEM}"
    assert (_wt(project) / "base.txt").exists()


def test_an_empty_directory_at_the_path_gets_the_worktree_of_an_existing_branch(project):
    _item_branch_with_commit(project)
    _wt(project).mkdir(parents=True)

    result = prepare_item_worktree(project, ITEM)

    assert result.created is True
    assert (_wt(project) / "item.txt").exists()


def test_a_directory_at_the_path_is_refused_naming_the_path_and_its_entry_count(project):
    _wt(project).mkdir(parents=True)
    (_wt(project) / "keep.txt").write_text("mine\n", encoding="utf-8")

    with pytest.raises(WorktreeError) as caught:
        prepare_item_worktree(project, ITEM)

    assert f"{_wt(project)} exists but is not a git worktree (it is a directory with 1 entries)" in str(caught.value)


def test_a_file_at_the_path_is_refused_naming_the_path_and_that_it_is_a_file(project):
    _wt(project).parent.mkdir(parents=True)
    _wt(project).write_text("a file\n", encoding="utf-8")

    with pytest.raises(WorktreeError) as caught:
        prepare_item_worktree(project, ITEM)

    assert f"{_wt(project)} exists but is not a git worktree (it is a file)" in str(caught.value)


def test_a_symlink_to_a_directory_at_the_path_is_refused_as_a_file_not_counted_as_a_directory(project, tmp_path):
    target = tmp_path / "elsewhere"
    target.mkdir()
    (target / "keep.txt").write_text("mine\n", encoding="utf-8")
    _wt(project).parent.mkdir(parents=True)
    _wt(project).symlink_to(target, target_is_directory=True)

    with pytest.raises(WorktreeError) as caught:
        prepare_item_worktree(project, ITEM)

    message = str(caught.value)
    assert f"{_wt(project)} exists but is not a git worktree (it is a file)" in message
    assert "directory with" not in message


def test_a_dangling_symlink_at_the_path_is_refused_as_a_file_and_nothing_is_created(project, tmp_path):
    _wt(project).parent.mkdir(parents=True)
    _wt(project).symlink_to(tmp_path / "missing-target")

    with pytest.raises(WorktreeError) as caught:
        prepare_item_worktree(project, ITEM)

    assert f"{_wt(project)} exists but is not a git worktree (it is a file)" in str(caught.value)
    assert _wt(project).is_symlink() and not _wt(project).exists()
    assert not gitops.branch_exists(project, f"item/{ITEM}")
    assert _registered_paths(project) == [project.resolve()]


def test_a_registered_worktree_whose_directory_is_gone_is_refused(project):
    prepare_item_worktree(project, ITEM)
    subprocess.run(["rm", "-rf", str(_wt(project))], check=True)

    with pytest.raises(WorktreeError, match="directory is missing"):
        prepare_item_worktree(project, ITEM)


def test_the_item_branch_checked_out_in_another_worktree_is_refused(project):
    other = project.parent / "elsewhere"
    git(project, "worktree", "add", "-q", "-b", f"item/{ITEM}", str(other))

    with pytest.raises(WorktreeError, match="checked out in another worktree"):
        prepare_item_worktree(project, ITEM)

    assert not _wt(project).exists()


def test_the_way_out_named_in_the_refusal_can_be_run_from_the_message(project):
    git(project, "worktree", "add", "-q", "-b", "other", str(_wt(project)))
    with pytest.raises(WorktreeError) as caught:
        prepare_item_worktree(project, ITEM)

    commands = re.findall(r"`([^`]+)`", str(caught.value))
    assert commands[0].startswith("git worktree remove")
    subprocess.run(shlex.split(commands[0]), cwd=project, check=True, capture_output=True)
    assert commands[1] == f"ccpr sprint worktree {ITEM}"
    assert prepare_item_worktree(project, ITEM).created is True


# -- case 4: both exist -----------------------------------------------------


def test_an_existing_clean_worktree_that_is_up_to_date_is_left_as_it_is(project):
    first = prepare_item_worktree(project, ITEM)
    head = _head(_wt(project))

    again = prepare_item_worktree(project, ITEM)

    assert again.created is False and again.rebased is False
    assert _head(_wt(project)) == head and again.worktree == first.worktree


def test_an_existing_clean_worktree_is_rebased_onto_the_integration_branch(project):
    prepare_item_worktree(project, ITEM)
    _commit(_wt(project), "item.txt", "item\n", "feat: item work")
    _commit(project, "later.txt", "later\n", "feat: integration moved on")
    old = _head(_wt(project))

    result = prepare_item_worktree(project, ITEM)

    assert result.created is False and result.rebased is True
    assert (_wt(project) / "later.txt").exists()
    assert result.commits == [{"hash": _head(_wt(project)), "subject": "feat: item work"}]
    assert result.commits[0]["hash"] != old


def test_commits_lists_the_item_commits_oldest_first(project):
    prepare_item_worktree(project, ITEM)
    _commit(_wt(project), "a.txt", "a\n", "feat: first")
    _commit(_wt(project), "b.txt", "b\n", "feat: second")

    result = prepare_item_worktree(project, ITEM)

    assert [c["subject"] for c in result.commits] == ["feat: first", "feat: second"]


@pytest.mark.parametrize("separator", ["\r", "\x0b", "\x0c", "\x1c", "\x85", "\u2028"])
def test_commits_keeps_a_subject_with_a_line_separator_character_whole(project, separator):
    prepare_item_worktree(project, ITEM)
    subject = f"feat: before{separator}after"
    _commit(_wt(project), "a.txt", "a\n", subject)
    _commit(_wt(project), "b.txt", "b\n", "feat: next")

    result = prepare_item_worktree(project, ITEM)

    assert [c["subject"] for c in result.commits] == [subject, "feat: next"]
    assert [c["hash"] for c in result.commits] == git(_wt(project), "log", "--reverse", "--format=%H").split()[1:]


def test_a_modified_tracked_file_makes_the_worktree_dirty_and_is_listed(project):
    prepare_item_worktree(project, ITEM)
    (_wt(project) / "base.txt").write_text("changed\n", encoding="utf-8")
    _commit(project, "later.txt", "later\n", "feat: integration moved on")
    head = _head(_wt(project))

    with pytest.raises(WorktreeError, match=r"uncommitted or untracked.*base\.txt"):
        prepare_item_worktree(project, ITEM)

    assert _head(_wt(project)) == head


def test_a_staged_rename_is_listed_by_its_new_path_without_the_origin_path_garbled_in(project):
    prepare_item_worktree(project, ITEM)
    git(_wt(project), "mv", "base.txt", "renamed.txt")

    with pytest.raises(WorktreeError) as caught:
        prepare_item_worktree(project, ITEM)

    listed = str(caught.value).split("uncommitted or untracked files: ", 1)[1]
    assert listed == "renamed.txt"


def test_an_unstaged_rename_is_listed_by_its_new_path_without_the_origin_path_garbled_in(project):
    prepare_item_worktree(project, ITEM)
    (_wt(project) / "base.txt").rename(_wt(project) / "renamed.txt")
    git(_wt(project), "add", "-N", "renamed.txt")
    assert git(_wt(project), "status", "--porcelain").splitlines() == [" R base.txt -> renamed.txt"]

    with pytest.raises(WorktreeError) as caught:
        prepare_item_worktree(project, ITEM)

    listed = str(caught.value).split("uncommitted or untracked files: ", 1)[1]
    assert listed == "renamed.txt"


def test_dirty_paths_with_a_carriage_return_or_vertical_tab_are_listed_whole(project):
    prepare_item_worktree(project, ITEM)
    (_wt(project) / "a\rb.txt").write_text("x\n", encoding="utf-8")
    (_wt(project) / "c\x0bd.txt").write_text("x\n", encoding="utf-8")

    with pytest.raises(WorktreeError) as caught:
        prepare_item_worktree(project, ITEM)

    listed = str(caught.value).split("uncommitted or untracked files: ", 1)[1]
    assert listed == r"a\x0db.txt, c\x0bd.txt"


def test_a_staged_copy_is_listed_by_its_new_path_without_the_origin_path_garbled_in(project):
    prepare_item_worktree(project, ITEM)
    base = "".join(f"line {i}\n" for i in range(20))
    (_wt(project) / "base.txt").write_text(base, encoding="utf-8")
    git(_wt(project), "add", "base.txt")
    git(_wt(project), "commit", "-q", "-m", "feat: longer base")
    git(_wt(project), "config", "status.renames", "copies")
    (_wt(project) / "copy.txt").write_text(base, encoding="utf-8")
    (_wt(project) / "base.txt").write_text(base + "more\n", encoding="utf-8")
    git(_wt(project), "add", "-A")
    assert git(_wt(project), "status", "--porcelain").splitlines()[1].startswith("C ")

    with pytest.raises(WorktreeError) as caught:
        prepare_item_worktree(project, ITEM)

    listed = str(caught.value).split("uncommitted or untracked files: ", 1)[1]
    assert listed == "base.txt, copy.txt"


def test_an_untracked_file_counts_as_dirty(project):
    prepare_item_worktree(project, ITEM)
    (_wt(project) / "scratch.txt").write_text("x\n", encoding="utf-8")

    with pytest.raises(WorktreeError, match=r"scratch\.txt"):
        prepare_item_worktree(project, ITEM)


def test_a_rebase_conflict_is_aborted_and_names_the_files(project):
    prepare_item_worktree(project, ITEM)
    _commit(_wt(project), "clash.txt", "item\n", "feat: item work")
    _commit(project, "clash.txt", "integration\n", "feat: same file")
    head = _head(_wt(project))

    with pytest.raises(WorktreeError) as caught:
        prepare_item_worktree(project, ITEM)

    assert "clash.txt" in str(caught.value) and "aborted" in str(caught.value)
    assert _head(_wt(project)) == head
    assert git(_wt(project), "status", "--porcelain") == ""
    git_dir = git(_wt(project), "rev-parse", "--git-dir").strip()
    assert not (Path(git_dir if os.path.isabs(git_dir) else _wt(project) / git_dir) / "rebase-merge").exists()


def test_a_rebase_that_fails_before_it_starts_leaves_the_branch_as_it_was_and_says_so(project):
    prepare_item_worktree(project, ITEM)
    _commit(_wt(project), "item.txt", "item\n", "feat: item work")
    _commit(project, "later.txt", "later\n", "feat: integration moved on")
    hook = project / ".git" / "hooks" / "pre-rebase"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\necho hook says no >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    head = _head(_wt(project))

    with pytest.raises(WorktreeError, match=r"onto .* failed: .*hook says no.*the branch is as it was") as caught:
        prepare_item_worktree(project, ITEM)

    assert "could not be aborted" not in str(caught.value)
    assert _head(_wt(project)) == head
    assert not _rebase_in_progress(_wt(project))


def _conflicting_item(project):
    prepare_item_worktree(project, ITEM)
    _commit(_wt(project), "clash.txt", "item\n", "feat: item work")
    _commit(project, "clash.txt", "integration\n", "feat: same file")


def _rebase_in_progress(worktree):
    git_dir = git(worktree, "rev-parse", "--git-dir").strip()
    return (Path(git_dir if os.path.isabs(git_dir) else Path(worktree) / git_dir) / "rebase-merge").exists()


def test_a_failing_conflict_listing_still_aborts_the_rebase_and_gives_git_s_reason(project, monkeypatch):
    _conflicting_item(project)
    head = _head(_wt(project))

    real_run_nul = gitops.run_nul

    def failing_conflict_listing(repo_root, args, **kwargs):
        if args[0] == "diff":
            raise gitops.GitError("listing failed")
        return real_run_nul(repo_root, args, **kwargs)

    monkeypatch.setattr(gitops, "run_nul", failing_conflict_listing)

    with pytest.raises(WorktreeError, match=r"onto .* failed: .*aborted and the branch is as it was"):
        prepare_item_worktree(project, ITEM)

    assert _head(_wt(project)) == head
    assert not _rebase_in_progress(_wt(project))


def test_a_failed_abort_is_not_reported_as_aborted_and_names_the_worktree(project, monkeypatch):
    _conflicting_item(project)
    real_run_git = gitops.run_git

    def abort_fails(argv, **kwargs):
        if argv[3:5] == ["rebase", "--abort"]:
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr="cannot abort\n")
        return real_run_git(argv, **kwargs)

    monkeypatch.setattr(gitops, "run_git", abort_fails)

    with pytest.raises(WorktreeError) as caught:
        prepare_item_worktree(project, ITEM)

    message = str(caught.value)
    assert "clash.txt" in message and str(_wt(project)) in message
    assert "could not be aborted" in message and "a human must finish" in message
    assert "the branch is as it was" not in message


def test_a_rebase_left_in_progress_at_the_old_head_is_not_reported_as_aborted(project, monkeypatch):
    prepare_item_worktree(project, ITEM)
    _commit(_wt(project), "item.txt", "item\n", "feat: item work")
    _commit(project, "later.txt", "later\n", "feat: integration moved on")
    stale = Path(git(_wt(project), "rev-parse", "--path-format=absolute", "--git-path", "rebase-merge").strip())
    hook = project / ".git" / "hooks" / "pre-rebase"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f"#!/bin/sh\nmkdir '{stale}'\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    real_run_git = gitops.run_git

    def abort_fails(argv, **kwargs):
        if argv[3:5] == ["rebase", "--abort"]:
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr="cannot abort\n")
        return real_run_git(argv, **kwargs)

    monkeypatch.setattr(gitops, "run_git", abort_fails)

    with pytest.raises(WorktreeError, match=r"could not be aborted") as caught:
        prepare_item_worktree(project, ITEM)

    assert "the branch is as it was" not in str(caught.value)


def test_an_abort_that_leaves_the_branch_at_another_head_is_not_reported_as_aborted(project, monkeypatch):
    _conflicting_item(project)
    real_run_git = gitops.run_git

    def abort_then_move_head(argv, **kwargs):
        result = real_run_git(argv, **kwargs)
        if argv[3:5] == ["rebase", "--abort"]:
            git(_wt(project), "reset", "-q", "--hard", "HEAD~1")
        return result

    monkeypatch.setattr(gitops, "run_git", abort_then_move_head)

    with pytest.raises(WorktreeError, match=r"could not be aborted") as caught:
        prepare_item_worktree(project, ITEM)

    assert "the branch is as it was" not in str(caught.value)


def test_a_long_list_of_dirty_paths_is_cut_with_a_count(project):
    prepare_item_worktree(project, ITEM)
    for number in range(25):
        (_wt(project) / f"scratch-{number:02}.txt").write_text("x\n", encoding="utf-8")

    with pytest.raises(WorktreeError, match=r"scratch-00\.txt.*\(and 5 more\)"):
        prepare_item_worktree(project, ITEM)


# -- the main checkout ------------------------------------------------------


def test_a_detached_head_in_the_main_checkout_is_refused(project):
    git(project, "checkout", "-q", "--detach")

    with pytest.raises(WorktreeError, match="detached HEAD"):
        prepare_item_worktree(project, ITEM)

    assert not _wt(project).exists()
    assert not gitops.branch_exists(project, f"item/{ITEM}")


def test_an_item_branch_checked_out_in_the_main_checkout_is_refused(project):
    git(project, "checkout", "-q", "-b", "item/IC-9")

    with pytest.raises(gitops.ItemBranchCheckedOutError, match=r"item/IC-9"):
        prepare_item_worktree(project, ITEM)

    assert not _wt(project).exists()


@pytest.mark.parametrize("bad", ["", "../x", "a/b", ".hidden", "a b", "x..y", "-n", "x.lock", "x.", "x\n"])
def test_an_item_id_that_is_no_safe_path_and_branch_name_is_refused(project, bad):
    with pytest.raises(WorktreeError, match="invalid item id"):
        prepare_item_worktree(project, bad)

    assert not worktrees.worktrees_dir(project).exists()


# -- setup ------------------------------------------------------------------

MARKER_SETUP = f'{sys.executable} -c \'import os; open("setup-ran", "a").write(os.getcwd() + chr(10))\''


def test_setup_runs_in_the_new_worktree_and_is_reported(project):
    result = prepare_item_worktree(project, ITEM, setup_command=MARKER_SETUP)

    lines = (_wt(project) / "setup-ran").read_text(encoding="utf-8").splitlines()
    assert [Path(line).resolve() for line in lines] == [_wt(project).resolve()]
    assert not (project / "setup-ran").exists()
    assert result.setup == {"command": MARKER_SETUP, "status": "ok"}


def test_setup_runs_again_on_an_existing_worktree(project):
    prepare_item_worktree(project, ITEM, setup_command=MARKER_SETUP)

    prepare_item_worktree(project, ITEM, setup_command=MARKER_SETUP)

    assert len((_wt(project) / "setup-ran").read_text(encoding="utf-8").splitlines()) == 2


def test_setup_runs_after_the_rebase_of_an_existing_branch(project):
    _item_branch_with_commit(project)
    command = f'{sys.executable} -c \'import os; open("seen", "w").write(str(os.path.exists("item.txt")))\''

    prepare_item_worktree(project, ITEM, setup_command=command)

    assert (_wt(project) / "seen").read_text(encoding="utf-8") == "True"


def test_without_a_setup_command_nothing_runs(project):
    result = prepare_item_worktree(project, ITEM, setup_command=None)

    assert result.setup is None
    assert sorted(p.name for p in _wt(project).iterdir() if p.name != ".git") == [".gitignore", "base.txt"]


def test_setup_is_not_run_when_the_worktree_is_refused(project):
    prepare_item_worktree(project, ITEM)
    (_wt(project) / "scratch.txt").write_text("x\n", encoding="utf-8")

    with pytest.raises(WorktreeError):
        prepare_item_worktree(project, ITEM, setup_command=MARKER_SETUP)

    assert not (_wt(project) / "setup-ran").exists()


def test_a_failing_setup_keeps_the_worktree_and_names_command_status_and_output(project):
    command = f"{sys.executable} -c 'import sys; print(\"boom line\"); sys.exit(7)'"

    with pytest.raises(WorktreeSetupError) as caught:
        prepare_item_worktree(project, ITEM, setup_command=command)

    message = str(caught.value)
    assert command in message and "exit status 7" in message and "boom line" in message
    assert gitops.current_branch(_wt(project)) == f"item/{ITEM}"


def test_a_failing_setup_with_non_utf8_output_names_status_and_the_escaped_output(project):
    command = f"{sys.executable} -c 'import sys; sys.stdout.buffer.write(b\"bad \\xff\\n\"); sys.exit(7)'"

    with pytest.raises(WorktreeSetupError) as caught:
        prepare_item_worktree(project, ITEM, setup_command=command)

    message = str(caught.value)
    assert "exit status 7" in message and "bad \\xff" in message


def test_a_failing_setup_without_output_names_only_command_and_status(project):
    command = f"{sys.executable} -c 'import sys; sys.exit(3)'"

    with pytest.raises(WorktreeSetupError) as caught:
        prepare_item_worktree(project, ITEM, setup_command=command)

    assert str(caught.value) == f"setup `{command}` failed in {_wt(project)} with exit status 3"


def test_only_the_last_lines_of_a_failing_setups_output_are_shown(project):
    command = f"{sys.executable} -c 'import sys; [print(\"line\", i) for i in range(100)]; sys.exit(1)'"

    with pytest.raises(WorktreeSetupError) as caught:
        prepare_item_worktree(project, ITEM, setup_command=command)

    shown = str(caught.value).splitlines()[1:]
    assert shown == [f"line {i}" for i in range(80, 100)]


def test_a_setup_that_times_out_keeps_the_worktree_and_names_the_command(project):
    command = f"{sys.executable} -c 'import time; time.sleep(30)'"

    with pytest.raises(WorktreeSetupError, match=r"timed out") as caught:
        prepare_item_worktree(project, ITEM, setup_command=command, setup_timeout=0.3)

    assert command in str(caught.value)
    assert _wt(project).is_dir()


@pytest.mark.parametrize(
    ("command", "reason"),
    [("echo 'open", "could not parse: No closing quotation"), ("", "empty command"), ("   ", "empty command")],
)
def test_an_unparsable_or_empty_setup_fails_naming_it(project, command, reason):
    with pytest.raises(WorktreeSetupError) as caught:
        prepare_item_worktree(project, ITEM, setup_command=command)

    assert str(caught.value) == f"setup `{command}` could not run in {_wt(project)}: {reason}"
    assert _wt(project).is_dir()


def test_a_setup_command_that_cannot_be_started_fails(project):
    with pytest.raises(WorktreeSetupError, match=r"could not run"):
        prepare_item_worktree(project, ITEM, setup_command="/nonexistent/program --flag")


def test_setup_is_run_without_a_shell(project):
    command = f'{sys.executable} -c \'import sys; open("argv", "w").write(repr(sys.argv[1:]))\' ; touch shell-ran && x'

    prepare_item_worktree(project, ITEM, setup_command=command)

    assert not (_wt(project) / "shell-ran").exists()
    assert (_wt(project) / "argv").read_text(encoding="utf-8") == repr([";", "touch", "shell-ran", "&&", "x"])


def test_run_setup_works_on_any_worktree_path(tmp_path):
    directory = tmp_path / "anywhere"
    directory.mkdir()

    status = run_setup(directory, MARKER_SETUP)

    assert status == {"command": MARKER_SETUP, "status": "ok"}
    assert (directory / "setup-ran").exists()


def test_the_default_setup_timeout_is_the_gates_command_timeout():
    from ccpr.engine import gate

    assert worktrees.DEFAULT_SETUP_TIMEOUT_SECONDS == gate.DEFAULT_COMMAND_TIMEOUT_SECONDS


def test_importing_worktrees_does_not_import_the_gate():
    code = "import sys, ccpr.engine.worktrees; sys.exit(1 if 'ccpr.engine.gate' in sys.modules else 0)"

    result = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)

    assert result.returncode == 0, result.stderr


def test_importing_worktrees_does_not_import_the_sprint_runner():
    code = "import sys, ccpr.engine.worktrees; sys.exit(1 if 'ccpr.engine.sprintrun' in sys.modules else 0)"

    result = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)

    assert result.returncode == 0, result.stderr


def test_importing_the_runs_engine_in_a_fresh_interpreter_succeeds_and_pulls_in_worktrees_without_the_sprint_runner():
    code = (
        "import sys, ccpr.engine.runs; "
        "sys.exit(0 if 'ccpr.engine.worktrees' in sys.modules and 'ccpr.engine.sprintrun' not in sys.modules else 1)"
    )

    result = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)

    assert result.returncode == 0, result.stderr


def test_an_item_worktree_is_refused_when_the_worktrees_directory_is_not_ignored_and_nothing_is_created(tmp_path):
    root = init_repo(tmp_path / "unignored", ignore_worktrees=False)
    (root / "base.txt").write_text("base\n", encoding="utf-8")
    commit_all(root, "base")
    branches = git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads")

    with pytest.raises(WorktreeError, match=r"`ccpr init`.*\.gitignore"):
        prepare_item_worktree(root, ITEM)

    assert git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads") == branches
    assert not (root / ".ccpr-worktrees").exists()


def test_a_run_worktree_is_refused_when_the_worktrees_directory_is_not_ignored_and_nothing_is_created(tmp_path):
    root = init_repo(tmp_path / "unignored", ignore_worktrees=False)
    (root / "base.txt").write_text("base\n", encoding="utf-8")
    commit_all(root, "base")

    with pytest.raises(WorktreeError, match=r"`ccpr init`.*\.gitignore"):
        worktrees.create_run_worktree(root, "change-ab12")

    assert not (root / ".ccpr-worktrees").exists()
    assert not gitops.branch_exists(root, "run/change-ab12")


def test_a_worktrees_directory_ignored_by_a_gitignore_line_is_accepted(tmp_path):
    root = init_repo(tmp_path / "ignored-by-gitignore", ignore_worktrees=False)
    (root / ".gitignore").write_text(".ccpr-worktrees/\n", encoding="utf-8")
    commit_all(root, "ignore the worktrees")

    created = worktrees.create_run_worktree(root, "change-ab12")

    assert Path(created.worktree).is_dir()
