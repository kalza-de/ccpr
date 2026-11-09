"""How `readonly` lists the files of the working tree for every scope: the whole
project (`.`) and a narrower scope go through the same list-then-add path.
"""

import os
from pathlib import Path

import pytest

from ccpr.engine import readonly

from _cli_engine_test_helpers import make_project, run_ccpr
from _engine_test_helpers import commit_all, git, init_repo


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


def _ignore_and_fill_the_excluded_directories(project, ignored=(".ccpr-state/", ".claude/agent-memory/")):
    (project / ".gitignore").write_text("".join(f"{pattern}\n" for pattern in ignored))
    commit_all(project, "ignore engine state and agent memory")
    (project / ".ccpr-state" / "runs").mkdir(parents=True)
    (project / ".ccpr-state" / "runs" / "r.md").write_text("run\n")
    (project / ".claude" / "agent-memory").mkdir(parents=True)
    (project / ".claude" / "agent-memory" / "m.md").write_text("memory\n")


def test_a_gitignore_that_matches_the_excluded_directories_does_not_stop_the_baseline(project):
    _ignore_and_fill_the_excluded_directories(project)

    baseline = readonly.compute_baseline(project)
    (project / "src.py").write_text("print('hi')\n")
    (project / ".ccpr-state" / "runs" / "r.md").write_text("changed\n")

    assert len(baseline.tree) == 40
    assert readonly.changed_paths(project, baseline.tree, ["."]) == ["src.py"]


def test_runs_start_works_when_gitignore_matches_the_agent_memory(tmp_path):
    # A project cannot ignore `.ccpr-state/`: the commit helpers refuse it (test_cli_engine_ignored_state.py);
    # only the agent memory directory is ignored here.
    project_root = make_project(tmp_path)
    _ignore_and_fill_the_excluded_directories(project_root, ignored=(".claude/agent-memory/",))

    result = run_ccpr(project_root, "runs", "start", "bugfix")

    assert result.returncode == 0, result.stderr
    assert "ccpr runs: error" not in result.stderr


def test_a_same_size_edit_under_a_narrow_scope_is_seen(project):
    # Same set-up as the whole-project test in test_engine_readonly.py (a stat-clean
    # entry in a real index that is not newer than the file), with the scope
    # narrowed to the file: seeding from the real index instead of `HEAD` hides it.
    git(project, "config", "core.trustctime", "false")
    pinned = 1_700_000_000
    tracked = project / "ccpr.config.yml"
    tracked.write_text("version: 1\n")
    os.utime(tracked, (pinned, pinned))
    commit_all(project, "add config")
    os.utime(Path(git(project, "rev-parse", "--absolute-git-dir").strip()) / "index", (pinned, pinned))
    base = readonly.compute_content_base(project)

    tracked.write_text("version: 2\n")
    os.utime(tracked, (pinned, pinned))

    assert readonly.changed_paths(project, base, ["ccpr.config.yml"]) == ["ccpr.config.yml"]


def _many_files_with_long_names(root, count):
    """`count` untracked files whose names together exceed any argv limit."""
    padding = "x" * 100
    for i in range(count):
        directory = root / "big" / f"d{i % 50:02}_{padding}"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"f{i}_{padding}").write_text("a\n")


@pytest.mark.parametrize("scope", [["."], ["big/"]])
def test_very_many_files_do_not_hit_an_argument_limit(project, scope):
    _many_files_with_long_names(project, 10_000)

    baseline_tree = readonly._content_tree_hash(project, scope)
    changed = project / "big" / f"d07_{'x' * 100}" / f"f7_{'x' * 100}"
    changed.write_text("b\n")

    assert len(baseline_tree) == 40
    assert readonly.changed_paths(project, baseline_tree, scope) == [changed.relative_to(project).as_posix()]


@pytest.mark.parametrize("scope", [["."], ["*.md"]])
def test_a_file_name_that_looks_like_pathspec_magic_is_staged_literally(project, scope):
    base = readonly.compute_content_base(project)
    (project / ":(exclude)odd.md").write_text("odd\n")
    (project / ":!odd2.md").write_text("odd\n")
    (project / "plain.md").write_text("plain\n")

    assert readonly.changed_paths(project, base, scope) == [":!odd2.md", ":(exclude)odd.md", "plain.md"]


def test_a_file_removed_from_the_real_index_and_the_disk_is_absent_from_the_baseline_without_a_false_change(project):
    # The baseline follows the working tree, not the real index: a tracked file
    # that was unstaged and deleted is absent, and the check agrees.
    (project / "notes.md").write_text("notes\n")
    commit_all(project, "add notes")
    git(project, "rm", "--cached", "-q", "notes.md")
    (project / "notes.md").unlink()

    base = readonly.compute_content_base(project)

    assert "notes.md" not in git(project, "ls-tree", "-r", "--name-only", base).splitlines()
    assert readonly.changed_paths(project, base, ["."]) == []


def _tree_names(project, tree):
    return git(project, "ls-tree", "-r", "--name-only", "-z", tree).split("\0")


@pytest.mark.parametrize("scope", [["."], ["*.txt"]])
@pytest.mark.parametrize("lead", [" ", "\t", "\n"], ids=["space", "tab", "newline"])
def test_a_file_name_that_starts_with_whitespace_is_staged_under_its_own_name(project, scope, lead):
    (project / f"{lead}lead.txt").write_text("lead\n")
    (project / "b.txt").write_text("b\n")

    base = readonly.compute_content_base(project)
    names = _tree_names(project, base)
    (project / f"{lead}lead.txt").write_text("changed\n")

    assert f"{lead}lead.txt" in names
    assert "b.txt" in names
    assert readonly.changed_paths(project, base, scope) == [f"{lead}lead.txt"]


@pytest.mark.parametrize("lead", [" ", "\t", "\n"], ids=["space", "tab", "newline"])
def test_a_force_added_ignored_file_with_a_whitespace_leading_name_is_staged(project, lead):
    (project / ".gitignore").write_text("*.log\n")
    commit_all(project, "ignore logs")
    (project / f"{lead}ign.log").write_text("ignored\n")
    git(project, "add", "-f", "--", f"{lead}ign.log")

    base = readonly.compute_content_base(project)

    assert f"{lead}ign.log" in _tree_names(project, base)


def test_an_untracked_embedded_repo_is_recorded_as_a_gitlink_at_its_head_commit(project):
    # What `git add -A -- .` did before the list-then-add path: an embedded repo
    # is not entered, it is recorded as a gitlink (mode 160000) at its own HEAD.
    embedded = project / "emb"
    init_repo(embedded)
    (embedded / "inner.txt").write_text("inner\n")
    commit_all(embedded, "inner commit")
    embedded_head = git(embedded, "rev-parse", "HEAD").strip()

    base = readonly.compute_content_base(project)

    assert git(project, "ls-tree", base, "emb").strip() == f"160000 commit {embedded_head}\temb"
    assert "emb/inner.txt" not in _tree_names(project, base)
