"""Tests for `ccpr.engine.readonly`: the git baseline a `read_only`
phase's gate compares against to detect whether anything changed.
"""

import os
import subprocess
import tempfile
from pathlib import Path

import pytest

from ccpr.engine import gitops, readonly

from _engine_test_helpers import commit_all, git, init_repo

FIXTURES = Path(__file__).parent / "fixtures"


def _baseline_changed(project, baseline):
    """What a read-only phase's gate asks: anything under the whole project differs from the baseline."""
    return bool(readonly.changed_paths(project, baseline.tree, ["."]))


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    init_repo(root)
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


def test_compute_baseline_returns_a_phase_and_a_tree_hash(project):
    baseline = readonly.compute_baseline(project, phase="review")

    assert baseline.phase == "review"
    assert len(baseline.tree) == 40


def test_baseline_unchanged_when_nothing_changes(project):
    baseline = readonly.compute_baseline(project)

    assert _baseline_changed(project, baseline) is False


def test_baseline_changed_by_a_file_outside_ccpr_state(project):
    baseline = readonly.compute_baseline(project)
    (project / "src.py").write_text("print('hi')\n")

    assert _baseline_changed(project, baseline) is True


def test_baseline_unchanged_by_a_file_inside_ccpr_state(project):
    state_dir = project / ".ccpr-state" / "runs"
    state_dir.mkdir(parents=True)
    baseline = readonly.compute_baseline(project)

    (state_dir / "some-run.md").write_text("---\nrun: x\n---\n")

    assert _baseline_changed(project, baseline) is False


def test_baseline_unchanged_by_a_tracked_change_inside_ccpr_state(project):
    """A tracked `.ccpr-state/` file (already committed once, e.g. an
    earlier run's boundary commit) edited further during the read-only
    phase must not trip the check either -- not just a brand new
    untracked one.
    """
    state_dir = project / ".ccpr-state" / "runs"
    state_dir.mkdir(parents=True)
    (state_dir / "some-run.md").write_text("---\nrun: x\n---\n")
    commit_all(project, "a run boundary commit")
    baseline = readonly.compute_baseline(project)

    (state_dir / "some-run.md").write_text("---\nrun: x\nphase: p2\n---\n")

    assert _baseline_changed(project, baseline) is False


def test_baseline_unchanged_by_an_agent_writing_its_own_memory(project):
    memory_dir = project / ".claude" / "agent-memory" / "debugger"
    memory_dir.mkdir(parents=True)
    baseline = readonly.compute_baseline(project)

    (memory_dir / "MEMORY.md").write_text("- an instinct\n")

    assert _baseline_changed(project, baseline) is False


def test_baseline_unchanged_by_a_tracked_change_inside_agent_memory(project):
    memory_dir = project / ".claude" / "agent-memory" / "debugger"
    memory_dir.mkdir(parents=True)
    (memory_dir / "MEMORY.md").write_text("- an instinct\n")
    commit_all(project, "an agent memory committed earlier")
    baseline = readonly.compute_baseline(project)

    (memory_dir / "MEMORY.md").write_text("- an instinct\n- another\n")

    assert _baseline_changed(project, baseline) is False


def test_baseline_changed_by_a_change_under_the_directory_an_agent_memory_symlink_points_to(project):
    (project / "src").mkdir()
    (project / "src" / "app.py").write_text("x = 1\n")
    (project / ".claude").mkdir()
    (project / ".claude" / "agent-memory").symlink_to("../src")
    commit_all(project, "a memory directory that is a symlink into the sources")
    baseline = readonly.compute_baseline(project)

    (project / "src" / "app.py").write_text("x = 2\n")

    assert _baseline_changed(project, baseline) is True


@pytest.mark.parametrize(
    "relative_path",
    [
        ".claude/agent-memory-evil/x",
        ".claude/agents/x",
        ".claude/agent-memory.md",
        "docs/.claude/agent-memory/x/MEMORY.md",
        ".claude/settings.json",
    ],
)
def test_baseline_changed_by_a_file_that_only_looks_like_agent_memory(project, relative_path):
    baseline = readonly.compute_baseline(project)
    target = project / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)

    target.write_text("x\n")

    assert _baseline_changed(project, baseline) is True


def test_baseline_changed_by_a_new_commit_touching_a_project_file(project):
    baseline = readonly.compute_baseline(project)
    (project / "README.md").write_text("project, updated\n")
    commit_all(project, "a commit made during a read-only phase")

    assert _baseline_changed(project, baseline) is True


def test_baseline_unchanged_by_a_commit_touching_only_ccpr_state(project):
    """Regression (IC-75): a failed gate verdict commits the run file
    (`gitops.commit_only()`, touching only `.ccpr-state/`) -- that must
    never trip the read-only check on its own, even though it moves
    `HEAD`. The bug this guards against: comparing `HEAD` identity
    instead of content meant every retry after one legitimate failure
    was rejected, on an otherwise clean tree.
    """
    baseline = readonly.compute_baseline(project)

    state_dir = project / ".ccpr-state" / "runs"
    state_dir.mkdir(parents=True)
    run_file = state_dir / "some-run.md"
    run_file.write_text("---\nrun: x\n---\n")
    gitops.commit_only(project, ".ccpr-state/runs/some-run.md", "chore(ccpr): gate-fail boundary")

    assert _baseline_changed(project, baseline) is False


def test_regression_gate_retry_passes_after_a_gate_fail_commit_and_a_revert(project):
    """Full regression scenario (IC-75): a read-only phase's gate fails
    on a real change; the change is reverted; the *next* gate call must
    pass, even though the engine's own gate-fail commit (touching only
    `.ccpr-state/`) already moved `HEAD` in between.
    """
    baseline = readonly.compute_baseline(project)

    (project / "orchestrator-edit.md").write_text("oops\n")
    assert _baseline_changed(project, baseline) is True

    (project / "orchestrator-edit.md").unlink()
    state_dir = project / ".ccpr-state" / "runs"
    state_dir.mkdir(parents=True)
    run_file = state_dir / "some-run.md"
    run_file.write_text("---\nrun: x\nlast_gate: failed\n---\n")
    gitops.commit_only(project, ".ccpr-state/runs/some-run.md", "chore(ccpr): gate-fail boundary")

    assert _baseline_changed(project, baseline) is False


def test_baseline_changed_by_a_new_untracked_file(project):
    baseline = readonly.compute_baseline(project)
    (project / "new-untracked.txt").write_text("surprise\n")

    assert _baseline_changed(project, baseline) is True


def test_baseline_unchanged_by_a_new_ignored_file(project):
    (project / ".gitignore").write_text("*.log\n")
    commit_all(project, "add gitignore")
    baseline = readonly.compute_baseline(project)

    (project / "noisy.log").write_text("ignored\n")

    assert _baseline_changed(project, baseline) is False


def test_baseline_changed_by_further_edits_to_a_file_already_modified_at_phase_start(project):
    """Regression (IC-75, second pre-existing gap): the old
    `git status` porcelain-based hash only captured *that* a file was
    modified (` M foo`), not its content -- a file already dirty when
    the phase began stayed ` M foo` however much it was edited further
    during the phase, so those edits went undetected. Comparing tree
    content instead of status codes must catch this.
    """
    (project / "README.md").write_text("already dirty before the phase begins\n")
    baseline = readonly.compute_baseline(project)

    (project / "README.md").write_text("edited further during the read-only phase\n")

    assert _baseline_changed(project, baseline) is True


def test_compute_baseline_does_not_modify_the_real_index(project):
    (project / "staged.txt").write_text("staged content\n")
    git(project, "add", "staged.txt")
    before = git(project, "ls-files", "--stage")

    readonly.compute_baseline(project)

    after = git(project, "ls-files", "--stage")
    assert after == before
    # the staged addition itself must still be staged afterwards
    assert "staged.txt" in after


def test_content_tree_hash_writes_nothing_to_the_system_temp_directory(project, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the content tree hash must not use the system temp directory")

    for name in ("TemporaryDirectory", "NamedTemporaryFile", "mkdtemp", "mkstemp", "gettempdir"):
        monkeypatch.setattr(tempfile, name, refuse)

    readonly.compute_baseline(project)


def test_content_tree_hash_leaves_no_throwaway_index_in_the_git_dir(project):
    git_dir = project / ".git"
    before = sorted(p.name for p in git_dir.iterdir())

    readonly.compute_baseline(project)

    assert sorted(p.name for p in git_dir.iterdir()) == before


def test_content_tree_hash_removes_its_throwaway_index_when_git_fails(project, monkeypatch):
    git_dir = project / ".git"
    before = sorted(p.name for p in git_dir.iterdir())
    real_run = gitops.run

    def failing_write_tree(repo_root, args, **kwargs):
        if args[0] == "write-tree":
            raise gitops.GitError("write-tree failed")
        return real_run(repo_root, args, **kwargs)

    monkeypatch.setattr(gitops, "run", failing_write_tree)

    with pytest.raises(gitops.GitError):
        readonly.compute_baseline(project)

    assert sorted(p.name for p in git_dir.iterdir()) == before


def _object_exists(project, object_id):
    return subprocess.run(["git", "-C", str(project), "cat-file", "-e", object_id], capture_output=True).returncode == 0


def test_an_unpinned_baseline_tree_is_lost_to_a_pruning_gc(project):
    (project / "dirty.txt").write_text("uncommitted\n")
    tree = readonly.compute_content_base(project)

    git(project, "gc", "--prune=now", "-q")

    assert not _object_exists(project, tree)


def test_a_pinned_baseline_tree_survives_a_pruning_gc(project):
    (project / "dirty.txt").write_text("uncommitted\n")
    tree = readonly.compute_content_base(project)
    readonly.pin(project, "run-1", tree)

    git(project, "gc", "--prune=now", "-q")

    assert _object_exists(project, tree)
    assert readonly.changed_paths(project, tree, ["."]) == []


def test_releasing_a_run_unpins_its_trees_and_leaves_other_runs_alone(project):
    (project / "dirty.txt").write_text("uncommitted\n")
    tree = readonly.compute_content_base(project)
    (project / "other.txt").write_text("more\n")
    other_tree = readonly.compute_content_base(project)
    readonly.pin(project, "run-1", tree)
    readonly.pin(project, "run-2", other_tree)

    readonly.release(project, "run-1")
    git(project, "gc", "--prune=now", "-q")

    assert not _object_exists(project, tree)
    assert _object_exists(project, other_tree)


def test_releasing_a_run_without_pins_is_a_no_op(project):
    readonly.release(project, "run-without-pins")


def test_compute_baseline_raises_when_git_add_fails(project, monkeypatch):
    real_run = subprocess.run

    def _fake_run(args, **kwargs):
        if "add" in args:
            return subprocess.CompletedProcess(args, returncode=128, stdout=b"", stderr=b"fatal: boom")
        return real_run(args, **kwargs)

    monkeypatch.setattr(subprocess, "run", _fake_run)

    with pytest.raises(gitops.GitError):
        readonly.compute_baseline(project)


# ---------------------------------------------------------------------------
# changed_paths: the paths under a scope that differ from a base commit
# ---------------------------------------------------------------------------


@pytest.fixture
def scoped_project(project):
    (project / "docs").mkdir()
    (project / "docs" / "a.md").write_text("a\n")
    (project / "rules").mkdir()
    (project / "rules" / "one.md").write_text("one\n")
    (project / "rules" / "nested").mkdir()
    (project / "rules" / "nested" / "two.md").write_text("two\n")
    commit_all(project, "scope fixtures")
    return project


def test_changed_paths_is_empty_when_nothing_changed(scoped_project):
    base = gitops.rev_parse_head(scoped_project)

    assert readonly.changed_paths(scoped_project, base, ["docs/"]) == []


def test_changed_paths_names_a_modified_file(scoped_project):
    base = gitops.rev_parse_head(scoped_project)
    (scoped_project / "docs" / "a.md").write_text("a, edited\n")

    assert readonly.changed_paths(scoped_project, base, ["docs/"]) == ["docs/a.md"]


def test_changed_paths_names_a_deleted_file(scoped_project):
    base = gitops.rev_parse_head(scoped_project)
    (scoped_project / "docs" / "a.md").unlink()

    assert readonly.changed_paths(scoped_project, base, ["docs/"]) == ["docs/a.md"]


def test_changed_paths_names_a_new_untracked_file(scoped_project):
    base = gitops.rev_parse_head(scoped_project)
    (scoped_project / "docs" / "new.md").write_text("new\n")

    assert readonly.changed_paths(scoped_project, base, ["docs/"]) == ["docs/new.md"]


def test_changed_paths_names_a_change_committed_since_the_base(scoped_project):
    base = gitops.rev_parse_head(scoped_project)
    (scoped_project / "docs" / "a.md").write_text("a, edited\n")
    commit_all(scoped_project, "edit inside the scope")

    assert readonly.changed_paths(scoped_project, base, ["docs/"]) == ["docs/a.md"]


def test_changed_paths_names_a_same_size_edit_git_would_still_take_for_stat_clean(project):
    # The edit keeps size and mtime, and the real index is as old as the file's
    # entry, so an index file that is newer than the entry (as a fresh copy of
    # the real index would be) lets git skip re-hashing. ctime cannot be pinned,
    # so it is left out of git's stat comparison.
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

    assert readonly.changed_paths(project, base, ["."]) == ["ccpr.config.yml"]


def test_changed_paths_names_an_edit_to_a_tracked_file_that_gitignore_matches(project):
    tracked = project / "notes.txt"
    tracked.write_text("one\n")
    commit_all(project, "add notes")
    (project / ".gitignore").write_text("notes.txt\n")
    commit_all(project, "ignore notes")
    base = readonly.compute_content_base(project)

    tracked.write_text("two\n")

    assert readonly.changed_paths(project, base, ["."]) == ["notes.txt"]


def test_changed_paths_names_an_edit_to_a_force_staged_ignored_file_that_is_not_committed(project):
    (project / ".gitignore").write_text("secret.txt\n")
    commit_all(project, "ignore secret")
    staged = project / "secret.txt"
    staged.write_text("one\n")
    git(project, "add", "-f", "secret.txt")
    base = readonly.compute_content_base(project)

    staged.write_text("two\n")

    assert readonly.changed_paths(project, base, ["."]) == ["secret.txt"]


def test_changed_paths_names_an_empty_tracked_file_that_gets_content(project):
    (project / "empty.txt").write_text("")
    commit_all(project, "add empty file")
    base = readonly.compute_content_base(project)

    (project / "empty.txt").write_text("now filled\n")

    assert readonly.changed_paths(project, base, ["."]) == ["empty.txt"]


def test_content_tree_leaves_out_tracked_engine_state_and_agent_memory(project):
    (project / ".ccpr-state").mkdir()
    (project / ".ccpr-state" / "run.md").write_text("a\n")
    (project / ".claude" / "agent-memory").mkdir(parents=True)
    (project / ".claude" / "agent-memory" / "MEMORY.md").write_text("a\n")
    commit_all(project, "track state and memory")

    tree = readonly.compute_content_base(project)

    assert git(project, "ls-tree", "-r", "--name-only", tree).split() == ["README.md"]


def test_changed_paths_ignores_a_change_outside_the_scope(scoped_project):
    base = gitops.rev_parse_head(scoped_project)
    (scoped_project / "README.md").write_text("changed\n")
    (scoped_project / "elsewhere.txt").write_text("new\n")

    assert readonly.changed_paths(scoped_project, base, ["docs/"]) == []


def test_changed_paths_matches_a_glob_recursively(scoped_project):
    base = gitops.rev_parse_head(scoped_project)
    (scoped_project / "rules" / "nested" / "two.md").write_text("two, edited\n")
    (scoped_project / "docs" / "a.md").write_text("a, edited\n")

    assert readonly.changed_paths(scoped_project, base, ["rules/**"]) == ["rules/nested/two.md"]


def test_changed_paths_with_several_paths_reports_each_change_once(scoped_project):
    base = gitops.rev_parse_head(scoped_project)
    (scoped_project / "docs" / "a.md").write_text("a, edited\n")
    (scoped_project / "rules" / "one.md").write_text("one, edited\n")

    assert readonly.changed_paths(scoped_project, base, ["docs/", "rules/"]) == ["docs/a.md", "rules/one.md"]


def test_changed_paths_skips_the_engine_state_and_agent_memory_even_under_the_whole_project(scoped_project):
    base = gitops.rev_parse_head(scoped_project)
    (scoped_project / ".ccpr-state" / "runs").mkdir(parents=True)
    (scoped_project / ".ccpr-state" / "runs" / "r.md").write_text("x\n")
    (scoped_project / ".claude" / "agent-memory" / "dev").mkdir(parents=True)
    (scoped_project / ".claude" / "agent-memory" / "dev" / "MEMORY.md").write_text("x\n")

    assert readonly.changed_paths(scoped_project, base, ["."]) == []


def test_changed_paths_leaves_the_callers_index_alone(scoped_project):
    base = gitops.rev_parse_head(scoped_project)
    (scoped_project / "docs" / "new.md").write_text("new\n")

    readonly.changed_paths(scoped_project, base, ["docs/"])

    assert git(scoped_project, "diff", "--cached", "--name-only") == ""


def _added_paths(monkeypatch):
    """Record the paths every `git add` of the throwaway index is asked to add (a NUL-separated list on stdin)."""
    added = []
    real_run_nul = gitops.run_nul

    def recording_run_nul(repo_root, args, **kwargs):
        if args[0] == "add":
            added.extend(kwargs["names"])
        return real_run_nul(repo_root, args, **kwargs)

    monkeypatch.setattr(gitops, "run_nul", recording_run_nul)
    return added


def test_changed_paths_only_stages_the_paths_it_checks(scoped_project, monkeypatch):
    base = gitops.rev_parse_head(scoped_project)
    (scoped_project / "docs" / "new.md").write_text("new\n")
    (scoped_project / "elsewhere.txt").write_text("outside the checked paths\n")
    added = _added_paths(monkeypatch)

    assert readonly.changed_paths(scoped_project, base, ["docs/"]) == ["docs/new.md"]

    assert "docs/new.md" in added
    assert not [path for path in added if not path.startswith("docs/")]


def test_changed_paths_with_paths_that_match_nothing_is_empty_not_an_error(scoped_project):
    base = gitops.rev_parse_head(scoped_project)

    assert readonly.changed_paths(scoped_project, base, ["missing/", "missing.yml", "none/**"]) == []


def test_changed_paths_names_a_deleted_file_when_only_its_scope_is_staged(scoped_project):
    base = gitops.rev_parse_head(scoped_project)
    (scoped_project / "rules" / "one.md").unlink()

    assert readonly.changed_paths(scoped_project, base, ["rules/**"]) == ["rules/one.md"]


def test_changed_paths_stages_a_file_whose_name_looks_like_a_glob_literally(scoped_project):
    base = gitops.rev_parse_head(scoped_project)
    (scoped_project / "docs" / "[odd]*.md").write_text("odd\n")

    assert readonly.changed_paths(scoped_project, base, ["docs/"]) == ["docs/[odd]*.md"]


def test_a_directory_at_the_name_of_a_tracked_ignored_file_keeps_its_ignored_contents_out_of_the_baseline(project):
    (project / ".gitignore").write_text("*.log\n")
    (project / "keep.log").write_text("one\n")
    git(project, "add", "-f", ".gitignore", "keep.log")
    commit_all(project, "track an ignored file")
    (project / "keep.log").unlink()
    (project / "keep.log").mkdir()
    (project / "keep.log" / "inner.log").write_text("a\n")
    base = readonly.compute_content_base(project)

    (project / "keep.log" / "inner.log").write_text("b\n")

    assert readonly.changed_paths(project, base, ["."]) == []


def test_a_symlink_at_the_name_of_a_tracked_ignored_file_is_still_staged(project):
    (project / ".gitignore").write_text("*.log\n")
    (project / "keep.log").write_text("one\n")
    git(project, "add", "-f", ".gitignore", "keep.log")
    commit_all(project, "track an ignored file")
    (project / "keep.log").unlink()
    (project / "keep.log").symlink_to("target-one")
    base = readonly.compute_content_base(project)

    (project / "keep.log").unlink()
    (project / "keep.log").symlink_to("target-two")

    assert readonly.changed_paths(project, base, ["."]) == ["keep.log"]


def _ignore_tmp_directory(project):
    (project / ".gitignore").write_text("tmp/\n")
    commit_all(project, "ignore tmp")


def _commit_ignored_file_under_tmp(project):
    _ignore_tmp_directory(project)
    (project / "tmp").mkdir()
    (project / "tmp" / "kept.txt").write_text("one\n")
    git(project, "add", "-f", "tmp/kept.txt")
    commit_all(project, "track a file under an ignored directory")
    return project / "tmp" / "kept.txt"


def test_a_file_in_head_under_an_ignored_directory_gives_a_tree_hash(project):
    _commit_ignored_file_under_tmp(project)

    tree = readonly.compute_content_base(project)

    assert len(tree) == 40


def test_a_file_in_head_under_an_ignored_directory_is_seen_when_it_changes_and_stays_in_the_tree(project):
    tracked = _commit_ignored_file_under_tmp(project)
    base = readonly.compute_content_base(project)
    assert readonly.changed_paths(project, base, ["."]) == []

    tracked.write_text("two\n")

    assert readonly.changed_paths(project, base, ["."]) == ["tmp/kept.txt"]
    assert readonly.compute_content_base(project) != base


def test_an_untracked_file_under_an_ignored_directory_stays_out_beside_a_tracked_one(project):
    _commit_ignored_file_under_tmp(project)
    base = readonly.compute_content_base(project)

    (project / "tmp" / "scratch.txt").write_text("x\n")

    assert readonly.compute_content_base(project) == base
    assert readonly.changed_paths(project, base, ["."]) == []


def test_a_scoped_call_over_an_ignored_directory_with_a_file_in_head_works(project):
    tracked = _commit_ignored_file_under_tmp(project)
    base = readonly.compute_content_base(project)

    tracked.write_text("two\n")

    assert len(readonly._content_tree_hash(project, ("tmp",))) == 40
    assert readonly.changed_paths(project, base, ["tmp"]) == ["tmp/kept.txt"]


def test_a_force_staged_file_under_an_ignored_directory_that_is_not_committed_is_in_the_tree(project):
    # Already passed before the fix: HEAD does not hold the file, the real-index helper stages it.
    _ignore_tmp_directory(project)
    (project / "tmp").mkdir()
    staged = project / "tmp" / "staged.txt"
    staged.write_text("one\n")
    git(project, "add", "-f", "tmp/staged.txt")
    base = readonly.compute_content_base(project)

    staged.write_text("two\n")

    assert readonly.changed_paths(project, base, ["."]) == ["tmp/staged.txt"]


def test_a_force_staged_file_under_an_ignored_directory_on_an_unborn_branch_is_in_the_tree(tmp_path):
    # Already passed before the fix: no HEAD tree, only the real-index helper stages the file.
    root = init_repo(tmp_path / "fresh")
    (root / ".gitignore").write_text("tmp/\n")
    (root / "tmp").mkdir()
    staged = root / "tmp" / "staged.txt"
    staged.write_text("one\n")
    git(root, "add", "-f", "tmp/staged.txt")
    base = readonly.compute_content_base(root)

    staged.write_text("two\n")

    assert readonly.changed_paths(root, base, ["tmp"]) == ["tmp/staged.txt"]


def test_a_deleted_tracked_file_under_a_file_level_ignore_rule_is_seen(project):
    (project / ".gitignore").write_text("*.log\n")
    (project / "keep.log").write_text("one\n")
    git(project, "add", "-f", ".gitignore", "keep.log")
    commit_all(project, "track an ignored file")
    base = readonly.compute_content_base(project)

    (project / "keep.log").unlink()

    assert readonly.changed_paths(project, base, ["."]) == ["keep.log"]


def test_a_deleted_tracked_file_under_an_ignored_directory_is_seen(project):
    tracked = _commit_ignored_file_under_tmp(project)
    base = readonly.compute_content_base(project)

    tracked.unlink()

    assert readonly.changed_paths(project, base, ["."]) == ["tmp/kept.txt"]


def test_a_deleted_tracked_file_under_an_ignored_directory_is_seen_by_a_scoped_call(project):
    tracked = _commit_ignored_file_under_tmp(project)
    base = readonly.compute_content_base(project)

    tracked.unlink()

    assert readonly.changed_paths(project, base, ["tmp"]) == ["tmp/kept.txt"]


def test_a_deleted_tracked_file_leaves_a_tracked_sibling_under_the_same_ignored_directory_alone(project):
    tracked = _commit_ignored_file_under_tmp(project)
    (project / "tmp" / "other.txt").write_text("two\n")
    git(project, "add", "-f", "tmp/other.txt")
    commit_all(project, "track a second file")
    base = readonly.compute_content_base(project)

    tracked.unlink()

    assert readonly.changed_paths(project, base, ["."]) == ["tmp/kept.txt"]


def test_a_deleted_force_staged_file_that_is_not_committed_is_seen_and_raises_nothing(project):
    _ignore_tmp_directory(project)
    (project / "tmp").mkdir()
    staged = project / "tmp" / "staged.txt"
    staged.write_text("one\n")
    git(project, "add", "-f", "tmp/staged.txt")
    base = readonly.compute_content_base(project)

    staged.unlink()

    assert readonly.changed_paths(project, base, ["."]) == ["tmp/staged.txt"]


def test_a_tracked_ignored_file_replaced_by_a_directory_counts_as_deleted_and_the_directory_stays_out(project):
    (project / ".gitignore").write_text("*.log\n")
    (project / "keep.log").write_text("one\n")
    git(project, "add", "-f", ".gitignore", "keep.log")
    commit_all(project, "track an ignored file")
    base = readonly.compute_content_base(project)

    (project / "keep.log").unlink()
    (project / "keep.log").mkdir()
    (project / "keep.log" / "inner.log").write_text("a\n")

    assert readonly.changed_paths(project, base, ["."]) == ["keep.log"]


def test_changed_paths_leaves_out_a_path_whose_content_is_the_merged_from_tree_s(project):
    base = readonly.compute_content_base(project)
    (project / "merged-in.txt").write_text("from the other branch\n")
    (project / "edited.txt").write_text("edited here\n")
    other_tree = _tree_of(project, {"merged-in.txt": "from the other branch\n"})

    changed = readonly.changed_paths(project, base, ["."], merged_from=other_tree)

    assert changed == ["edited.txt"]


def test_changed_paths_counts_a_path_that_differs_from_the_merged_from_tree_too(project):
    base = readonly.compute_content_base(project)
    (project / "merged-in.txt").write_text("edited after the merge\n")
    other_tree = _tree_of(project, {"merged-in.txt": "from the other branch\n"})

    assert readonly.changed_paths(project, base, ["."], merged_from=other_tree) == ["merged-in.txt"]


def test_changed_paths_leaves_out_a_path_that_equals_the_base_even_when_it_differs_from_the_merged_from_tree(project):
    base = readonly.compute_content_base(project)
    other_tree = _tree_of(project, {"README.md": "changed on the other branch\n"})

    assert readonly.changed_paths(project, base, ["."], merged_from=other_tree) == []


def test_changed_paths_without_merged_from_counts_every_difference_from_the_base(project):
    base = readonly.compute_content_base(project)
    (project / "merged-in.txt").write_text("from the other branch\n")

    assert readonly.changed_paths(project, base, ["."]) == ["merged-in.txt"]


def _tree_of(project, files):
    """A tree holding the project's committed files plus `files`, made in a throwaway index."""
    env = {"GIT_INDEX_FILE": str(project / ".git" / "throwaway-index")}
    gitops.run(project, ["read-tree", "HEAD"], env=env)
    for name, text in files.items():
        blob = gitops.run(project, ["hash-object", "-w", "--stdin"], input=text)
        gitops.run(project, ["update-index", "--add", "--cacheinfo", f"100644,{blob},{name}"], env=env)
    return gitops.run(project, ["write-tree"], env=env)


def test_changed_path_ids_excludes_a_glob_pathspec(project):
    base = readonly.compute_baseline(project).tree
    reviews = project / "reports" / "reviews"
    reviews.mkdir(parents=True)
    (reviews / "run-1-review.md").write_text("report\n")

    changed = readonly.changed_path_ids(project, base, ["."], excluding=[":(glob)reports/reviews/*-review.md"])

    assert changed == {}


def test_changed_path_ids_still_counts_a_path_next_to_the_glob(project):
    base = readonly.compute_baseline(project).tree
    reviews = project / "reports" / "reviews"
    reviews.mkdir(parents=True)
    (reviews / "run-1-review.md").write_text("report\n")
    (reviews / "notes.md").write_text("notes\n")

    changed = readonly.changed_path_ids(project, base, ["."], excluding=[":(glob)reports/reviews/*-review.md"])

    assert list(changed) == ["reports/reviews/notes.md"]


def test_changed_path_ids_excludes_a_plain_path(project):
    base = readonly.compute_baseline(project).tree
    (project / "scratch.txt").write_text("x\n")
    (project / "kept.txt").write_text("y\n")

    changed = readonly.changed_path_ids(project, base, ["."], excluding=["scratch.txt"])

    assert list(changed) == ["kept.txt"]
