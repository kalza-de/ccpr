"""`take_over_run_worktree` on real git repositories: continuing a run in this clone, from a local `run/<run-id>`
branch or from the remote-tracking branch of a clone that handed the run over, and what it refuses and leaves.
The remotes are bare repositories under tmp_path; remote names are invented.
"""

import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from ccpr.engine import gitops, worktrees
from ccpr.engine.worktrees import (
    LegacyWorktreeLocationError,
    RunWorktree,
    WorktreeError,
    WorktreeSetupError,
    remove_run_worktree,
    take_over_run_worktree,
)

from _cli_engine_test_helpers import commit_all, git, init_repo

RUN = "change-ab12"
BRANCH = f"run/{RUN}"
MARKER_SETUP = f'{sys.executable} -c \'open("setup-ran", "a").write("x")\''
FAILING_SETUP = f"{sys.executable} -c 'import sys; print(\"boom\"); sys.exit(3)'"


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "base.txt").write_text("base\n", encoding="utf-8")
    commit_all(root, "base")
    return root


@pytest.fixture
def origin(tmp_path, project):
    """A bare remote holding `main` and the run branch of `project`, which is `project`'s remote `origin`."""
    git(project, "branch", BRANCH)
    bare = tmp_path / "origin.git"
    git(tmp_path, "clone", "-q", "--bare", str(project), str(bare))
    git(project, "remote", "add", "origin", str(bare))
    git(project, "fetch", "-q", "origin")
    return bare


def _clone(tmp_path, bare, name="receiving"):
    """A clone of `bare` that has the remote-tracking branch of the run but no local run branch."""
    clone = tmp_path / name
    git(tmp_path, "clone", "-q", str(bare), str(clone))
    git(clone, "config", "user.email", "test@example.com")
    git(clone, "config", "user.name", "Test")
    exclude = clone / ".git" / "info" / "exclude"
    exclude.parent.mkdir(exist_ok=True)
    exclude.write_text(".ccpr-worktrees/\n", encoding="utf-8")
    return clone


def _commit(tree, name):
    (tree / name).write_text(f"{name}\n", encoding="utf-8")
    git(tree, "add", name)
    git(tree, "commit", "-q", "-m", f"add {name}")
    return git(tree, "rev-parse", "HEAD").strip()


def _wt(root):
    return worktrees.worktrees_dir(root) / RUN


def _branches(root):
    return git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()


def _registered(root):
    out = git(root, "worktree", "list", "--porcelain")
    return [Path(line.split(" ", 1)[1]).resolve() for line in out.splitlines() if line.startswith("worktree ")]


def _snapshot(root):
    return _branches(root), _registered(root), git(root, "for-each-ref", "refs").strip()


def _commands(message):
    return [part for index, part in enumerate(str(message).split("`")) if index % 2 == 1]


def _run_named(message, fragment, cwd):
    command = next(c for c in _commands(message) if fragment in c)
    return subprocess.run(shlex.split(command), cwd=cwd, capture_output=True, text=True)


def _refusal(root, **kwargs):
    before = _snapshot(root)
    with pytest.raises(WorktreeError) as raised:
        take_over_run_worktree(root, RUN, **kwargs)
    assert _snapshot(root) == before
    assert not _wt(root).exists()
    return str(raised.value)


def test_a_local_run_branch_only_gets_a_worktree_on_it(project):
    git(project, "branch", BRANCH)
    tip = git(project, "rev-parse", BRANCH).strip()

    result = take_over_run_worktree(project, RUN)

    assert Path(result.worktree) == _wt(project)
    assert result.branch == BRANCH
    assert result.source == "local-branch"
    assert result.remote is None
    assert result.branch_created is False
    assert git(_wt(project), "branch", "--show-current").strip() == BRANCH
    assert git(_wt(project), "rev-parse", "HEAD").strip() == tip
    assert (
        subprocess.run(["git", "-C", str(project), "config", f"branch.{BRANCH}.remote"], capture_output=True).stdout
        == b""
    )


def test_only_a_remote_tracking_branch_creates_a_local_branch_that_tracks_it(tmp_path, project, origin):
    _commit(project, "remote-only.txt")  # main moves on; the run branch stays where the remote has it
    clone = _clone(tmp_path, origin)
    tip = git(clone, "rev-parse", f"refs/remotes/origin/{BRANCH}").strip()
    assert BRANCH not in _branches(clone)

    result = take_over_run_worktree(clone, RUN)

    assert result.source == "remote-branch"
    assert result.remote == "origin"
    assert result.branch_created is True
    assert git(clone, "config", f"branch.{BRANCH}.remote").strip() == "origin"
    assert git(clone, "config", f"branch.{BRANCH}.merge").strip() == f"refs/heads/{BRANCH}"
    assert git(_wt(clone), "rev-parse", "HEAD").strip() == tip
    assert git(_wt(clone), "branch", "--show-current").strip() == BRANCH


def test_a_local_branch_equal_to_its_remote_is_used_and_creates_nothing(tmp_path, project, origin):
    clone = _clone(tmp_path, origin)
    git(clone, "branch", BRANCH, f"origin/{BRANCH}")

    result = take_over_run_worktree(clone, RUN)

    assert result.source == "local-branch"
    assert result.branch_created is False


@pytest.mark.parametrize("case", ["behind", "ahead", "diverged"])
def test_a_local_branch_that_differs_from_its_remote_is_refused_with_the_command_for_its_case(
    tmp_path, project, origin, case
):
    clone = _clone(tmp_path, origin)
    git(clone, "branch", BRANCH, f"origin/{BRANCH}")
    if case in ("ahead", "diverged"):
        git(clone, "switch", "-q", BRANCH)
        _commit(clone, "local-only.txt")
        git(clone, "switch", "-q", "main")
    if case in ("behind", "diverged"):
        pusher = _clone(tmp_path, origin, name="pusher")
        git(pusher, "switch", "-q", "-c", BRANCH, f"origin/{BRANCH}")
        _commit(pusher, "remote-only.txt")
        git(pusher, "push", "-q", "origin", BRANCH)
        git(clone, "fetch", "-q", "origin")

    message = _refusal(clone)

    assert f"{BRANCH} and origin/{BRANCH} point to different commits" in message
    if case == "behind":
        assert f"`git branch -f {BRANCH} origin/{BRANCH}`" in message
        assert _run_named(message, "branch -f", clone).returncode == 0
    elif case == "ahead":
        assert f"`git push origin {BRANCH}`" in message
        assert _run_named(message, "git push", clone).returncode == 0
    else:
        assert f"git log --left-right --oneline {BRANCH}...origin/{BRANCH}" in message
        listing = _run_named(message, "git log --left-right", clone)
        assert listing.returncode == 0
        assert "add local-only.txt" in listing.stdout and "add remote-only.txt" in listing.stdout
        assert "merge" in message and "reset" in message
        return
    git(clone, "fetch", "-q", "origin")
    assert take_over_run_worktree(clone, RUN).source == "local-branch"


def test_neither_a_local_nor_a_remote_tracking_branch_names_git_fetch(tmp_path, project):
    bare = tmp_path / "origin.git"
    git(tmp_path, "clone", "-q", "--bare", str(project), str(bare))
    clone = _clone(tmp_path, bare)
    git(project, "branch", BRANCH)
    git(project, "push", "-q", str(bare), BRANCH)

    message = _refusal(clone)

    assert f"no branch {BRANCH}" in message and "`git fetch`" in message
    assert _run_named(message, "git fetch", clone).returncode == 0
    assert take_over_run_worktree(clone, RUN).source == "remote-branch"


def test_two_remotes_with_the_branch_refuse_and_name_them(tmp_path, project, origin):
    clone = _clone(tmp_path, origin)
    git(clone, "remote", "add", "team", str(origin))
    git(clone, "fetch", "-q", "team")

    message = _refusal(clone)

    assert "several remotes" in message
    assert f"origin/{BRANCH}" in message and f"team/{BRANCH}" in message
    assert _run_named(message, f"git branch {BRANCH} team/{BRANCH}", clone).returncode == 0
    assert take_over_run_worktree(clone, RUN).source == "local-branch"


def test_a_registered_worktree_on_the_run_branch_is_reused_and_creates_nothing(project):
    git(project, "branch", BRANCH)
    take_over_run_worktree(project, RUN)
    before = _snapshot(project)

    result = take_over_run_worktree(project, RUN, setup_command=MARKER_SETUP)

    assert result.source == "existing-worktree"
    assert result.branch_created is False
    assert _snapshot(project) == before
    assert result.setup == {"command": MARKER_SETUP, "status": "ok"}
    assert (_wt(project) / "setup-ran").exists()


def test_the_setup_runs_in_the_new_worktree_and_is_reported(project):
    git(project, "branch", BRANCH)

    result = take_over_run_worktree(project, RUN, setup_command=MARKER_SETUP)

    assert result.setup == {"command": MARKER_SETUP, "status": "ok"}
    assert (_wt(project) / "setup-ran").exists()


def test_without_a_setup_command_setup_is_none(project):
    git(project, "branch", BRANCH)

    assert take_over_run_worktree(project, RUN).setup is None


def test_a_failing_setup_removes_the_worktree_and_the_branch_take_over_created(tmp_path, project, origin):
    clone = _clone(tmp_path, origin)
    before = _snapshot(clone)

    with pytest.raises(WorktreeSetupError) as raised:
        take_over_run_worktree(clone, RUN, setup_command=FAILING_SETUP)

    message = str(raised.value)
    assert "exit status 3" in message and "boom" in message
    assert "the worktree and branch were removed" in message
    assert f"`ccpr runs take-over {RUN}`" in message
    assert _snapshot(clone) == before
    assert not _wt(clone).exists()


def test_a_failing_setup_keeps_a_local_branch_that_was_there_before(project):
    git(project, "branch", BRANCH)
    tip = git(project, "rev-parse", BRANCH).strip()

    with pytest.raises(WorktreeSetupError) as raised:
        take_over_run_worktree(project, RUN, setup_command=FAILING_SETUP)

    message = str(raised.value)
    assert f"the worktree was removed, the branch {BRANCH} stays" in message
    assert f"`ccpr runs take-over {RUN}`" in message
    assert git(project, "rev-parse", BRANCH).strip() == tip
    assert _registered(project) == [project.resolve()]
    assert not _wt(project).exists()


def test_an_interrupt_during_the_setup_removes_what_take_over_made_and_propagates(
    tmp_path, project, origin, monkeypatch
):
    clone = _clone(tmp_path, origin)
    before = _snapshot(clone)

    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(worktrees, "run_setup", interrupted)

    with pytest.raises(KeyboardInterrupt):
        take_over_run_worktree(clone, RUN, setup_command=MARKER_SETUP)

    assert _snapshot(clone) == before
    assert not _wt(clone).exists()


def test_a_git_refusal_of_the_worktree_add_removes_nothing(tmp_path, project, origin, monkeypatch):
    clone = _clone(tmp_path, origin)
    before = _snapshot(clone)
    real_run = gitops.run

    def refused(repo_root, args, **kwargs):
        if args[:2] == ["worktree", "add"]:
            raise gitops.GitError("git worktree add failed: refused")
        return real_run(repo_root, args, **kwargs)

    monkeypatch.setattr(gitops, "run", refused)

    with pytest.raises(gitops.GitError, match="refused"):
        take_over_run_worktree(clone, RUN, setup_command=MARKER_SETUP)

    monkeypatch.setattr(gitops, "run", real_run)
    assert _snapshot(clone) == before


def test_a_failing_setup_in_a_reused_worktree_removes_nothing_and_says_so(project):
    git(project, "branch", BRANCH)
    take_over_run_worktree(project, RUN)
    before = _snapshot(project)

    with pytest.raises(WorktreeSetupError) as raised:
        take_over_run_worktree(project, RUN, setup_command=FAILING_SETUP)

    message = str(raised.value)
    assert "boom" in message
    assert "nothing was removed" in message and f"`ccpr runs take-over {RUN}`" in message
    assert _snapshot(project) == before
    assert _wt(project).is_dir()


@pytest.mark.parametrize("kind", ["directory", "file"])
def test_a_path_that_is_not_a_worktree_is_refused_and_left_as_it_was(project, kind):
    git(project, "branch", BRANCH)
    path = _wt(project)
    path.parent.mkdir(exist_ok=True)
    if kind == "directory":
        path.mkdir()
        (path / "mine.txt").write_text("keep\n", encoding="utf-8")
    else:
        path.write_text("keep\n", encoding="utf-8")
    before = _snapshot(project)

    with pytest.raises(WorktreeError) as raised:
        take_over_run_worktree(project, RUN)

    assert f"{path} already exists" in str(raised.value) and "remove it, or move it away" in str(raised.value)
    assert _snapshot(project) == before
    assert path.exists()


def test_a_worktree_at_the_path_on_another_branch_is_refused(project):
    git(project, "branch", BRANCH)
    git(project, "worktree", "add", "-q", "-b", "other", str(_wt(project)))
    before = _snapshot(project)

    with pytest.raises(WorktreeError) as raised:
        take_over_run_worktree(project, RUN)

    assert f"{_wt(project)} is a worktree on branch other, not on branch {BRANCH}" in str(raised.value)
    assert _snapshot(project) == before


def test_a_worktree_at_the_path_on_a_detached_head_is_refused(project):
    git(project, "branch", BRANCH)
    git(project, "worktree", "add", "-q", "--detach", str(_wt(project)))

    with pytest.raises(WorktreeError, match="is a worktree on a detached HEAD"):
        take_over_run_worktree(project, RUN)


def test_a_registered_worktree_whose_directory_is_gone_is_refused_with_the_way_out(project):
    git(project, "branch", BRANCH)
    take_over_run_worktree(project, RUN)
    subprocess.run(["rm", "-rf", str(_wt(project))], check=True)

    with pytest.raises(WorktreeError) as raised:
        take_over_run_worktree(project, RUN)

    message = str(raised.value)
    assert "its directory is missing" in message and "`git worktree prune`" in message
    assert _run_named(message, "git worktree prune", project).returncode == 0
    assert take_over_run_worktree(project, RUN).source == "local-branch"


def test_a_run_branch_checked_out_in_another_worktree_is_refused_and_the_way_out_works(tmp_path, project):
    git(project, "branch", BRANCH)
    elsewhere = tmp_path / "elsewhere"
    git(project, "worktree", "add", "-q", str(elsewhere), BRANCH)

    message = _refusal(project)

    assert f"branch {BRANCH} is checked out in another worktree, {elsewhere.resolve()}" in message
    assert f"`git worktree remove {shlex.quote(str(elsewhere.resolve()))}`" in message
    assert _run_named(message, "git worktree remove", project).returncode == 0
    assert take_over_run_worktree(project, RUN).source == "local-branch"


def test_a_run_branch_checked_out_in_the_main_checkout_is_refused(project):
    git(project, "switch", "-q", "-c", BRANCH)

    message = _refusal(project)

    assert f"branch {BRANCH} is checked out in another worktree, {project.resolve()}" in message


def test_a_worktree_still_in_the_old_location_is_refused_with_the_move_commands(project):
    worktrees.create_run_worktree(project, RUN)
    old = worktrees.legacy_worktrees_dir(project) / RUN
    old.parent.mkdir(exist_ok=True)
    git(project, "worktree", "move", str(_wt(project)), str(old))
    before = _snapshot(project)

    with pytest.raises(LegacyWorktreeLocationError) as raised:
        take_over_run_worktree(project, RUN)

    assert "still in the old location" in str(raised.value)
    assert _snapshot(project) == before
    for command in _commands(raised.value):
        subprocess.run(shlex.split(command), check=True, capture_output=True)
    assert take_over_run_worktree(project, RUN).source == "existing-worktree"


def test_a_directory_git_does_not_ignore_is_refused_before_anything_changes(project):
    git(project, "branch", BRANCH)
    (project / ".git" / "info" / "exclude").write_text("", encoding="utf-8")

    message = _refusal(project)

    assert "does not ignore .ccpr-worktrees/" in message and "`ccpr init`" in message


def test_a_detached_head_in_the_main_checkout_is_refused(project):
    git(project, "branch", BRANCH)
    git(project, "switch", "-q", "--detach")

    assert "detached HEAD" in _refusal(project)


@pytest.mark.parametrize("run_id", ["../x", "a/b", "", ".hidden", "x.lock"])
def test_a_run_id_that_is_not_a_plain_name_is_refused(project, run_id):
    before = _snapshot(project)

    with pytest.raises(WorktreeError, match="invalid run id"):
        take_over_run_worktree(project, run_id)

    assert _snapshot(project) == before


def test_remove_run_worktree_keeps_a_branch_it_did_not_create(project):
    git(project, "branch", BRANCH)
    taken = take_over_run_worktree(project, RUN)

    remove_run_worktree(project, taken)

    assert BRANCH in _branches(project)
    assert not _wt(project).exists()


def test_remove_run_worktree_names_only_what_is_really_left_of_a_kept_branch(project, monkeypatch):
    git(project, "branch", BRANCH)
    taken = take_over_run_worktree(project, RUN)
    real_run = gitops.run

    def refuses_the_worktree_removal(repo_root, args, **kwargs):
        if args[:2] == ["worktree", "remove"]:
            raise gitops.GitError("refused")
        return real_run(repo_root, args, **kwargs)

    monkeypatch.setattr(gitops, "run", refuses_the_worktree_removal)

    with pytest.raises(WorktreeError) as raised:
        remove_run_worktree(project, taken)

    assert f"branch {BRANCH}" not in str(raised.value)
    assert "its registration as a git worktree" in str(raised.value)


def test_a_created_run_worktree_still_gets_its_branch_removed(project):
    created = worktrees.create_run_worktree(project, RUN)

    assert isinstance(created, RunWorktree) and created.branch_created is True
    remove_run_worktree(project, created)

    assert BRANCH not in _branches(project)
