"""`readonly` seeds its throwaway index from `HEAD` and treats only an unborn branch
(no commit yet) as "nothing to seed"; every other failure to read `HEAD`'s tree
is an error, never a silently different baseline.
"""

import pytest

from ccpr.engine import gitops, readonly

from _cli_engine_test_helpers import make_project, run_ccpr
from _engine_test_helpers import commit_all, git, init_repo


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


def _head_ref_file(project):
    return project / ".git" / git(project, "symbolic-ref", "HEAD").strip()


def _garbage_in_the_head_ref(project):
    _head_ref_file(project).write_text("garbage\n")


def _missing_head_tree_object(project):
    tree = git(project, "rev-parse", "HEAD^{tree}").strip()
    (project / ".git" / "objects" / tree[:2] / tree[2:]).unlink()


def _missing_head_commit_object(project):
    commit = git(project, "rev-parse", "HEAD").strip()
    (project / ".git" / "objects" / commit[:2] / commit[2:]).unlink()


def _detached_head_on_a_missing_commit(project):
    (project / ".git" / "HEAD").write_text("1" * 40 + "\n")


def _packed_head_ref_with_a_missing_commit(project):
    git(project, "pack-refs", "--all")
    packed = project / ".git" / "packed-refs"
    lines = [
        "1" * 40 + line[40:] if line[:1] not in "#^" and len(line) > 40 else line
        for line in packed.read_text().splitlines()
    ]
    packed.write_text("\n".join(lines) + "\n")


CORRUPTIONS = [
    _garbage_in_the_head_ref,
    _missing_head_tree_object,
    _missing_head_commit_object,
    _detached_head_on_a_missing_commit,
    _packed_head_ref_with_a_missing_commit,
]


def test_an_unborn_branch_still_gets_a_baseline_that_sees_new_files(tmp_path):
    root = init_repo(tmp_path / "fresh")
    (root / "a.txt").write_text("a\n")
    baseline = readonly.compute_baseline(root)

    (root / "b.txt").write_text("b\n")

    assert len(baseline.tree) == 40
    assert readonly.changed_paths(root, baseline.tree, ["."]) == ["b.txt"]


@pytest.mark.parametrize("corrupt", CORRUPTIONS, ids=lambda f: f.__name__.strip("_"))
def test_a_head_that_cannot_be_read_is_a_git_error_not_an_empty_seed(project, corrupt):
    corrupt(project)

    with pytest.raises(gitops.GitError):
        readonly.compute_baseline(project)


def test_runs_start_with_an_unreadable_head_tree_is_one_engine_error_line_and_starts_no_run(tmp_path):
    project_root = make_project(tmp_path)
    _missing_head_tree_object(project_root)

    result = run_ccpr(project_root, "runs", "start", "bugfix")

    assert result.returncode == 1
    assert result.stdout == ""
    [line] = result.stderr.splitlines()
    assert line.startswith("ccpr runs: error: git read-tree HEAD failed in ")
    assert "unexpected" not in result.stderr
    assert not list((project_root / ".ccpr-state").glob("runs/*.md"))
