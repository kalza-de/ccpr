"""A run id that already has a start commit anywhere in the history is never drawn again, so the engine
commits and reports of a removed run (`ccpr cleanup`) keep one owner each.
"""

import subprocess

import pytest
from _engine_test_helpers import commit_all, git, init_repo, make_resolution
from ccpr.engine import runs, runtimeline


def _empty_commit(root, message):
    subprocess.run(["git", "-C", str(root), "commit", "-q", "--allow-empty", "-m", message], check=True)


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


@pytest.fixture
def tokens(monkeypatch):
    """The suffixes `runs.start` draws, in order; the last one repeats."""

    def use(*suffixes):
        drawn = iter(suffixes)
        last = suffixes[-1]
        monkeypatch.setattr(runs.secrets, "token_hex", lambda _n: next(drawn, last))

    return use


def _start(project, recipe="bugfix"):
    return runs.start(make_resolution(recipe, ["p5-implementation"]), recipe, project)


def test_started_run_ids_come_from_the_start_commits_of_every_branch(project):
    _empty_commit(project, "chore(ccpr): bugfix-aaaa start")
    git(project, "switch", "-q", "-c", "other")
    _empty_commit(project, "chore(ccpr): change-bbbb start\n\nbody")
    git(project, "switch", "-q", "main")

    assert runtimeline.started_run_ids(project) == {"bugfix-aaaa", "change-bbbb"}


def test_only_the_whole_subject_of_a_start_commit_counts(project):
    _empty_commit(project, "chore(ccpr): bugfix-aaaa close")
    _empty_commit(project, "chore(ccpr): bugfix-bbbb step-done\n\nchore(ccpr): bugfix-cccc start")
    _empty_commit(project, "feat: chore(ccpr): bugfix-dddd start")
    _empty_commit(project, "chore(ccpr): bugfix-eeee start of something")
    _empty_commit(project, "chore(ccpr): cleanup closed runs and inbox entries")

    assert runtimeline.started_run_ids(project) == set()


def test_a_repository_without_commits_has_no_started_run(tmp_path):
    assert runtimeline.started_run_ids(init_repo(tmp_path / "empty")) == set()


def test_a_shallow_clone_knows_only_the_history_it_has(tmp_path, project):
    _empty_commit(project, "chore(ccpr): bugfix-aaaa start")
    _empty_commit(project, "chore(ccpr): bugfix-bbbb start")
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{project}", str(clone)], check=True)

    assert runtimeline.started_run_ids(clone) == {"bugfix-bbbb"}


def test_start_draws_another_id_when_the_history_has_a_start_commit_of_it(project, tokens):
    git(project, "switch", "-q", "-c", "elsewhere")
    _empty_commit(project, "chore(ccpr): bugfix-aaaa start")
    git(project, "switch", "-q", "main")
    tokens("aaaa", "bbbb")

    state = _start(project)

    assert state.run == "bugfix-bbbb"


def test_start_still_draws_an_id_that_only_shares_a_prefix_with_a_started_one(project, tokens):
    _empty_commit(project, "chore(ccpr): bugfix-aaaa-extra start")
    _empty_commit(project, "chore(ccpr): bugfix-build-aaaa start")
    _empty_commit(project, "chore(ccpr): bugfix-aaaab start")
    tokens("aaaa")

    assert _start(project).run == "bugfix-aaaa"


def test_start_in_a_repository_without_commits_works(tmp_path, tokens):
    root = init_repo(tmp_path / "empty")
    tokens("aaaa")

    assert _start(root).run == "bugfix-aaaa"


def test_start_in_a_shallow_clone_works_and_only_avoids_the_ids_it_can_see(tmp_path, project, tokens):
    _empty_commit(project, "chore(ccpr): bugfix-aaaa start")
    _empty_commit(project, "chore(ccpr): bugfix-bbbb start")
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{project}", str(clone)], check=True)
    tokens("aaaa", "bbbb", "cccc")

    assert _start(clone).run == "bugfix-aaaa"  # not visible in the shallow history: the file system decides


def test_the_history_is_read_once_however_many_ids_are_drawn(project, tokens, monkeypatch):
    for suffix in ("aaaa", "bbbb", "cccc", "dddd"):
        _empty_commit(project, f"chore(ccpr): bugfix-{suffix} start")
    tokens("aaaa", "bbbb", "cccc", "dddd", "eeee")
    history_reads = []
    real = runtimeline.gitops.run

    def counting_run(root, args, **kwargs):
        if "--all" in args:
            history_reads.append(args)
        return real(root, args, **kwargs)

    monkeypatch.setattr(runtimeline.gitops, "run", counting_run)

    state = _start(project)

    assert state.run == "bugfix-eeee"
    assert len(history_reads) == 1


def _break_a_ref(root):
    (root / ".git" / "refs" / "heads" / "broken").write_text("1" * 40 + "\n", encoding="utf-8")
    log = subprocess.run(["git", "-C", str(root), "log", "--all"], capture_output=True, text=True)
    assert log.returncode != 0  # the premise: a ref to a missing object makes `git log --all` fatal


def test_start_works_in_a_repository_with_a_broken_ref(project, tokens):
    _empty_commit(project, "chore(ccpr): bugfix-aaaa start")
    _break_a_ref(project)
    tokens("aaaa")

    state = _start(project)

    assert state.run == "bugfix-aaaa"  # no readable history: no id counts as taken
    assert git(project, "rev-list", "--count", "HEAD").strip() == "3"  # initial, the older start, the new start


def test_start_with_a_broken_ref_still_avoids_an_id_whose_run_file_exists(project, tokens):
    tokens("aaaa", "bbbb")
    first = _start(project)
    assert first.run == "bugfix-aaaa"
    _break_a_ref(project)
    tokens("aaaa", "bbbb")

    assert _start(project).run == "bugfix-bbbb"


def test_started_run_ids_of_a_broken_history_are_none(project):
    _empty_commit(project, "chore(ccpr): bugfix-aaaa start")
    _break_a_ref(project)

    assert runtimeline.started_run_ids(project) == set()
