"""`create_run_worktree` and `remove_run_worktree` on real git repositories: a run's
own worktree on a new branch `run/<run-id>`, its setup, and what a failure leaves.
"""

import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from ccpr.engine import gitops, worktrees
from ccpr.engine.worktrees import (
    WorktreeError,
    WorktreeSetupError,
    create_run_worktree,
    remove_run_worktree,
)

from _cli_engine_test_helpers import commit_all, git, init_repo

RUN = "change-ab12"
MARKER_SETUP = f'{sys.executable} -c \'import os; open("setup-ran", "a").write(os.getcwd() + chr(10))\''
FAILING_SETUP = f"{sys.executable} -c 'import sys; print(\"boom\"); sys.exit(3)'"


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "base.txt").write_text("base\n", encoding="utf-8")
    (root / ".gitignore").write_text("setup-ran\n", encoding="utf-8")
    commit_all(root, "base")
    return root


def _wt(project, run=RUN):
    return worktrees.worktrees_dir(project) / run


def _branches(project):
    return git(project, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()


def _registered(project):
    out = git(project, "worktree", "list", "--porcelain")
    return [Path(line.split(" ", 1)[1]).resolve() for line in out.splitlines() if line.startswith("worktree ")]


def _nothing_created(project, before_branches):
    assert _branches(project) == before_branches
    assert _registered(project) == [project.resolve()]


def test_a_run_gets_a_worktree_on_a_new_run_branch_from_the_integration_branch(project):
    integration = gitops.current_branch(project)
    head = git(project, "rev-parse", "HEAD").strip()

    result = create_run_worktree(project, RUN)

    assert Path(result.worktree) == _wt(project)
    assert result.branch == f"run/{RUN}"
    assert result.integration_branch == integration
    assert git(_wt(project), "branch", "--show-current").strip() == f"run/{RUN}"
    assert git(_wt(project), "rev-parse", "HEAD").strip() == head
    assert (_wt(project) / "base.txt").read_text(encoding="utf-8") == "base\n"
    assert _wt(project).resolve() in _registered(project)
    assert gitops.current_branch(project) == integration


def test_the_run_branch_starts_at_the_integration_branch_even_when_a_tag_has_its_name(project):
    integration = gitops.current_branch(project)
    (project / "later.txt").write_text("later\n", encoding="utf-8")
    commit_all(project, "later")
    git(project, "tag", integration, "HEAD~1")  # a tag named like the branch, on the older commit

    create_run_worktree(project, RUN)

    assert (
        git(_wt(project), "rev-parse", "HEAD").strip() == git(project, "rev-parse", f"refs/heads/{integration}").strip()
    )
    assert (_wt(project) / "later.txt").exists()


def test_the_setup_runs_in_the_new_worktree_and_is_reported(project):
    result = create_run_worktree(project, RUN, setup_command=MARKER_SETUP)

    assert result.setup == {"command": MARKER_SETUP, "status": "ok"}
    assert Path((_wt(project) / "setup-ran").read_text(encoding="utf-8").strip()).resolve() == _wt(project).resolve()


def test_without_a_setup_command_nothing_is_run_and_setup_is_none(project):
    result = create_run_worktree(project, RUN)

    assert result.setup is None
    assert not (_wt(project) / "setup-ran").exists()


@pytest.mark.parametrize("kind", ["entries", "empty-directory", "file", "symlink"])
def test_anything_at_the_path_is_refused_and_left_as_it_was(project, kind):
    path = _wt(project)
    path.parent.mkdir(parents=True)
    if kind == "entries":
        path.mkdir()
        (path / "mine.txt").write_text("keep\n", encoding="utf-8")
    elif kind == "empty-directory":
        path.mkdir()
    elif kind == "file":
        path.write_text("keep\n", encoding="utf-8")
    else:
        path.symlink_to(project.parent)
    before = _branches(project)

    with pytest.raises(WorktreeError, match=r"already exists") as caught:
        create_run_worktree(project, RUN, setup_command=MARKER_SETUP)

    assert str(path) in str(caught.value)
    assert "start the run again" in str(caught.value)
    assert _branches(project) == before
    assert _registered(project) == [project.resolve()]
    assert os.path.lexists(path)
    assert not (path / "setup-ran").exists()
    if kind == "entries":
        assert (path / "mine.txt").read_text(encoding="utf-8") == "keep\n"
    if kind == "symlink":
        assert path.is_symlink()


def test_a_path_registered_as_a_worktree_with_its_directory_missing_is_refused(project):
    git(project, "worktree", "add", "-q", "-b", "other", str(_wt(project)), "HEAD")
    shutil.rmtree(_wt(project))
    before = _branches(project)

    with pytest.raises(WorktreeError, match=r"is still registered as a git worktree") as caught:
        create_run_worktree(project, RUN)

    assert "start the run again" in str(caught.value)

    assert _branches(project) == before


def test_an_existing_run_branch_is_refused_and_left_as_it_was(project):
    git(project, "branch", f"run/{RUN}")
    before = _branches(project)
    tip = git(project, "rev-parse", f"run/{RUN}").strip()

    with pytest.raises(WorktreeError, match=rf"branch run/{RUN} already exists") as caught:
        create_run_worktree(project, RUN, setup_command=MARKER_SETUP)

    assert "start the run again" in str(caught.value)
    assert _branches(project) == before
    assert git(project, "rev-parse", f"run/{RUN}").strip() == tip
    assert not _wt(project).exists()


def test_a_detached_head_in_the_main_checkout_is_refused(project):
    git(project, "checkout", "-q", "--detach")
    before = _branches(project)

    with pytest.raises(WorktreeError, match=r"detached HEAD"):
        create_run_worktree(project, RUN)

    _nothing_created(project, before)
    assert not _wt(project).exists()


@pytest.mark.parametrize("run_id", ["../escape", "a/b", "", "x y", "-x", "bad.lock", "bad.", "a..b"])
def test_a_run_id_that_is_not_a_plain_name_is_refused_before_anything_changes(project, run_id):
    before = _branches(project)

    with pytest.raises(WorktreeError, match=r"invalid run id"):
        create_run_worktree(project, run_id)

    _nothing_created(project, before)
    assert not worktrees.worktrees_dir(project).exists()


def test_a_failing_setup_removes_the_worktree_and_branch_it_created_and_says_so(project):
    before = _branches(project)

    with pytest.raises(WorktreeSetupError) as caught:
        create_run_worktree(project, RUN, setup_command=FAILING_SETUP)

    message = str(caught.value)
    assert "exit status 3" in message and "boom" in message
    assert "the worktree and branch were removed" in message
    _nothing_created(project, before)
    assert not _wt(project).exists()


def test_a_setup_that_cannot_run_removes_the_worktree_and_branch(project):
    before = _branches(project)

    with pytest.raises(WorktreeSetupError, match=r"could not run"):
        create_run_worktree(project, RUN, setup_command="/nonexistent/program --flag")

    _nothing_created(project, before)
    assert not _wt(project).exists()


def test_a_setup_that_times_out_removes_the_worktree_and_branch(project):
    before = _branches(project)
    command = f"{sys.executable} -c 'import time; time.sleep(30)'"

    with pytest.raises(WorktreeSetupError, match=r"timed out"):
        create_run_worktree(project, RUN, setup_command=command, setup_timeout=0.3)

    _nothing_created(project, before)
    assert not _wt(project).exists()


def test_a_failing_setup_removes_the_files_it_left_in_the_worktree(project):
    command = (
        f'{sys.executable} -c \'import sys; open("setup-ran", "w").write("x"); '
        'open("leftover.txt", "w").write("x"); sys.exit(1)\''
    )

    with pytest.raises(WorktreeSetupError):
        create_run_worktree(project, RUN, setup_command=command)

    assert not _wt(project).exists()


def test_a_failing_setup_does_not_touch_the_other_worktrees_and_branches(project):
    other = create_run_worktree(project, "change-0001", setup_command=MARKER_SETUP)
    before = _branches(project)

    with pytest.raises(WorktreeSetupError):
        create_run_worktree(project, RUN, setup_command=FAILING_SETUP)

    assert _branches(project) == before
    assert Path(other.worktree).is_dir()
    assert Path(other.worktree).resolve() in _registered(project)


def test_remove_run_worktree_removes_the_worktree_directory_and_the_branch(project):
    created = create_run_worktree(project, RUN, setup_command=MARKER_SETUP)
    before = [b for b in _branches(project) if b != f"run/{RUN}"]

    remove_run_worktree(project, created)

    assert _branches(project) == before
    assert not _wt(project).exists()
    assert _registered(project) == [project.resolve()]


def _setup_leaving_an_undeletable_directory():
    script = "import os; os.mkdir('stuck'); open('stuck/f', 'w').write('x'); os.chmod('stuck', 0); raise SystemExit(1)"
    return f'{sys.executable} -c "{script}"'


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs a directory the process cannot delete")
def test_a_cleanup_that_fails_names_what_is_left_and_commands_that_remove_it(project):
    stuck = _wt(project) / "stuck"
    try:
        with pytest.raises(WorktreeSetupError) as caught:
            create_run_worktree(project, RUN, setup_command=_setup_leaving_an_undeletable_directory())
        message = str(caught.value)
        assert "exit status 1" in message
        assert "could not be removed completely" in message
        assert f"the directory {_wt(project)}" in message
        assert "the worktree and branch were removed" not in message
        way_out = message.split("remove it by hand:", 1)[1]
        assert f"delete the directory {_wt(project)}" in way_out
        # the human deletes the directory; the other steps are the commands the message names
        os.chmod(stuck, stat.S_IRWXU)
        shutil.rmtree(_wt(project))
        for command in re.findall(r"`([^`]+)`", way_out):
            argv = shlex.split(command)
            assert argv[:2] in (["git", "worktree"], ["git", "branch"]), command
            subprocess.run(["git", "-C", str(project), *argv[1:]], check=True, capture_output=True)
        assert f"run/{RUN}" not in _branches(project)
        assert _registered(project) == [project.resolve()]
    finally:
        if stuck.exists():
            os.chmod(stuck, stat.S_IRWXU)


def test_a_removal_that_git_refuses_names_the_directory_the_registration_and_the_branch_in_the_order_to_remove_them(
    project, monkeypatch
):
    real_run = gitops.run

    def refuse_to_remove_the_worktree(repo_root, args, **kwargs):
        if args[:2] == ["worktree", "remove"]:
            raise gitops.GitError("git worktree remove failed: refused")
        return real_run(repo_root, args, **kwargs)

    monkeypatch.setattr(gitops, "run", refuse_to_remove_the_worktree)
    created = create_run_worktree(project, RUN)

    with pytest.raises(WorktreeError, match=r"could not be removed completely") as caught:
        remove_run_worktree(project, created)

    message = str(caught.value)
    assert "refused" in message
    assert (
        f"still there: the directory {_wt(project)}, its registration as a git worktree, branch run/{RUN};" in message
    )
    way_out = message.split("remove it by hand:", 1)[1]
    assert way_out.index("delete the directory") < way_out.index("git worktree prune") < way_out.index("git branch -D")
    monkeypatch.setattr(gitops, "run", real_run)
    shutil.rmtree(_wt(project))
    for command in re.findall(r"`([^`]+)`", way_out):
        argv = shlex.split(command)
        subprocess.run(["git", "-C", str(project), *argv[1:]], check=True, capture_output=True)
    assert f"run/{RUN}" not in _branches(project)
    assert _registered(project) == [project.resolve()]


def test_an_interrupt_during_the_setup_removes_the_worktree_and_branch_and_propagates(project, monkeypatch):
    before = _branches(project)

    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(worktrees, "run_setup", interrupted)

    with pytest.raises(KeyboardInterrupt):
        create_run_worktree(project, RUN, setup_command=MARKER_SETUP)

    _nothing_created(project, before)
    assert not _wt(project).exists()


@pytest.mark.parametrize("setup", [None, MARKER_SETUP], ids=["no-setup", "with-setup"])
def test_an_interrupt_right_after_the_worktree_was_added_removes_the_worktree_and_branch(project, monkeypatch, setup):
    before = _branches(project)
    real_run = gitops.run

    def interrupted_after_the_add(repo_root, args, **kwargs):
        out = real_run(repo_root, args, **kwargs)
        if args[:2] == ["worktree", "add"]:
            raise KeyboardInterrupt
        return out

    monkeypatch.setattr(gitops, "run", interrupted_after_the_add)

    with pytest.raises(KeyboardInterrupt):
        create_run_worktree(project, RUN, setup_command=setup)

    monkeypatch.setattr(gitops, "run", real_run)
    _nothing_created(project, before)
    assert not _wt(project).exists()


def test_a_worktree_add_that_fails_removes_nothing(project, monkeypatch):
    calls = []
    real_run = gitops.run

    def failing_add(repo_root, args, **kwargs):
        calls.append(args[:2])
        if args[:2] == ["worktree", "add"]:
            raise gitops.GitError("git worktree add failed: refused")
        return real_run(repo_root, args, **kwargs)

    monkeypatch.setattr(gitops, "run", failing_add)

    with pytest.raises(gitops.GitError, match="refused"):
        create_run_worktree(project, RUN, setup_command=MARKER_SETUP)

    assert ["worktree", "remove"] not in calls
    assert ["branch", "-D"] not in calls


def test_a_git_error_raised_by_the_setup_still_removes_the_worktree_and_branch(project, monkeypatch):
    before = _branches(project)

    def git_error_in_setup(*args, **kwargs):
        raise gitops.GitError("git failed inside the setup")

    monkeypatch.setattr(worktrees, "run_setup", git_error_in_setup)

    with pytest.raises(gitops.GitError, match="inside the setup"):
        create_run_worktree(project, RUN, setup_command=MARKER_SETUP)

    _nothing_created(project, before)
    assert not _wt(project).exists()


def test_uncommitted_changes_of_the_main_checkout_are_not_on_the_run_branch(project):
    last_commit = git(project, "rev-parse", "refs/heads/" + gitops.current_branch(project)).strip()
    (project / "base.txt").write_text("changed, not committed\n", encoding="utf-8")
    (project / "untracked.txt").write_text("new\n", encoding="utf-8")

    create_run_worktree(project, RUN)

    assert git(project, "rev-parse", f"refs/heads/run/{RUN}").strip() == last_commit
    assert (_wt(project) / "base.txt").read_text(encoding="utf-8") == "base\n"
    assert not (_wt(project) / "untracked.txt").exists()
