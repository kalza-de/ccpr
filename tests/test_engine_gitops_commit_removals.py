"""`gitops.commit_removals`: delete files and commit exactly those deletions, in
one commit, with no argument-list limit; a failed commit puts back the files this
call deleted and only those.
"""

import pytest
from _engine_test_helpers import commit_all, git, init_repo
from ccpr.engine import gitops


def _write(root, rel, text="x\n"):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _head_files(root):
    return set(git(root, "ls-tree", "-r", "--name-only", "HEAD").split("\n")) - {""}


@pytest.fixture
def repo(tmp_path):
    root = init_repo(tmp_path / "repo")
    _write(root, "keep.txt")
    commit_all(root, "initial")
    return root


def _count_commits(root):
    return int(git(root, "rev-list", "--count", "HEAD"))


def test_many_paths_go_in_one_commit_without_argument_list(repo):
    names = [f"docs/{'long-name-' * 6}{i}.md" for i in range(3000)]
    for name in names:
        _write(repo, name)
    commit_all(repo, "many files")
    before = _count_commits(repo)

    gitops.commit_removals(repo, names, "chore(ccpr): cleanup\n\nbody")

    assert _count_commits(repo) == before + 1
    assert _head_files(repo) == {"keep.txt"}
    assert not (repo / "docs" / names[0].split("/")[1]).exists()
    assert git(repo, "status", "--porcelain") == ""


def test_message_with_a_few_hundred_run_ids_is_committed_whole(repo):
    _write(repo, "a.md")
    commit_all(repo, "a")
    body = "\n".join(f"change-{i:04x}" for i in range(400))

    gitops.commit_removals(repo, ["a.md"], f"chore(ccpr): cleanup\n\n{body}")

    assert git(repo, "log", "-1", "--format=%B").strip() == f"chore(ccpr): cleanup\n\n{body}"


def test_only_listed_paths_are_committed(repo):
    _write(repo, "gone.md")
    _write(repo, "other.md")
    commit_all(repo, "two files")
    _write(repo, "user.txt", "staged by the user\n")
    git(repo, "add", "user.txt")
    (repo / "other.md").write_text("edited\n", encoding="utf-8")

    gitops.commit_removals(repo, ["gone.md"], "chore(ccpr): cleanup")

    assert _head_files(repo) == {"keep.txt", "other.md"}
    assert git(repo, "show", "HEAD:other.md") == "x\n"
    assert git(repo, "status", "--porcelain").split("\n")[:-1] == [" M other.md", "A  user.txt"]


def test_a_file_already_deleted_on_disk_or_in_the_index_is_committed_too(repo):
    for name in ("worktree.md", "staged.md", "present.md"):
        _write(repo, name)
    commit_all(repo, "files")
    (repo / "worktree.md").unlink()
    git(repo, "rm", "-q", "staged.md")

    gitops.commit_removals(repo, ["worktree.md", "staged.md", "present.md"], "chore(ccpr): cleanup")

    assert _head_files(repo) == {"keep.txt"}


def _failing_hook(repo):
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho hook said no >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)


def test_failed_commit_puts_back_what_this_call_deleted(repo):
    names = [f"d/{i}.md" for i in range(50)]
    for name in names:
        _write(repo, name, f"content {name}\n")
    commit_all(repo, "files")
    before = git(repo, "rev-parse", "HEAD")
    _failing_hook(repo)

    with pytest.raises(gitops.GitError) as raised:
        gitops.commit_removals(repo, names, "chore(ccpr): cleanup")

    assert "hook said no" in str(raised.value)
    assert git(repo, "rev-parse", "HEAD") == before
    assert git(repo, "status", "--porcelain") == ""
    assert (repo / "d" / "7.md").read_text(encoding="utf-8") == "content d/7.md\n"


def test_failed_commit_leaves_a_file_deleted_before_the_call_deleted(repo):
    for name in ("by-hand.md", "by-call.md"):
        _write(repo, name)
    commit_all(repo, "files")
    (repo / "by-hand.md").unlink()
    _failing_hook(repo)

    with pytest.raises(gitops.GitError):
        gitops.commit_removals(repo, ["by-hand.md", "by-call.md"], "chore(ccpr): cleanup")

    assert not (repo / "by-hand.md").exists()
    assert (repo / "by-call.md").exists()
    assert git(repo, "status", "--porcelain") == " D by-hand.md\n"


def test_failed_commit_keeps_a_deletion_the_user_staged_staged(repo):
    for name in ("staged.md", "by-call.md"):
        _write(repo, name)
    commit_all(repo, "files")
    git(repo, "rm", "-q", "staged.md")
    _failing_hook(repo)

    with pytest.raises(gitops.GitError):
        gitops.commit_removals(repo, ["staged.md", "by-call.md"], "chore(ccpr): cleanup")

    assert git(repo, "status", "--porcelain") == "D  staged.md\n"
    assert (repo / "by-call.md").exists()


def test_failed_commit_keeps_the_staged_change_of_the_user_staged(repo):
    _write(repo, "gone.md")
    commit_all(repo, "gone")
    _write(repo, "user.txt")
    git(repo, "add", "user.txt")
    _failing_hook(repo)

    with pytest.raises(gitops.GitError):
        gitops.commit_removals(repo, ["gone.md"], "chore(ccpr): cleanup")

    assert git(repo, "status", "--porcelain") == "A  user.txt\n"


def test_an_interrupt_during_the_commit_puts_the_files_back(repo, monkeypatch):
    _write(repo, "gone.md")
    commit_all(repo, "gone")

    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(gitops, "run_nul", _interrupt_on_commit(gitops.run_nul, interrupted))

    with pytest.raises(KeyboardInterrupt):
        gitops.commit_removals(repo, ["gone.md"], "chore(ccpr): cleanup")

    assert (repo / "gone.md").exists()
    assert git(repo, "status", "--porcelain") == ""


def _interrupt_on_commit(real, interrupted):
    def wrapper(repo_root, args, **kwargs):
        if args[0] == "commit":
            return interrupted()
        return real(repo_root, args, **kwargs)

    return wrapper


def test_refuses_while_git_is_busy_and_deletes_nothing(repo):
    _write(repo, "gone.md")
    commit_all(repo, "gone")
    (repo / ".git" / "index.lock").write_text("", encoding="utf-8")

    with pytest.raises(gitops.GitIndexLockedError):
        gitops.commit_removals(repo, ["gone.md"], "chore(ccpr): cleanup")

    assert (repo / "gone.md").exists()


def test_a_file_name_with_special_characters_is_taken_literally(repo):
    for name in ("a b[1].md", "star*.md", "star-x.md", "a b1.md", "other.md"):
        _write(repo, name)
    commit_all(repo, "files")
    (repo / "star-x.md").write_text("edited\n", encoding="utf-8")

    gitops.commit_removals(repo, ["a b[1].md", "star*.md"], "chore(ccpr): cleanup")

    assert _head_files(repo) == {"keep.txt", "other.md", "star-x.md", "a b1.md"}
    assert git(repo, "show", "HEAD:star-x.md") == "x\n"


def test_a_failed_commit_restores_only_the_literal_names(repo):
    for name in ("star*.md", "star-x.md"):
        _write(repo, name)
    commit_all(repo, "files")
    (repo / "star-x.md").write_text("edited\n", encoding="utf-8")
    _failing_hook(repo)

    with pytest.raises(gitops.GitError):
        gitops.commit_removals(repo, ["star*.md"], "chore(ccpr): cleanup")

    assert (repo / "star*.md").exists()
    assert (repo / "star-x.md").read_text(encoding="utf-8") == "edited\n"
