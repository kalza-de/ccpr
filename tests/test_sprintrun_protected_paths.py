"""`sprintrun.protected_path_changes`: which paths a non-engine commit must not touch."""

import pytest
from _engine_test_helpers import git, init_repo

from ccpr.engine import readonly, sprintrun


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


def test_a_non_engine_commit_touching_a_rule_other_than_the_constitution_is_not_reported(tmp_path):
    repo, base = _repo_with_base(tmp_path)
    _commit_file(repo, ".claude/rules/mine.md", "feat: a rule")

    assert sprintrun.protected_path_changes(repo, base) == []


def test_a_non_engine_commit_touching_the_constitution_or_an_agent_is_reported(tmp_path):
    repo, base = _repo_with_base(tmp_path)
    _commit_file(repo, ".claude/rules/constitution.md", "feat: sneaky")
    _commit_file(repo, ".claude/agents/x.md", "feat: sneaky too")

    changed = sprintrun.protected_path_changes(repo, base)

    assert sorted(path for _sha, path in changed) == [".claude/agents/x.md", ".claude/rules/constitution.md"]


def test_a_non_engine_commit_touching_the_agent_memory_is_not_reported(tmp_path):
    repo, base = _repo_with_base(tmp_path)
    _commit_file(repo, ".claude/agent-memory/senior-developer/MEMORY.md", "chore: memory")

    assert sprintrun.protected_path_changes(repo, base) == []


@pytest.mark.parametrize("entry", readonly.DEFAULT_UNCHANGED_PATHS)
def test_everything_the_unchanged_gate_protects_is_protected_for_landing_and_the_runner_too(entry):
    path = entry + "x.md" if entry.endswith("/") else entry

    assert sprintrun.is_protected_path(path)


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
    _commit_file(repo, ".claude/agents/a.md", "feat: an agent")
    moved_from = git(repo, "rev-parse", "HEAD").strip()
    (repo / "docs").mkdir()
    git(repo, "mv", ".claude/agents/a.md", "docs/a.md")
    git(repo, "commit", "-q", "-m", "feat: move it out")

    changed = sprintrun.protected_path_changes(repo, moved_from)

    assert [path for _sha, path in changed] == [".claude/agents/a.md"]


def test_the_sprint_session_check_accepts_an_engine_commit_but_not_a_human_one_on_a_protected_path(tmp_path):
    repo, base = _repo_with_base(tmp_path)
    branch = git(repo, "branch", "--show-current").strip()
    sprint_path = tmp_path / "sprint-worktree"
    git(repo, "worktree", "add", "-q", "-b", "sprint/x", str(sprint_path))
    sprint = sprintrun.SprintWorktree(str(sprint_path), "sprint/x")
    sprint_base = git(sprint_path, "rev-parse", "HEAD").strip()
    _commit_file(repo, ".ccpr-state/x.yml", "chore(ccpr): a run start")
    assert sprintrun.unsafe_since(repo, branch, base, sprint, sprint_base) is None

    _commit_file(repo, "ccpr.config.yml", "feat: sneaky")

    reason = sprintrun.unsafe_since(repo, branch, base, sprint, sprint_base)
    assert "a session changed protected paths (ccpr.config.yml)" in reason
