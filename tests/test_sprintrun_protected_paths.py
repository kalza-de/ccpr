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


def test_an_engine_commit_touching_a_protected_path_is_skipped_for_the_sprint_check(tmp_path):
    repo, base = _repo_with_base(tmp_path)
    _commit_file(repo, ".ccpr-state/x.yml", "chore(ccpr): a run start")

    assert sprintrun.protected_path_changes(repo, base) == []


def test_an_engine_commit_touching_a_protected_path_is_reported_when_engine_commits_are_not_skipped(tmp_path):
    repo, base = _repo_with_base(tmp_path)
    _commit_file(repo, ".ccpr-state/x.yml", "chore(ccpr): a run start")

    changed = sprintrun.protected_path_changes(repo, base, skip_engine_commits=False)

    assert [path for _sha, path in changed] == [".ccpr-state/x.yml"]


def test_a_rename_out_of_a_protected_directory_is_reported_with_the_old_path(tmp_path):
    repo, base = _repo_with_base(tmp_path)
    _commit_file(repo, ".claude/rules/a.md", "feat: a rule")
    moved_from = git(repo, "rev-parse", "HEAD").strip()
    (repo / "docs").mkdir()
    git(repo, "mv", ".claude/rules/a.md", "docs/a.md")
    git(repo, "commit", "-q", "-m", "feat: move it out")

    changed = sprintrun.protected_path_changes(repo, moved_from)

    assert [path for _sha, path in changed] == [".claude/rules/a.md"]


def test_the_sprint_session_check_accepts_an_engine_commit_but_not_a_human_one_on_a_protected_path(tmp_path):
    repo, base = _repo_with_base(tmp_path)
    branch = git(repo, "branch", "--show-current").strip()
    _commit_file(repo, ".ccpr-state/x.yml", "chore(ccpr): a run start")
    assert sprintrun.unsafe_since(repo, branch, base) is None

    _commit_file(repo, "ccpr.config.yml", "feat: sneaky")

    assert "a session changed protected paths (ccpr.config.yml)" in sprintrun.unsafe_since(repo, branch, base)
