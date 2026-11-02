"""A tag named like an item branch must not decide whether the branch is merged."""

from _engine_test_helpers import git, init_repo

from ccpr.engine import sprintrun


def _commit(repo, name):
    (repo / name).write_text("x\n")
    git(repo, "add", name)
    git(repo, "commit", "-q", "-m", f"add {name}")


def _repo_with_an_unmerged_item_branch_and_a_merged_tag(tmp_path, item_id):
    repo = init_repo(tmp_path / "repo")
    _commit(repo, "README.md")
    start = git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip()
    git(repo, "tag", f"item/{item_id}")
    git(repo, "checkout", "-q", "-b", f"item/{item_id}")
    _commit(repo, "unmerged.md")
    git(repo, "checkout", "-q", start)
    git(repo, "checkout", "-q", "-b", "other")
    _commit(repo, "other.md")
    git(repo, "checkout", "-q", start)
    git(repo, "merge", "-q", "--no-ff", "-m", f"feat: another change ({item_id})", "other")
    return repo


def test_a_tag_named_like_an_unmerged_item_branch_does_not_make_the_item_count_as_merged(tmp_path):
    repo = _repo_with_an_unmerged_item_branch_and_a_merged_tag(tmp_path, "A")

    assert sprintrun.merged_with_own_commits(repo, "A") is False
