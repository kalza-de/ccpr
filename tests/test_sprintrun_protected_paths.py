"""`sprintrun.protected_path_changes`: which paths a non-engine commit must not touch."""

from _engine_test_helpers import git, init_repo

from ccpr.engine import sprintrun


def _commit_file(repo, relative_path, subject):
    target = repo / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("changed\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", subject)


def _repo_with_base(tmp_path):
    repo = init_repo(tmp_path / "repo")
    _commit_file(repo, "README.md", "initial")
    return repo, git(repo, "rev-parse", "HEAD").strip()


def test_a_non_engine_commit_touching_a_path_named_dot_ccpr_is_not_reported(tmp_path):
    repo, base = _repo_with_base(tmp_path)
    _commit_file(repo, ".ccpr", "feat: a file named .ccpr")

    assert sprintrun.protected_path_changes(repo, base) == []


def test_a_non_engine_commit_touching_the_project_config_is_reported(tmp_path):
    repo, base = _repo_with_base(tmp_path)
    _commit_file(repo, "ccpr.config.yml", "feat: sneaky")

    changed = sprintrun.protected_path_changes(repo, base)

    assert [path for _sha, path in changed] == ["ccpr.config.yml"]
