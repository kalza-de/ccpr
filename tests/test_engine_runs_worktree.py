"""`runs.start` of a recipe with `worktree: true`: the run's own worktree and branch,
its setup, the order (the run is written only once both exist) and the cleanup.
"""

import re
import shlex
import shutil
import subprocess
import sys

import pytest

from ccpr import atomic
from ccpr.engine import gitops, runs, worktrees
from ccpr.engine.worktrees import WorktreeError, WorktreeSetupError

from _engine_test_helpers import commit_all, git, init_repo, make_resolution, make_work_item, FILES_WORK_ITEMS_CONFIG

MARKER_SETUP = f'{sys.executable} -c \'open("setup-ran", "w").write("ok")\''
FAILING_SETUP = f"{sys.executable} -c 'import sys; sys.exit(3)'"


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "README.md").write_text("project\n")
    (root / ".gitignore").write_text("setup-ran\n")
    commit_all(root, "initial project state")
    return root


def _resolution(worktree=True, **kwargs):
    return make_resolution("change", ["build", "review"], worktree=worktree, **kwargs)


def _fixed_ids(monkeypatch, *ids):
    tokens = iter(ids)
    monkeypatch.setattr(runs.secrets, "token_hex", lambda n: next(tokens))


def _wt(project, run_id):
    return worktrees.worktrees_dir(project) / run_id


def _branches(project):
    return git(project, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()


def _head(project):
    return git(project, "rev-parse", "HEAD").strip()


def _run_files(project):
    runs_dir = project / ".ccpr-state" / "runs"
    return sorted(p.name for p in runs_dir.iterdir()) if runs_dir.exists() else []


def _nothing_left(project, head, branches):
    assert _head(project) == head
    assert _branches(project) == branches
    assert _run_files(project) == []
    assert not worktrees.worktrees_dir(project).exists() or list(worktrees.worktrees_dir(project).iterdir()) == []
    assert git(project, "worktree", "list", "--porcelain").count("worktree ") == 1


def test_start_creates_the_runs_worktree_on_its_branch_runs_the_setup_and_records_it(project):
    integration = gitops.current_branch(project)

    state = runs.start(_resolution(), "change", project, setup_command=MARKER_SETUP)

    wt = _wt(project, state.run)
    assert git(wt, "branch", "--show-current").strip() == f"run/{state.run}"
    assert (wt / "README.md").exists()
    assert (wt / "setup-ran").read_text() == "ok"
    assert state.worktree is True
    assert runs.load_run(project, state.run).worktree is True
    committed = git(project, "show", f"HEAD:.ccpr-state/runs/{state.run}.md")
    assert "worktree: true" in committed
    assert gitops.current_branch(project) == integration
    assert git(project, "log", "-1", "--format=%s").strip() == f"chore(ccpr): {state.run} start"


def test_start_creates_the_run_worktree_inside_the_project(project):
    state = runs.start(_resolution(), "change", project)

    assert _wt(project, state.run) == project.resolve() / ".ccpr-worktrees" / state.run
    assert _wt(project, state.run).is_dir()
    assert not (project.parent / "project.worktrees").exists()


def test_start_refuses_when_the_worktrees_directory_is_not_ignored_and_changes_nothing(tmp_path):
    root = init_repo(tmp_path / "unignored", ignore_worktrees=False)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    head, branches = _head(root), _branches(root)

    with pytest.raises(WorktreeError) as refusal:
        runs.start(_resolution(), "change", root)

    assert "`ccpr init`" in str(refusal.value) and ".gitignore" in str(refusal.value)
    _nothing_left(root, head, branches)
    assert git(root, "log", "-1", "--format=%s").strip() == "initial project state"


def test_the_worktree_is_made_before_the_run_file_is_written(project, monkeypatch):
    seen = {}
    real_create = worktrees.create_run_worktree

    def create_and_look(project_root, run_id, *args, **kwargs):
        seen["run files before"] = _run_files(project)
        seen["run id"] = run_id
        return real_create(project_root, run_id, *args, **kwargs)

    monkeypatch.setattr(worktrees, "create_run_worktree", create_and_look)

    state = runs.start(_resolution(), "change", project)

    assert seen == {"run files before": [], "run id": state.run}
    assert _run_files(project) == [f"{state.run}.md"]


def test_start_of_a_recipe_without_the_field_creates_no_worktree_branch_or_record(project):
    branches = _branches(project)

    state = runs.start(_resolution(worktree=False), "change", project, setup_command=MARKER_SETUP)

    assert state.worktree is False
    assert _branches(project) == branches
    assert not worktrees.worktrees_dir(project).exists()
    assert "worktree" not in (project / ".ccpr-state" / "runs" / f"{state.run}.md").read_text()


def test_start_of_a_worktree_recipe_without_a_setup_command_runs_no_setup(project):
    state = runs.start(_resolution(), "change", project)

    assert _wt(project, state.run).is_dir()
    assert not (_wt(project, state.run) / "setup-ran").exists()


def test_a_failing_setup_leaves_no_run_file_commit_worktree_or_branch(project):
    head, branches = _head(project), _branches(project)

    with pytest.raises(WorktreeSetupError, match=r"exit status 3"):
        runs.start(_resolution(), "change", project, setup_command=FAILING_SETUP)

    _nothing_left(project, head, branches)


def test_a_failing_setup_leaves_the_work_item_untouched(project):
    item = make_work_item(project, type="task")
    commit_all(project, "item")
    head = _head(project)
    resolution = _resolution(work_item_mode="required")

    with pytest.raises(WorktreeSetupError):
        runs.start(
            resolution,
            "change",
            project,
            work_item=item,
            work_items_config=FILES_WORK_ITEMS_CONFIG,
            setup_command=FAILING_SETUP,
        )

    assert _head(project) == head
    assert _run_files(project) == []
    assert "state: open" in (next((project / ".ccpr-state").rglob(f"{item}.md"))).read_text()


def test_an_existing_run_branch_of_the_chosen_id_is_refused_and_left_alone(project, monkeypatch):
    _fixed_ids(monkeypatch, "aaaa")
    git(project, "branch", "run/change-aaaa")
    head, branches = _head(project), _branches(project)

    with pytest.raises(WorktreeError, match=r"branch run/change-aaaa already exists"):
        runs.start(_resolution(), "change", project, setup_command=MARKER_SETUP)

    assert _head(project) == head
    assert _branches(project) == branches
    assert _run_files(project) == []
    assert not _wt(project, "change-aaaa").exists()


def test_anything_at_the_chosen_path_is_refused_and_left_alone(project, monkeypatch):
    _fixed_ids(monkeypatch, "aaaa")
    occupant = _wt(project, "change-aaaa")
    occupant.mkdir(parents=True)
    (occupant / "mine.txt").write_text("keep\n")
    head, branches = _head(project), _branches(project)

    with pytest.raises(WorktreeError, match=r"already exists"):
        runs.start(_resolution(), "change", project, setup_command=MARKER_SETUP)

    assert _head(project) == head and _branches(project) == branches and _run_files(project) == []
    assert (occupant / "mine.txt").read_text() == "keep\n"
    assert not (occupant / "setup-ran").exists()


def test_a_run_id_whose_run_file_exists_is_skipped_without_building_a_worktree_for_it(project, monkeypatch):
    _fixed_ids(monkeypatch, "aaaa", "aaaa", "bbbb")
    first = runs.start(_resolution(), "change", project)

    second = runs.start(_resolution(), "change", project)

    assert (first.run, second.run) == ("change-aaaa", "change-bbbb")
    assert _wt(project, "change-bbbb").is_dir()
    assert _branches(project).count("run/change-bbbb") == 1


def test_a_detached_head_in_the_main_checkout_is_refused_with_nothing_written(project):
    git(project, "checkout", "-q", "--detach")
    head, branches = _head(project), _branches(project)

    with pytest.raises(WorktreeError, match=r"detached HEAD"):
        runs.start(_resolution(), "change", project)

    _nothing_left(project, head, branches)


def test_a_commit_that_fails_removes_the_run_file_worktree_and_branch(project, monkeypatch):
    head, branches = _head(project), _branches(project)

    def failing_commit(*args, **kwargs):
        raise gitops.GitError("commit failed")

    monkeypatch.setattr(gitops, "commit_only", failing_commit)

    with pytest.raises(gitops.GitError, match="commit failed"):
        runs.start(_resolution(), "change", project, setup_command=MARKER_SETUP)

    _nothing_left(project, head, branches)


def test_an_interrupt_after_the_commit_keeps_the_committed_run_and_its_worktree(project, monkeypatch):
    real_commit = gitops.commit_only

    def commit_then_interrupt(*args, **kwargs):
        real_commit(*args, **kwargs)
        raise KeyboardInterrupt

    monkeypatch.setattr(gitops, "commit_only", commit_then_interrupt)

    with pytest.raises(KeyboardInterrupt):
        runs.start(_resolution(), "change", project)

    (run_file,) = _run_files(project)
    run_id = run_file.removesuffix(".md")
    assert _wt(project, run_id).is_dir()
    assert f"run/{run_id}" in _branches(project)


def test_a_failing_cleanup_after_a_failed_commit_does_not_hide_the_commit_error(project, monkeypatch):
    def failing_commit(*args, **kwargs):
        raise gitops.GitError("commit failed")

    def failing_removal(*args, **kwargs):
        raise WorktreeError("cannot remove")

    monkeypatch.setattr(gitops, "commit_only", failing_commit)
    monkeypatch.setattr(worktrees, "remove_run_worktree", failing_removal)

    with pytest.raises(gitops.GitError, match="commit failed"):
        runs.start(_resolution(), "change", project)

    assert _run_files(project) == []


def test_a_run_file_that_is_taken_after_the_worktree_was_made_removes_that_worktree_and_tries_another_id(
    project, monkeypatch
):
    _fixed_ids(monkeypatch, "aaaa", "bbbb")
    real_create = atomic.create_exclusive
    calls = []

    def lose_the_first(path, text):
        calls.append(path.name)
        return False if len(calls) == 1 else real_create(path, text)

    monkeypatch.setattr(atomic, "create_exclusive", lose_the_first)

    state = runs.start(_resolution(), "change", project, setup_command=MARKER_SETUP)

    assert state.run == "change-bbbb"
    assert not _wt(project, "change-aaaa").exists()
    assert "run/change-aaaa" not in _branches(project)
    assert _wt(project, "change-bbbb").is_dir()


def test_a_commit_that_fails_for_a_recipe_without_the_field_removes_no_worktree(project, monkeypatch):
    removals = []

    def failing_commit(*args, **kwargs):
        raise gitops.GitError("commit failed")

    monkeypatch.setattr(gitops, "commit_only", failing_commit)
    monkeypatch.setattr(worktrees, "remove_run_worktree", lambda *args: removals.append(args))

    with pytest.raises(gitops.GitError, match="commit failed"):
        runs.start(_resolution(worktree=False), "change", project)

    assert removals == []
    assert _run_files(project) == []


def test_a_recipe_without_the_field_never_calls_the_worktree_code(project, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("worktree code called")

    monkeypatch.setattr(worktrees, "create_run_worktree", forbidden)
    monkeypatch.setattr(worktrees, "remove_run_worktree", forbidden)

    state = runs.start(_resolution(worktree=False), "change", project)

    assert state.worktree is False


# -- _create_run_file ----------------------------------------------------------


def _state_for(recipe_id):
    from ccpr.schema.run import RunState

    return lambda run_id: RunState(
        run=run_id,
        status="open",
        recipe=recipe_id,
        recipe_version=1,
        ccpr_ref="abc",
        phase="build",
        iteration=0,
        gate_attempts=0,
        decisions=[],
    )


def test_a_prepared_id_that_loses_the_race_for_its_file_is_undone_and_another_id_is_tried(tmp_path, monkeypatch):
    _fixed_ids(monkeypatch, "aaaa", "bbbb")
    events = []
    real_create = atomic.create_exclusive
    calls = []

    def create_losing_the_first(path, text):
        calls.append(path.name)
        return False if len(calls) == 1 else real_create(path, text)

    monkeypatch.setattr(atomic, "create_exclusive", create_losing_the_first)

    def prepare(run_id):
        events.append(("prepare", run_id))
        return lambda: events.append(("undo", run_id))

    state, _path = runs._create_run_file(tmp_path, "change", _state_for("change"), prepare=prepare)

    assert state.run == "change-bbbb"
    assert events == [("prepare", "change-aaaa"), ("undo", "change-aaaa"), ("prepare", "change-bbbb")]


def test_a_prepared_id_is_undone_when_creating_its_file_raises(tmp_path, monkeypatch):
    events = []

    def failing_create(path, text):
        raise OSError("disk full")

    monkeypatch.setattr(atomic, "create_exclusive", failing_create)

    with pytest.raises(OSError, match="disk full"):
        runs._create_run_file(
            tmp_path, "change", _state_for("change"), prepare=lambda run_id: lambda: events.append(run_id)
        )

    assert len(events) == 1


def test_an_undo_that_fails_while_creating_the_file_raised_does_not_hide_that_error(tmp_path, monkeypatch):
    def failing_create(path, text):
        raise OSError("disk full")

    def failing_undo():
        raise WorktreeError("cannot remove")

    monkeypatch.setattr(atomic, "create_exclusive", failing_create)

    with pytest.raises(OSError, match="disk full"):
        runs._create_run_file(tmp_path, "change", _state_for("change"), prepare=lambda run_id: failing_undo)


def _refuse_removing_worktrees(monkeypatch):
    real_run = gitops.run

    def refuse(repo_root, args, **kwargs):
        if args[:2] == ["worktree", "remove"]:
            raise gitops.GitError("git worktree remove failed: refused")
        return real_run(repo_root, args, **kwargs)

    monkeypatch.setattr(gitops, "run", refuse)
    return real_run


def _run_the_way_out(project, error, run_id, monkeypatch, real_run):
    message = str(error)
    assert f"still there: the directory {_wt(project, run_id)}, its registration as a git worktree" in message
    way_out = message.split("remove it by hand:", 1)[1]
    assert f"delete the directory {_wt(project, run_id)}" in way_out
    monkeypatch.setattr(gitops, "run", real_run)
    shutil.rmtree(_wt(project, run_id))
    for command in re.findall(r"`([^`]+)`", way_out):
        argv = shlex.split(command)
        assert argv[:2] in (["git", "worktree"], ["git", "branch"]), command
        subprocess.run(["git", "-C", str(project), *argv[1:]], check=True, capture_output=True)
    assert f"run/{run_id}" not in _branches(project)
    assert git(project, "worktree", "list", "--porcelain").count("worktree ") == 1


def test_a_failed_removal_after_a_failed_commit_names_what_is_left_and_commands_that_remove_it(project, monkeypatch):
    _fixed_ids(monkeypatch, "aaaa")

    def failing_commit(*args, **kwargs):
        raise gitops.GitError("commit failed")

    monkeypatch.setattr(gitops, "commit_only", failing_commit)
    real_run = _refuse_removing_worktrees(monkeypatch)

    with pytest.raises(gitops.GitError) as caught:
        runs.start(_resolution(), "change", project)

    assert str(caught.value).startswith("commit failed")
    assert "could not be removed completely" in str(caught.value)
    assert _run_files(project) == []
    _run_the_way_out(project, caught.value, "change-aaaa", monkeypatch, real_run)


def test_a_failed_removal_after_the_run_file_could_not_be_created_names_what_is_left_and_commands_that_remove_it(
    project, monkeypatch
):
    _fixed_ids(monkeypatch, "aaaa")

    def failing_create(path, text):
        raise OSError("disk full")

    monkeypatch.setattr(atomic, "create_exclusive", failing_create)
    real_run = _refuse_removing_worktrees(monkeypatch)

    with pytest.raises(OSError) as caught:
        runs.start(_resolution(), "change", project)

    assert str(caught.value).startswith("disk full")
    assert "could not be removed completely" in str(caught.value)
    _run_the_way_out(project, caught.value, "change-aaaa", monkeypatch, real_run)


def test_a_failed_removal_after_an_interrupted_commit_names_what_is_left_on_stderr(project, monkeypatch, capsys):
    _fixed_ids(monkeypatch, "aaaa")

    def interrupted_commit(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(gitops, "commit_only", interrupted_commit)
    _refuse_removing_worktrees(monkeypatch)

    with pytest.raises(KeyboardInterrupt):
        runs.start(_resolution(), "change", project)

    assert "still there: the directory" in capsys.readouterr().err


@pytest.mark.parametrize("error", [OSError(28, "no space left"), ValueError(5)], ids=["two-arguments", "not-a-string"])
def test_a_failed_undo_reports_on_stderr_for_an_error_whose_message_cannot_take_it(
    tmp_path, monkeypatch, capsys, error
):
    def failing_create(path, text):
        raise error

    def failing_undo():
        raise WorktreeError("still there: the directory x")

    monkeypatch.setattr(atomic, "create_exclusive", failing_create)
    args_before = error.args

    with pytest.raises(type(error)) as caught:
        runs._create_run_file(tmp_path, "change", _state_for("change"), prepare=lambda run_id: failing_undo)

    assert caught.value.args == args_before
    assert "still there: the directory x" in capsys.readouterr().err


def test_the_run_file_is_not_on_the_run_branch_which_stays_at_the_commit_before_the_start_commit(project):
    before_start = _head(project)

    state = runs.start(_resolution(), "change", project)

    assert git(project, "rev-parse", f"refs/heads/run/{state.run}").strip() == before_start
    assert _head(project) != before_start
    assert not (_wt(project, state.run) / ".ccpr-state" / "runs" / f"{state.run}.md").exists()
    assert (project / ".ccpr-state" / "runs" / f"{state.run}.md").is_file()
