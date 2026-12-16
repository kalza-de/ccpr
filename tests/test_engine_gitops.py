"""Tests for the minimal git plumbing the engine uses to commit run
files: `git -C <root> ...` invocations only, never `shell=True`.
"""

import io
import subprocess
import sys

import pytest

from _git_operation_helpers import OPERATION_NAMES, add_conflicting_branches, start_stopped_operation
from ccpr.engine import gitops


def _git(root, *args):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout


def _init_repo(root):
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Test")
    return root


def test_is_git_repo_true_for_a_git_checkout(tmp_path):
    repo = _init_repo(tmp_path / "repo")

    assert gitops.is_git_repo(repo) is True


def test_is_git_repo_false_for_a_plain_directory(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()

    assert gitops.is_git_repo(plain) is False


def test_is_git_repo_false_for_a_bare_repository_and_for_the_inside_of_dot_git(tmp_path):
    # A project root is a working tree: neither a bare repo nor `.git/` itself can hold one.
    bare = tmp_path / "bare.git"
    _git(tmp_path, "init", "-q", "--bare", str(bare))
    repo = _init_repo(tmp_path / "repo")

    assert gitops.is_git_repo(bare) is False
    assert gitops.is_git_repo(repo / ".git") is False


def test_is_git_repo_stays_true_for_a_subdirectory_a_linked_worktree_and_a_submodule_checkout(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "sub").mkdir()
    (repo / "sub" / "f.txt").write_text("x\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    _git(repo, "worktree", "add", "-q", str(tmp_path / "wt"))
    lib = _init_repo(tmp_path / "lib")
    (lib / "l.txt").write_text("l\n")
    _git(lib, "add", "-A")
    _git(lib, "commit", "-q", "-m", "lib")
    _git(repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(lib), "vendor")

    assert gitops.is_git_repo(repo / "sub") is True
    assert gitops.is_git_repo(tmp_path / "wt") is True
    assert gitops.is_git_repo(repo / "vendor") is True


def test_rev_parse_head_returns_the_current_commit(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "f.txt").write_text("x\n")
    _git(repo, "add", "f.txt")
    _git(repo, "commit", "-q", "-m", "base")

    sha = gitops.rev_parse_head(repo)

    assert sha == _git(repo, "rev-parse", "HEAD").strip()


def test_run_returns_git_stdout_without_surrounding_whitespace(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "f.txt").write_text("x\n")
    _git(repo, "add", "f.txt")
    _git(repo, "commit", "-q", "-m", "base")
    raw = _git(repo, "rev-parse", "HEAD")
    assert raw.endswith("\n")

    result = gitops.run(repo, ["rev-parse", "HEAD"])

    assert result == raw.strip()
    assert result == result.strip()


def test_current_branch_names_the_branch_even_when_a_tag_on_another_commit_has_the_same_name(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "f.txt").write_text("x\n")
    _git(repo, "add", "f.txt")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "tag", "sprint/x")
    _git(repo, "checkout", "-q", "-b", "sprint/x")
    (repo / "g.txt").write_text("y\n")
    _git(repo, "add", "g.txt")
    _git(repo, "commit", "-q", "-m", "tip")

    assert gitops.current_branch(repo) == "sprint/x"


def test_ensure_not_on_item_branch_refuses_even_when_a_tag_on_another_commit_has_the_same_name(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "f.txt").write_text("x\n")
    _git(repo, "add", "f.txt")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "tag", "item/x")
    _git(repo, "checkout", "-q", "-b", "item/x")
    (repo / "g.txt").write_text("y\n")
    _git(repo, "add", "g.txt")
    _git(repo, "commit", "-q", "-m", "tip")

    with pytest.raises(gitops.ItemBranchCheckedOutError):
        gitops.ensure_not_on_item_branch(repo)


def test_ensure_not_on_run_branch_refuses_even_when_a_tag_on_another_commit_has_the_same_name(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "f.txt").write_text("x\n")
    _git(repo, "add", "f.txt")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "tag", "run/x")
    _git(repo, "checkout", "-q", "-b", "run/x")
    (repo / "g.txt").write_text("y\n")
    _git(repo, "add", "g.txt")
    _git(repo, "commit", "-q", "-m", "tip")

    with pytest.raises(gitops.RunBranchCheckedOutError, match=r"branch run/x checked out"):
        gitops.ensure_not_on_run_branch(repo)


def test_ensure_not_on_run_branch_leaves_other_branches_a_detached_head_and_a_non_repository_alone(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "f.txt").write_text("x\n")
    _git(repo, "add", "f.txt")
    _git(repo, "commit", "-q", "-m", "base")
    plain = tmp_path / "plain"
    plain.mkdir()

    for branch in ("sprint/x", "item/x", "running/x", "feature/run/x"):
        _git(repo, "checkout", "-q", "-b", branch)
        gitops.ensure_not_on_run_branch(repo)
    _git(repo, "checkout", "-q", "--detach")
    gitops.ensure_not_on_run_branch(repo)
    gitops.ensure_not_on_run_branch(plain)


def test_rev_parse_head_raises_git_error_when_not_a_repo(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()

    with pytest.raises(gitops.GitError):
        gitops.rev_parse_head(plain)


def test_common_dir_resolves_to_an_absolute_dot_git(tmp_path):
    repo = _init_repo(tmp_path / "repo")

    result = gitops.common_dir(repo)

    assert result == (repo / ".git").resolve()


def test_common_dir_raises_git_error_when_not_a_repo(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()

    with pytest.raises(gitops.GitError):
        gitops.common_dir(plain)


def test_commit_only_commits_exactly_the_given_path(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    target = repo / "state" / "run.md"
    target.parent.mkdir(parents=True)
    target.write_text("content\n")

    gitops.commit_only(repo, "state/run.md", "chore(ccpr): test commit")

    log = _git(repo, "log", "--oneline").strip()
    assert log == log  # sanity: exactly one line
    assert len(log.splitlines()) == 1
    assert "test commit" in log
    show = _git(repo, "show", "--stat", "HEAD")
    assert "state/run.md" in show


def test_commit_only_leaves_unrelated_staged_change_staged(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    unrelated = repo / "unrelated.txt"
    unrelated.write_text("base\n")
    _git(repo, "add", "unrelated.txt")
    _git(repo, "commit", "-q", "-m", "base")

    unrelated.write_text("staged-change\n")
    _git(repo, "add", "unrelated.txt")

    target = repo / "state" / "run.md"
    target.parent.mkdir(parents=True)
    target.write_text("content\n")

    gitops.commit_only(repo, "state/run.md", "chore(ccpr): boundary")

    status = _git(repo, "status", "--porcelain")
    assert "M  unrelated.txt" in status


def test_commit_only_leaves_unrelated_unstaged_change_unstaged(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    unrelated = repo / "unrelated.txt"
    unrelated.write_text("base\n")
    _git(repo, "add", "unrelated.txt")
    _git(repo, "commit", "-q", "-m", "base")

    unrelated.write_text("unstaged-change\n")

    target = repo / "state" / "run.md"
    target.parent.mkdir(parents=True)
    target.write_text("content\n")

    gitops.commit_only(repo, "state/run.md", "chore(ccpr): boundary")

    status = _git(repo, "status", "--porcelain")
    assert " M unrelated.txt" in status


def test_commit_only_commits_a_deletion(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    target = repo / "state" / "run.md"
    target.parent.mkdir(parents=True)
    target.write_text("content\n")
    gitops.commit_only(repo, "state/run.md", "chore(ccpr): create")

    target.unlink()
    gitops.commit_only(repo, "state/run.md", "chore(ccpr): delete")

    status = _git(repo, "status", "--porcelain")
    assert status.strip() == ""
    show = _git(repo, "show", "--stat", "HEAD")
    assert "1 deletion" in show or "deletion(-)" in show


def test_commit_only_raises_git_error_when_not_a_repo(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "f.txt").write_text("x\n")

    with pytest.raises(gitops.GitError):
        gitops.commit_only(plain, "f.txt", "chore(ccpr): test")


def test_show_head_content_returns_the_committed_blob(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    target = repo / "state" / "run.md"
    target.parent.mkdir(parents=True)
    target.write_text("committed content\n")
    _git(repo, "add", "state/run.md")
    _git(repo, "commit", "-q", "-m", "add run.md")

    assert gitops.show_head_content(repo, "state/run.md") == "committed content\n"


def test_show_head_content_returns_none_for_a_path_never_committed(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    target = repo / "state" / "run.md"
    target.parent.mkdir(parents=True)
    target.write_text("uncommitted\n")

    assert gitops.show_head_content(repo, "state/run.md") is None


def test_show_head_content_returns_none_when_head_has_no_commits_yet(tmp_path):
    repo = _init_repo(tmp_path / "repo")

    assert gitops.show_head_content(repo, "state/run.md") is None


def test_show_head_content_reflects_the_last_committed_version_not_the_working_tree(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    target = repo / "state" / "run.md"
    target.parent.mkdir(parents=True)
    target.write_text("v1\n")
    _git(repo, "add", "state/run.md")
    _git(repo, "commit", "-q", "-m", "v1")
    target.write_text("v2 uncommitted\n")

    assert gitops.show_head_content(repo, "state/run.md") == "v1\n"


# ---------------------------------------------------------------------------
# replace refs must never influence an engine git call
# ---------------------------------------------------------------------------


def _commit_file(repo, name, content, message):
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(content)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD").strip()


def test_changed_paths_ignores_a_replace_ref_hiding_a_change(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    reviewed = _commit_file(repo, "app.py", "v1\n", "reviewed")
    unreviewed = _commit_file(repo, "app.py", "v2\n", "unreviewed change")
    _git(repo, "checkout", "-q", "-b", "decoy", reviewed)
    decoy = _commit_file(repo, ".ccpr-state/note.yml", "a: 1\n", "state only")
    _git(repo, "replace", "-f", unreviewed, decoy)

    assert gitops.changed_paths(repo, reviewed, unreviewed) == ["app.py"]


def test_is_ancestor_ignores_a_replace_ref_forging_history(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    _commit_file(repo, "app.py", "v1\n", "root")
    tip = _commit_file(repo, "app.py", "v2\n", "tip")
    _git(repo, "checkout", "-q", "--orphan", "other")
    _git(repo, "rm", "-rfq", ".")
    foreign = _commit_file(repo, "other.txt", "x\n", "foreign root")
    _git(repo, "checkout", "-q", "-b", "decoy", foreign)
    decoy = _commit_file(repo, "decoy.txt", "y\n", "child of the foreign commit")
    _git(repo, "replace", "-f", tip, decoy)

    assert gitops.is_ancestor(repo, foreign, tip) is False


def _repo_with_tracked(tmp_path, *names):
    repo = _init_repo(tmp_path / "repo")
    for name in names:
        (repo / name).write_text("a\n")
    _git(repo, "add", "--", *names)
    _git(repo, "commit", "-q", "-m", "base")
    return repo


def _fail_commits_with_a_hook(repo):
    hooks = repo / ".git" / "hooks"
    _git(repo, "config", "core.hooksPath", str(hooks))
    hook = hooks / "pre-commit"
    hook.write_text("#!/bin/sh\necho hookrejected >&2\nexit 1\n")
    hook.chmod(0o755)


def test_a_failed_commit_unstages_the_path_so_the_index_is_back_at_head(tmp_path):
    repo = _repo_with_tracked(tmp_path, "main.txt")
    (repo / "main.txt").write_text("b\n")
    _fail_commits_with_a_hook(repo)

    with pytest.raises(gitops.GitError, match="hookrejected"):
        gitops.commit_only(repo, "main.txt", "msg")

    assert (repo / "main.txt").read_text() == "b\n"
    assert _git(repo, "diff", "--cached", "--name-only") == ""
    assert _git(repo, "status", "--porcelain").splitlines() == [" M main.txt"]


def test_an_interrupted_commit_unstages_the_path(tmp_path, monkeypatch):
    repo = _repo_with_tracked(tmp_path, "main.txt")
    (repo / "main.txt").write_text("b\n")
    real = gitops.run_literal

    def _interrupt_the_commit(repo_root, args):
        if args[0] == "commit":
            raise KeyboardInterrupt
        return real(repo_root, args)

    monkeypatch.setattr(gitops, "run_literal", _interrupt_the_commit)

    with pytest.raises(KeyboardInterrupt):
        gitops.commit_only(repo, "main.txt", "msg")

    assert _git(repo, "diff", "--cached", "--name-only") == ""


def test_an_interrupted_commit_with_a_failing_reset_names_a_non_utf8_path_escaped(tmp_path, monkeypatch):
    raw = io.BytesIO()
    strict_stderr = io.TextIOWrapper(raw, encoding="utf-8", errors="strict", write_through=True)
    monkeypatch.setattr(sys, "stderr", strict_stderr)

    def _interrupt_the_commit(repo_root, args):
        raise KeyboardInterrupt

    def _failing_reset(command, **kwargs):
        return subprocess.CompletedProcess(command, 1, stdout="", stderr="reset failed")

    monkeypatch.setattr(gitops, "run_literal", _interrupt_the_commit)
    monkeypatch.setattr(gitops, "run_git", _failing_reset)

    with pytest.raises(KeyboardInterrupt):
        gitops._commit_only_paths(tmp_path, "msg", ["a\udcffb.txt"])

    assert "git reset -- a\\xffb.txt" in raw.getvalue().decode("utf-8")


def test_a_path_with_a_space_and_a_non_ascii_character_is_committed(tmp_path):
    repo = _repo_with_tracked(tmp_path, "main.txt")
    (repo / "grüne [datei].txt").write_text("g\n")

    gitops.commit_only(repo, "grüne [datei].txt", "msg")

    assert _git(repo, "-c", "core.quotepath=off", "ls-files") == "grüne [datei].txt\nmain.txt\n"


# -- git must be idle before the engine writes (IC-122) ------------------------------


def _conflicting_repo(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    add_conflicting_branches(repo)
    return repo


@pytest.mark.parametrize("operation", list(OPERATION_NAMES))
def test_ensure_git_idle_names_the_operation_and_the_fix_while_git_is_stopped_in_the_middle_of_one(tmp_path, operation):
    repo = _conflicting_repo(tmp_path)
    start_stopped_operation(repo, operation)

    with pytest.raises(gitops.GitOperationInProgressError) as caught:
        gitops.ensure_git_idle(repo)

    message = str(caught.value)
    assert f"a {OPERATION_NAMES[operation]} is in progress" in message
    assert "--continue" in message and "--abort" in message
    assert "ccpr writes nothing until then" in message


def test_ensure_git_idle_passes_on_a_quiet_repo_and_outside_a_repo(tmp_path):
    repo = _conflicting_repo(tmp_path)
    plain = tmp_path / "plain"
    plain.mkdir()

    gitops.ensure_git_idle(repo)
    gitops.ensure_git_idle(plain)


def test_ensure_git_idle_sees_an_operation_started_in_a_linked_worktree(tmp_path):
    repo = _conflicting_repo(tmp_path)
    _git(repo, "worktree", "add", "-q", str(tmp_path / "wt"), "-b", "wt-branch")
    subprocess.run(["git", "-C", str(tmp_path / "wt"), "merge", "other"], capture_output=True)

    with pytest.raises(gitops.GitOperationInProgressError):
        gitops.ensure_git_idle(tmp_path / "wt")
    gitops.ensure_git_idle(repo)  # the main checkout is not in the middle of anything


def test_ensure_git_idle_refuses_on_a_leftover_index_lock_and_names_the_fix(tmp_path):
    repo = _conflicting_repo(tmp_path)
    lock = repo / ".git" / "index.lock"
    lock.write_text("")

    with pytest.raises(gitops.GitIndexLockedError) as caught:
        gitops.ensure_git_idle(repo)

    assert str(lock) in str(caught.value)
    assert "If no git process is running, the human deletes it" in str(caught.value)
    assert lock.exists()  # never deleted automatically

    lock.unlink()
    gitops.ensure_git_idle(repo)


def test_commit_only_refuses_during_a_merge_before_staging_anything(tmp_path):
    repo = _conflicting_repo(tmp_path)
    start_stopped_operation(repo, "merge")
    (repo / "state").mkdir()
    (repo / "state" / "run.md").write_text("content\n")
    staged_before = _git(repo, "ls-files", "-s")

    with pytest.raises(gitops.GitOperationInProgressError):
        gitops.commit_only(repo, "state/run.md", "chore(ccpr): boundary")

    assert _git(repo, "ls-files", "-s") == staged_before


def test_a_commit_that_fails_on_a_lock_appearing_midway_reports_the_named_lock(tmp_path, monkeypatch):
    repo = _init_repo(tmp_path / "repo")
    (repo / "run.md").write_text("content\n")
    lock = repo / ".git" / "index.lock"
    original_run_literal = gitops.run_literal

    def lock_then_run(repo_root, args):
        lock.write_text("")  # a git process took the lock after the precondition check
        return original_run_literal(repo_root, args)

    monkeypatch.setattr(gitops, "run_literal", lock_then_run)

    with pytest.raises(gitops.GitIndexLockedError) as caught:
        gitops.commit_only(repo, "run.md", "chore(ccpr): boundary")

    assert "git index is locked" in str(caught.value)


@pytest.mark.parametrize("no_paths", [[], iter(())])
def test_uncommitted_paths_of_no_paths_is_empty_not_the_whole_repository(tmp_path, no_paths):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "dirty.txt").write_text("x\n")

    assert gitops.uncommitted_paths(tmp_path, no_paths) == []


def test_ensure_not_on_sprint_branch_refuses_even_when_a_tag_on_another_commit_has_the_same_name(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "f.txt").write_text("x\n")
    _git(repo, "add", "f.txt")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "tag", "sprint/x")
    _git(repo, "checkout", "-q", "-b", "sprint/x")
    (repo / "g.txt").write_text("y\n")
    _git(repo, "add", "g.txt")
    _git(repo, "commit", "-q", "-m", "tip")

    with pytest.raises(gitops.SprintBranchCheckedOutError, match=r"branch sprint/x checked out"):
        gitops.ensure_not_on_sprint_branch(repo)


def test_ensure_not_on_sprint_branch_leaves_other_branches_a_detached_head_and_a_non_repository_alone(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "f.txt").write_text("x\n")
    _git(repo, "add", "f.txt")
    _git(repo, "commit", "-q", "-m", "base")
    plain = tmp_path / "plain"
    plain.mkdir()

    for branch in ("run/x", "item/x", "sprinting/x", "feature/sprint/x"):
        _git(repo, "checkout", "-q", "-b", branch)
        gitops.ensure_not_on_sprint_branch(repo)
    _git(repo, "checkout", "-q", "--detach")
    gitops.ensure_not_on_sprint_branch(repo)
    gitops.ensure_not_on_sprint_branch(plain)


def test_ensure_valid_branch_name_refuses_a_name_git_rejects_and_accepts_a_valid_one(tmp_path):
    repo = _init_repo(tmp_path / "repo")

    gitops.ensure_valid_branch_name(repo, "sprint/APP-Sprint-1")
    with pytest.raises(gitops.GitError, match="not a valid branch name"):
        gitops.ensure_valid_branch_name(repo, "sprint/A..B")


def test_sprint_branch_turns_a_tab_in_the_sprint_name_into_a_hyphen():
    assert gitops.sprint_branch("APP Sprint\t3") == "sprint/APP-Sprint-3"


def test_sprint_branch_turns_a_run_of_several_spaces_into_one_hyphen():
    assert gitops.sprint_branch("APP  Sprint   3") == "sprint/APP-Sprint-3"


# ---------------------------------------------------------------------------
# a backslash is a file name character: `a\b.md` is not `a/b.md`
# ---------------------------------------------------------------------------


def _repo_with_backslash_and_slash_files(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "a").mkdir()
    (repo / "a\\b.md").write_text("backslash\n")
    (repo / "a" / "b.md").write_text("slash\n")
    _git(repo, "add", "--", "a\\b.md", "a/b.md")
    _git(repo, "commit", "-q", "-m", "both")
    return repo


def test_uncommitted_paths_sees_an_edit_of_a_name_with_a_backslash(tmp_path):
    repo = _repo_with_backslash_and_slash_files(tmp_path)
    (repo / "a\\b.md").write_text("edited\n")

    assert gitops.uncommitted_paths(repo, ["a\\b.md"]) == ["a\\b.md"]


def test_uncommitted_paths_of_a_name_with_a_backslash_ignores_an_edit_of_its_look_alike(tmp_path):
    repo = _repo_with_backslash_and_slash_files(tmp_path)
    (repo / "a" / "b.md").write_text("edited\n")

    assert gitops.uncommitted_paths(repo, ["a\\b.md"]) == []


def _committed_files(repo):
    return set(_git(repo, "show", "--name-only", "--format=", "HEAD").split("\n")) - {""}


def test_commit_paths_commits_the_name_with_a_backslash_and_not_its_look_alike(tmp_path):
    repo = _repo_with_backslash_and_slash_files(tmp_path)
    (repo / "a\\b.md").write_text("edited backslash\n")
    (repo / "a" / "b.md").write_text("edited slash\n")

    gitops.commit_paths(repo, ["a\\b.md"], "chore(ccpr): test")

    assert _committed_files(repo) == {'"a\\\\b.md"'}
    assert _git(repo, "status", "--porcelain").strip() == "M a/b.md"


def test_commit_changes_commits_the_name_with_a_backslash_and_not_its_look_alike(tmp_path):
    repo = _repo_with_backslash_and_slash_files(tmp_path)
    (repo / "a\\b.md").write_text("edited backslash\n")
    (repo / "a" / "b.md").write_text("edited slash\n")

    changed = gitops.commit_changes(repo, ["a\\b.md"], "chore(ccpr): test")

    assert changed == ["a\\b.md"]
    assert _committed_files(repo) == {'"a\\\\b.md"'}
    assert _git(repo, "status", "--porcelain").strip() == "M a/b.md"


def test_show_head_content_of_a_name_with_a_backslash_is_that_files_content(tmp_path):
    repo = _repo_with_backslash_and_slash_files(tmp_path)

    assert gitops.show_head_content(repo, "a\\b.md") == "backslash\n"


def test_last_commit_subject_of_a_name_with_a_backslash_is_that_files_subject(tmp_path):
    repo = _repo_with_backslash_and_slash_files(tmp_path)
    (repo / "a" / "b.md").write_text("edited slash\n")
    _git(repo, "commit", "-q", "-am", "touch the slash file only")

    assert gitops.last_commit_subject(repo, "a\\b.md") == "both"
