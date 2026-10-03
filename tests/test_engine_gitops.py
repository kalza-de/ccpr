"""Tests for the minimal git plumbing the engine uses to commit run
files: `git -C <root> ...` invocations only, never `shell=True`.
"""

import os
import subprocess

import pytest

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


def test_is_tracked_false_for_an_untracked_file(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "f.txt").write_text("x\n")

    assert gitops.is_tracked(repo, "f.txt") is False


def test_is_tracked_true_after_a_commit(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "f.txt").write_text("x\n")
    _git(repo, "add", "f.txt")
    _git(repo, "commit", "-q", "-m", "base")

    assert gitops.is_tracked(repo, "f.txt") is True


def test_commit_deletion_deletes_and_commits_a_tracked_clean_file(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    target = repo / "state" / "run.md"
    target.parent.mkdir(parents=True)
    target.write_text("content\n")
    gitops.commit_only(repo, "state/run.md", "chore(ccpr): create")

    gitops.commit_deletion(repo, "state/run.md", "chore(ccpr): delete")

    assert not target.exists()
    assert _git(repo, "status", "--porcelain").strip() == ""
    show = _git(repo, "show", "--stat", "HEAD")
    assert "deletion(-)" in show


def test_commit_deletion_deletes_a_tracked_file_with_local_modifications(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    target = repo / "state" / "run.md"
    target.parent.mkdir(parents=True)
    target.write_text("content\n")
    gitops.commit_only(repo, "state/run.md", "chore(ccpr): create")
    target.write_text("uncommitted-local-change\n")

    gitops.commit_deletion(repo, "state/run.md", "chore(ccpr): delete")

    assert not target.exists()
    assert _git(repo, "status", "--porcelain").strip() == ""


def test_commit_deletion_raises_git_error_for_an_untracked_file(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    target = repo / "state" / "run.md"
    target.parent.mkdir(parents=True)
    target.write_text("content\n")

    with pytest.raises(gitops.GitError):
        gitops.commit_deletion(repo, "state/run.md", "chore(ccpr): delete")

    assert target.is_file()  # untouched -- nothing for git to lose, but also nothing lost


def test_commit_deletion_leaves_unrelated_staged_change_staged(tmp_path):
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
    gitops.commit_only(repo, "state/run.md", "chore(ccpr): create")

    gitops.commit_deletion(repo, "state/run.md", "chore(ccpr): delete")

    status = _git(repo, "status", "--porcelain")
    assert "M  unrelated.txt" in status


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


def test_uncommitted_paths_lists_modified_staged_deleted_and_untracked_files_one_by_one(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "s").mkdir()
    for name in ("mod", "del", "staged"):
        (repo / "s" / name).write_text("a\n")
    (repo / "outside").write_text("a\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    (repo / "s" / "mod").write_text("b\n")
    (repo / "s" / "del").unlink()
    (repo / "s" / "staged").write_text("b\n")
    _git(repo, "add", "s/staged")
    (repo / "s" / "deep").mkdir()
    (repo / "s" / "deep" / "new").write_text("n\n")
    (repo / "outside").write_text("b\n")

    paths = gitops.uncommitted_paths(repo, "s")

    assert sorted(paths) == ["s/deep/new", "s/del", "s/mod", "s/staged"]


def test_uncommitted_paths_are_relative_to_a_project_below_the_git_top_level(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    project = repo / "sub"
    (project / "s").mkdir(parents=True)
    (project / "s" / "new").write_text("n\n")

    assert gitops.uncommitted_paths(project, "s") == ["s/new"]


def test_commit_only_also_commits_the_extra_paths_and_nothing_else(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "seed").write_text("x\n")
    _git(repo, "add", "seed")
    _git(repo, "commit", "-q", "-m", "base")
    (repo / "main.txt").write_text("m\n")
    (repo / "[extra].txt").write_text("e\n")
    (repo / "bystander.txt").write_text("b\n")
    (repo / "staged.txt").write_text("s\n")
    _git(repo, "add", "staged.txt")

    gitops.commit_only(repo, "main.txt", "msg", also=["[extra].txt"])

    assert _git(repo, "show", "--name-only", "--format=", "HEAD").split() == ["[extra].txt", "main.txt"]
    assert _git(repo, "status", "--porcelain").splitlines() == ["A  staged.txt", "?? bystander.txt"]


def test_commit_only_commits_no_extra_path_when_the_main_path_has_no_change(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "main.txt").write_text("m\n")
    _git(repo, "add", "main.txt")
    _git(repo, "commit", "-q", "-m", "base")
    (repo / "extra.txt").write_text("e\n")

    with pytest.raises(gitops.GitError):
        gitops.commit_only(repo, "main.txt", "msg", also=["extra.txt"])

    assert _git(repo, "status", "--porcelain").splitlines() == ["?? extra.txt"]


def test_commit_deletion_also_commits_the_extra_paths(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "main.txt").write_text("m\n")
    _git(repo, "add", "main.txt")
    _git(repo, "commit", "-q", "-m", "base")
    (repo / "extra.txt").write_text("e\n")

    gitops.commit_deletion(repo, "main.txt", "msg", also=["extra.txt"])

    assert _git(repo, "show", "--name-status", "--format=", "HEAD").split() == ["A", "extra.txt", "D", "main.txt"]


def _repo_with_tracked(tmp_path, *names):
    repo = _init_repo(tmp_path / "repo")
    for name in names:
        (repo / name).write_text("a\n")
    _git(repo, "add", "--", *names)
    _git(repo, "commit", "-q", "-m", "base")
    return repo


def test_commit_only_commits_an_extra_deletion_that_is_already_staged(tmp_path):
    repo = _repo_with_tracked(tmp_path, "main.txt", "extra.txt")
    (repo / "main.txt").write_text("b\n")
    _git(repo, "rm", "-q", "--", "extra.txt")

    gitops.commit_only(repo, "main.txt", "msg", also=["extra.txt"])

    assert _git(repo, "show", "--name-status", "--format=", "HEAD").split() == ["D", "extra.txt", "M", "main.txt"]
    assert _git(repo, "status", "--porcelain").splitlines() == []


def test_commit_only_commits_an_extra_deletion_that_is_not_staged(tmp_path):
    repo = _repo_with_tracked(tmp_path, "main.txt", "extra.txt")
    (repo / "main.txt").write_text("b\n")
    (repo / "extra.txt").unlink()

    gitops.commit_only(repo, "main.txt", "msg", also=["extra.txt"])

    assert _git(repo, "show", "--name-status", "--format=", "HEAD").split() == ["D", "extra.txt", "M", "main.txt"]
    assert _git(repo, "status", "--porcelain").splitlines() == []


def test_commit_deletion_commits_an_extra_deletion_that_is_already_staged(tmp_path):
    repo = _repo_with_tracked(tmp_path, "main.txt", "extra.txt")
    _git(repo, "rm", "-q", "--", "extra.txt")

    gitops.commit_deletion(repo, "main.txt", "msg", also=["extra.txt"])

    assert _git(repo, "show", "--name-status", "--format=", "HEAD").split() == ["D", "extra.txt", "D", "main.txt"]


def test_uncommitted_paths_never_lists_a_nested_git_repository(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    (repo / "s").mkdir()
    (repo / "s" / "file").write_text("f\n")
    nested = _init_repo(repo / "s" / "nested")
    (nested / "n").write_text("n\n")
    _git(nested, "add", "n")
    _git(nested, "commit", "-q", "-m", "inner")

    assert gitops.uncommitted_paths(repo, "s") == ["s/file"]


def _conflicted_repo(tmp_path):
    repo = _repo_with_tracked(tmp_path, "s-file")
    _git(repo, "checkout", "-q", "-b", "other")
    (repo / "s-file").write_text("other\n")
    _git(repo, "commit", "-q", "-am", "other")
    _git(repo, "checkout", "-q", "-")
    (repo / "s-file").write_text("mine\n")
    _git(repo, "commit", "-q", "-am", "mine")
    merge = subprocess.run(["git", "-C", str(repo), "merge", "other"], capture_output=True, text=True)
    assert merge.returncode != 0
    assert _git(repo, "status", "--porcelain").startswith("UU")
    return repo


def test_uncommitted_paths_never_lists_a_conflicted_path(tmp_path):
    repo = _conflicted_repo(tmp_path)
    (repo / "new").write_text("n\n")

    assert gitops.uncommitted_paths(repo, ".") == ["new"]


def _fail_commits_with_a_hook(repo):
    hooks = repo / ".git" / "hooks"
    _git(repo, "config", "core.hooksPath", str(hooks))
    hook = hooks / "pre-commit"
    hook.write_text("#!/bin/sh\necho hookrejected >&2\nexit 1\n")
    hook.chmod(0o755)


def test_a_failed_commit_leaves_the_extra_paths_unstaged_as_before(tmp_path):
    repo = _repo_with_tracked(tmp_path, "main.txt", "modified.txt")
    (repo / "main.txt").write_text("b\n")
    (repo / "modified.txt").write_text("b\n")
    (repo / "new.txt").write_text("n\n")
    before = _git(repo, "status", "--porcelain").splitlines()
    _fail_commits_with_a_hook(repo)

    with pytest.raises(gitops.GitError, match="hookrejected"):
        gitops.commit_only(repo, "main.txt", "msg", also=["modified.txt", "new.txt"])

    extra_status = [line for line in _git(repo, "status", "--porcelain").splitlines() if "main.txt" not in line]
    assert extra_status == [line for line in before if "main.txt" not in line]


def test_a_failed_commit_deletion_leaves_the_extra_paths_unstaged_as_before(tmp_path):
    repo = _repo_with_tracked(tmp_path, "main.txt")
    (repo / "new.txt").write_text("n\n")
    _fail_commits_with_a_hook(repo)

    with pytest.raises(gitops.GitError, match="hookrejected"):
        gitops.commit_deletion(repo, "main.txt", "msg", also=["new.txt"])

    assert "?? new.txt" in _git(repo, "status", "--porcelain").splitlines()


def test_a_failed_commit_deletion_restores_the_file_with_its_local_changes_and_touches_no_index(tmp_path):
    repo = _repo_with_tracked(tmp_path, "main.txt")
    (repo / "main.txt").write_text("uncommitted local change\n")
    _fail_commits_with_a_hook(repo)

    with pytest.raises(gitops.GitError, match="hookrejected"):
        gitops.commit_deletion(repo, "main.txt", "msg")

    assert (repo / "main.txt").read_text() == "uncommitted local change\n"
    assert _git(repo, "diff", "--cached", "--name-only") == ""
    assert not (repo / "main.txt.closing.tmp").exists()


def test_an_interrupted_commit_deletion_restores_the_file(tmp_path, monkeypatch):
    repo = _repo_with_tracked(tmp_path, "main.txt")
    (repo / "main.txt").write_text("local\n")

    def _interrupt(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(gitops, "_commit_only_paths", _interrupt)

    with pytest.raises(KeyboardInterrupt):
        gitops.commit_deletion(repo, "main.txt", "msg")

    assert (repo / "main.txt").read_text() == "local\n"
    assert not (repo / "main.txt.closing.tmp").exists()


def test_an_interrupted_commit_leaves_the_extra_paths_unstaged(tmp_path, monkeypatch):
    repo = _repo_with_tracked(tmp_path, "main.txt")
    (repo / "new.txt").write_text("n\n")
    real = gitops.run_literal

    def _interrupt_the_commit(repo_root, args):
        if args[0] == "commit":
            raise KeyboardInterrupt
        return real(repo_root, args)

    monkeypatch.setattr(gitops, "run_literal", _interrupt_the_commit)

    with pytest.raises(KeyboardInterrupt):
        gitops.commit_deletion(repo, "main.txt", "msg", also=["new.txt"])

    assert (repo / "main.txt").exists()
    assert _git(repo, "diff", "--cached", "--name-only") == ""


def test_a_commit_deletion_whose_staging_of_extras_fails_restores_the_file(tmp_path, monkeypatch):
    repo = _repo_with_tracked(tmp_path, "main.txt")

    def _fail(*args, **kwargs):
        raise gitops.GitError("git add failed")

    monkeypatch.setattr(gitops, "_stage_existing", _fail)

    with pytest.raises(gitops.GitError):
        gitops.commit_deletion(repo, "main.txt", "msg", also=["x.txt"])

    assert (repo / "main.txt").exists()


def test_a_path_with_a_space_and_a_non_ascii_character_is_listed_and_committed(tmp_path):
    repo = _repo_with_tracked(tmp_path, "main.txt")
    (repo / "s").mkdir()
    (repo / "s" / "grüne datei.txt").write_text("g\n")
    (repo / "main.txt").write_text("b\n")

    paths = gitops.uncommitted_paths(repo, "s")
    gitops.commit_only(repo, "main.txt", "msg", also=paths)

    assert paths == ["s/grüne datei.txt"]
    assert _git(repo, "-c", "core.quotepath=off", "ls-files", "s") == "s/grüne datei.txt\n"


# -- git must be idle before the engine writes (IC-122) ------------------------------


def _conflicting_repo(tmp_path):
    """A repo whose `main` and `other` branches both changed `c.txt` after a common base."""
    repo = _init_repo(tmp_path / "repo")
    (repo / "c.txt").write_text("base\n")
    _git(repo, "add", "c.txt")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "checkout", "-q", "-b", "other")
    (repo / "c.txt").write_text("other\n")
    _git(repo, "commit", "-q", "-am", "other")
    _git(repo, "checkout", "-q", "-")
    (repo / "c.txt").write_text("main\n")
    _git(repo, "commit", "-q", "-am", "main")
    return repo


def _start_stopped_operation(repo, operation):
    """Leave `repo` stopped in the middle of `operation` (a conflict, or a patch that does not apply)."""

    def attempt(*args):
        result = subprocess.run(
            ["git", "-C", str(repo), *args], capture_output=True, text=True, env={**os.environ, "GIT_EDITOR": "true"}
        )
        assert result.returncode != 0, f"git {' '.join(args)} was expected to stop"

    if operation == "merge":
        attempt("merge", "other")
    elif operation == "rebase":
        _git(repo, "checkout", "-q", "other")
        attempt("rebase", "main")
    elif operation == "cherry-pick":
        attempt("cherry-pick", "other")
    elif operation == "revert":
        attempt("revert", "HEAD~1")
    elif operation == "am":
        patch = _git(repo, "format-patch", "--stdout", "-1", "other")
        (repo / "other.mbox").write_text(patch)
        attempt("am", "other.mbox")


OPERATIONS = {
    "merge": "merge",
    "rebase": "rebase",
    "cherry-pick": "cherry-pick",
    "revert": "revert",
    "am": "rebase or am",
}


@pytest.mark.parametrize("operation", list(OPERATIONS))
def test_ensure_git_idle_names_the_operation_and_the_fix_while_git_is_stopped_in_the_middle_of_one(tmp_path, operation):
    repo = _conflicting_repo(tmp_path)
    _start_stopped_operation(repo, operation)

    with pytest.raises(gitops.GitOperationInProgressError) as caught:
        gitops.ensure_git_idle(repo)

    message = str(caught.value)
    assert f"a {OPERATIONS[operation]} is in progress" in message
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
    assert "If no git process is running, delete it." in str(caught.value)
    assert lock.exists()  # never deleted automatically

    lock.unlink()
    gitops.ensure_git_idle(repo)


def test_commit_only_refuses_during_a_merge_before_staging_anything(tmp_path):
    repo = _conflicting_repo(tmp_path)
    _start_stopped_operation(repo, "merge")
    (repo / "state").mkdir()
    (repo / "state" / "run.md").write_text("content\n")
    staged_before = _git(repo, "ls-files", "-s")

    with pytest.raises(gitops.GitOperationInProgressError):
        gitops.commit_only(repo, "state/run.md", "chore(ccpr): boundary")

    assert _git(repo, "ls-files", "-s") == staged_before


def test_commit_deletion_refuses_during_a_merge_and_leaves_the_file_in_place(tmp_path):
    repo = _conflicting_repo(tmp_path)
    (repo / "state").mkdir()
    (repo / "state" / "run.md").write_text("content\n")
    gitops.commit_only(repo, "state/run.md", "chore(ccpr): create")
    _git(repo, "checkout", "-q", "-b", "side")
    (repo / "c.txt").write_text("side\n")
    _git(repo, "commit", "-q", "-am", "side")
    _git(repo, "checkout", "-q", "-")
    (repo / "c.txt").write_text("main2\n")
    _git(repo, "commit", "-q", "-am", "main2")
    subprocess.run(["git", "-C", str(repo), "merge", "side"], capture_output=True)

    with pytest.raises(gitops.GitOperationInProgressError):
        gitops.commit_deletion(repo, "state/run.md", "chore(ccpr): close")

    assert (repo / "state" / "run.md").read_text() == "content\n"
    assert not (repo / "state" / "run.md.closing.tmp").exists()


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
