"""Tests for `ccpr.install.agents` -- agent copy sync + managed .gitignore block."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from ccpr.install.agents import GITIGNORE_MANAGED_END, GITIGNORE_MANAGED_START, read_managed_block, sync_agents
from ccpr.paths import UnsafeStatePathError

FIXTURE_CCPR_ROOT = Path(__file__).resolve().parent / "fixtures" / "ccpr_root"


@pytest.fixture
def ccpr_root(tmp_path):
    """A mutable copy of the fixture ccpr root (2 agents)."""
    dest = tmp_path / "ccpr_root"
    shutil.copytree(FIXTURE_CCPR_ROOT, dest)
    return dest


@pytest.fixture
def project_root(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    return root


def _dest_agents_dir(project_root):
    return project_root / ".claude" / "agents"


def test_fresh_project_gets_byte_identical_copies_of_every_agent(ccpr_root, project_root):
    result = sync_agents(ccpr_root, project_root)

    assert result.ok
    assert sorted(result.created) == [".claude/agents/agent-one.md", ".claude/agents/agent-two.md"]
    assert result.updated == []
    assert result.unchanged == []
    assert result.removed == []
    assert result.conflicts == []

    for name in ("agent-one.md", "agent-two.md"):
        src = (ccpr_root / "agents" / name).read_bytes()
        dst = (_dest_agents_dir(project_root) / name).read_bytes()
        assert src == dst


def test_fresh_project_lists_each_agent_individually_in_gitignore(ccpr_root, project_root):
    sync_agents(ccpr_root, project_root)

    gitignore = (project_root / ".gitignore").read_text()
    assert GITIGNORE_MANAGED_START in gitignore
    assert GITIGNORE_MANAGED_END in gitignore
    assert ".claude/agents/agent-one.md" in gitignore
    assert ".claude/agents/agent-two.md" in gitignore
    # The whole agents dir must NOT be ignored -- a project's own agents
    # in the same directory must stay versioned.
    assert ".claude/agents/\n" not in gitignore
    assert ".claude/agents\n" not in gitignore


def _managed_block_lines(project_root):
    lines = (project_root / ".gitignore").read_text().splitlines()
    return lines[lines.index(GITIGNORE_MANAGED_START) + 1 : lines.index(GITIGNORE_MANAGED_END)]


def test_the_worktrees_directory_is_listed_in_the_managed_block_next_to_the_agent_copies(ccpr_root, project_root):
    sync_agents(ccpr_root, project_root)

    assert _managed_block_lines(project_root) == [
        ".ccpr-worktrees/",
        ".claude/agents/agent-one.md",
        ".claude/agents/agent-two.md",
    ]


def test_the_worktrees_directory_is_listed_when_the_project_has_no_agent_copies(ccpr_root, project_root):
    shutil.rmtree(ccpr_root / "agents")

    result = sync_agents(ccpr_root, project_root)

    assert result.created == []
    assert _managed_block_lines(project_root) == [".ccpr-worktrees/"]


def test_a_worktrees_line_in_the_block_is_never_treated_as_an_agent_copy(ccpr_root, project_root):
    stale = _dest_agents_dir(project_root) / "gone.md"
    stale.parent.mkdir(parents=True)
    stale.write_text("an agent ccpr no longer ships\n")
    gitignore = project_root / ".gitignore"
    gitignore.write_text(
        f"{GITIGNORE_MANAGED_START}\n.ccpr-worktrees/\n.claude/agents/gone.md\n{GITIGNORE_MANAGED_END}\n"
    )

    assert read_managed_block(gitignore) == {".claude/agents/gone.md"}
    result = sync_agents(ccpr_root, project_root)

    assert result.removed == [".claude/agents/gone.md"]
    assert not stale.exists()
    assert ".ccpr-worktrees/" in _managed_block_lines(project_root)


def test_second_run_is_byte_identical_and_reports_unchanged(ccpr_root, project_root):
    sync_agents(ccpr_root, project_root)
    before = {
        p: (project_root / p).read_bytes()
        for p in (".claude/agents/agent-one.md", ".claude/agents/agent-two.md", ".gitignore")
    }

    result = sync_agents(ccpr_root, project_root)

    assert result.ok
    assert result.created == []
    assert result.updated == []
    assert sorted(result.unchanged) == [".claude/agents/agent-one.md", ".claude/agents/agent-two.md"]
    assert result.removed == []
    for rel, content in before.items():
        assert (project_root / rel).read_bytes() == content


def test_updated_source_agent_is_copied_over_a_previous_ccpr_copy(ccpr_root, project_root):
    sync_agents(ccpr_root, project_root)

    (ccpr_root / "agents" / "agent-one.md").write_text("--- \nname: agent-one\ndescription: v2\n---\n\nv2 body.\n")

    result = sync_agents(ccpr_root, project_root)

    assert result.ok
    assert result.updated == [".claude/agents/agent-one.md"]
    assert (_dest_agents_dir(project_root) / "agent-one.md").read_text() == (
        ccpr_root / "agents" / "agent-one.md"
    ).read_text()


def test_foreign_file_with_different_content_is_a_conflict_and_is_not_overwritten(ccpr_root, project_root):
    dest_dir = _dest_agents_dir(project_root)
    dest_dir.mkdir(parents=True)
    (dest_dir / "agent-one.md").write_text("this is a project-authored file, not a ccpr copy\n")

    result = sync_agents(ccpr_root, project_root)

    assert not result.ok
    assert ".claude/agents/agent-one.md" in result.conflicts
    assert (dest_dir / "agent-one.md").read_text() == "this is a project-authored file, not a ccpr copy\n"
    # The conflicting file must not be silently adopted into the
    # managed block either -- it's not ours to ignore.
    gitignore = (project_root / ".gitignore").read_text() if (project_root / ".gitignore").is_file() else ""
    assert ".claude/agents/agent-one.md" not in gitignore


def test_projects_own_extra_agent_is_untouched_and_never_gitignored(ccpr_root, project_root):
    dest_dir = _dest_agents_dir(project_root)
    dest_dir.mkdir(parents=True)
    (dest_dir / "project-custom-agent.md").write_text("a project's own agent, unrelated to ccpr\n")

    sync_agents(ccpr_root, project_root)

    assert (dest_dir / "project-custom-agent.md").read_text() == "a project's own agent, unrelated to ccpr\n"
    gitignore = (project_root / ".gitignore").read_text()
    assert "project-custom-agent.md" not in gitignore


def test_stale_copy_is_removed_when_source_agent_no_longer_exists(ccpr_root, project_root):
    sync_agents(ccpr_root, project_root)

    (ccpr_root / "agents" / "agent-two.md").unlink()

    result = sync_agents(ccpr_root, project_root)

    assert result.removed == [".claude/agents/agent-two.md"]
    assert not (_dest_agents_dir(project_root) / "agent-two.md").exists()
    gitignore = (project_root / ".gitignore").read_text()
    assert ".claude/agents/agent-two.md" not in gitignore
    assert ".claude/agents/agent-one.md" in gitignore


def test_no_symlinks_are_ever_created(ccpr_root, project_root):
    sync_agents(ccpr_root, project_root)

    for dirpath, _dirnames, filenames in os.walk(_dest_agents_dir(project_root)):
        for name in filenames:
            assert not Path(dirpath, name).is_symlink()


def test_pre_existing_symlink_at_destination_is_a_conflict_not_followed(ccpr_root, project_root):
    dest_dir = _dest_agents_dir(project_root)
    dest_dir.mkdir(parents=True)
    attack_target = project_root.parent / "attack-target.txt"
    attack_target.write_text("do not overwrite me\n")
    (dest_dir / "agent-one.md").symlink_to(attack_target)

    result = sync_agents(ccpr_root, project_root)

    assert not result.ok
    assert ".claude/agents/agent-one.md" in result.conflicts
    assert attack_target.read_text() == "do not overwrite me\n"
    assert (dest_dir / "agent-one.md").is_symlink()


def test_poisoned_managed_block_entry_outside_agents_dir_is_never_deleted(ccpr_root, project_root):
    # An attacker (or an accidental hand-edit inside the "managed"
    # markers, which nothing enforces users to stay out of) plants a
    # traversal entry in a project's own .gitignore. sync_agents()
    # must never trust *any* line inside the managed block as a
    # deletion target unless it actually matches
    # ".claude/agents/<name>.md" -- see the stale-removal step.
    canary = project_root.parent / "canary.txt"
    canary.write_text("do not delete me\n")
    project_root.mkdir(exist_ok=True)
    (project_root / ".gitignore").write_text(f"{GITIGNORE_MANAGED_START}\n../canary.txt\n{GITIGNORE_MANAGED_END}\n")

    result = sync_agents(ccpr_root, project_root)

    assert canary.is_file()
    assert canary.read_text() == "do not delete me\n"
    assert "../canary.txt" not in result.removed


def test_poisoned_managed_block_entry_with_absolute_path_is_never_deleted(ccpr_root, project_root, tmp_path):
    victim = tmp_path / "victim.txt"
    victim.write_text("do not delete me either\n")
    project_root.mkdir(exist_ok=True)
    (project_root / ".gitignore").write_text(f"{GITIGNORE_MANAGED_START}\n{victim}\n{GITIGNORE_MANAGED_END}\n")

    sync_agents(ccpr_root, project_root)

    assert victim.is_file()
    assert victim.read_text() == "do not delete me either\n"


def test_poisoned_managed_block_entry_is_not_silently_adopted_either(ccpr_root, project_root):
    # Beyond "not deleted": a bogus entry must not leak back into the
    # rewritten gitignore block as if it were a legitimate ccpr copy.
    project_root.mkdir(exist_ok=True)
    (project_root / ".gitignore").write_text(f"{GITIGNORE_MANAGED_START}\n../../etc/passwd\n{GITIGNORE_MANAGED_END}\n")

    sync_agents(ccpr_root, project_root)

    gitignore = (project_root / ".gitignore").read_text()
    assert "../../etc/passwd" not in gitignore


def test_directory_sitting_at_an_agent_destination_is_a_conflict_not_a_crash(ccpr_root, project_root):
    dest_dir = _dest_agents_dir(project_root)
    dest_dir.mkdir(parents=True)
    (dest_dir / "agent-one.md").mkdir()  # a directory, not a file or symlink

    result = sync_agents(ccpr_root, project_root)

    assert not result.ok
    assert ".claude/agents/agent-one.md" in result.conflicts
    assert (dest_dir / "agent-one.md").is_dir()


def test_duplicate_start_marker_is_not_trusted_and_original_lines_survive(ccpr_root, project_root):
    project_root.mkdir(exist_ok=True)
    gitignore_path = project_root / ".gitignore"
    malformed = (
        "custom-rule/\n"
        f"{GITIGNORE_MANAGED_START}\n"
        "old1\n"
        f"{GITIGNORE_MANAGED_START}\n"
        "old2\n"
        f"{GITIGNORE_MANAGED_END}\n"
        "after-block-rule\n"
    )
    gitignore_path.write_text(malformed)

    sync_agents(ccpr_root, project_root)

    content = gitignore_path.read_text()
    # Nothing from the malformed original is silently dropped --
    # ccpr appends a fresh, unambiguous block instead of guessing
    # which of the two START markers it should pair with the END.
    assert "custom-rule/" in content
    assert "old1" in content
    assert "old2" in content
    assert "after-block-rule" in content
    assert content.count(GITIGNORE_MANAGED_END) >= 1


def test_no_temp_files_left_behind_after_gitignore_write(ccpr_root, project_root):
    sync_agents(ccpr_root, project_root)

    names = [p.name for p in project_root.iterdir()]
    assert not any(n.endswith(".tmp") for n in names)


def test_existing_managed_gitignore_block_is_replaced_in_place(ccpr_root, project_root):
    project_root.mkdir(exist_ok=True)
    gitignore_path = project_root / ".gitignore"
    gitignore_path.write_text(
        "node_modules/\n"
        f"{GITIGNORE_MANAGED_START}\n"
        "stale-entry-from-a-previous-run.md\n"
        f"{GITIGNORE_MANAGED_END}\n"
        "*.log\n"
    )

    sync_agents(ccpr_root, project_root)

    content = gitignore_path.read_text()
    assert content.startswith("node_modules/\n")
    assert content.rstrip("\n").endswith("*.log")
    assert "stale-entry-from-a-previous-run.md" not in content
    assert content.count(GITIGNORE_MANAGED_START) == 1


def test_agent_memory_is_tracked_project_content_and_never_gitignored(ccpr_root, project_root):
    subprocess.run(["git", "init", "-q", str(project_root)], check=True)
    sync_agents(ccpr_root, project_root)
    memory = project_root / ".claude" / "agent-memory" / "agent-one" / "MEMORY.md"
    memory.parent.mkdir(parents=True)
    memory.write_text("- a rule\n", encoding="utf-8")

    ignored = subprocess.run(["git", "-C", str(project_root), "check-ignore", "-q", str(memory)])

    assert ignored.returncode == 1  # 1 = not ignored


def test_a_sync_killed_while_copying_an_agent_leaves_no_partial_file_and_a_rerun_converges(
    ccpr_root, project_root, monkeypatch
):
    with monkeypatch.context() as patched:
        patched.setattr(os, "replace", lambda *args, **kwargs: (_ for _ in ()).throw(KeyboardInterrupt()))
        with pytest.raises(KeyboardInterrupt):
            sync_agents(ccpr_root, project_root)
    assert list(_dest_agents_dir(project_root).iterdir()) == []

    result = sync_agents(ccpr_root, project_root)

    assert result.ok
    assert sorted(result.created) == [".claude/agents/agent-one.md", ".claude/agents/agent-two.md"]
    for src in (ccpr_root / "agents").glob("*.md"):
        assert (_dest_agents_dir(project_root) / src.name).read_bytes() == src.read_bytes()


def _write_project_agent(project_root, name, text=None):
    path = project_root / ".ccpr-custom" / "agents" / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text or f"---\nname: {name}\ndescription: Own agent.\n---\nOwn prompt.\n", encoding="utf-8")
    return path


def test_project_agent_is_copied_as_a_plain_file_and_listed_in_the_managed_block(ccpr_root, project_root):
    source = _write_project_agent(project_root, "mobile-dev")

    result = sync_agents(ccpr_root, project_root)

    dest = _dest_agents_dir(project_root) / "mobile-dev.md"
    assert result.ok
    assert ".claude/agents/mobile-dev.md" in result.created
    assert dest.read_bytes() == source.read_bytes()
    assert not dest.is_symlink()
    assert ".claude/agents/mobile-dev.md" in (project_root / ".gitignore").read_text()


def test_project_agent_copy_is_removed_when_its_source_is_gone(ccpr_root, project_root):
    source = _write_project_agent(project_root, "mobile-dev")
    sync_agents(ccpr_root, project_root)

    source.unlink()
    result = sync_agents(ccpr_root, project_root)

    assert result.removed == [".claude/agents/mobile-dev.md"]
    assert not (_dest_agents_dir(project_root) / "mobile-dev.md").exists()
    assert ".claude/agents/mobile-dev.md" not in (project_root / ".gitignore").read_text()


def test_a_changed_project_agent_source_updates_its_copy(ccpr_root, project_root):
    source = _write_project_agent(project_root, "mobile-dev")
    sync_agents(ccpr_root, project_root)
    source.write_text("---\nname: mobile-dev\ndescription: Changed.\n---\nNew prompt.\n", encoding="utf-8")

    result = sync_agents(ccpr_root, project_root)

    assert result.updated == [".claude/agents/mobile-dev.md"]
    assert (_dest_agents_dir(project_root) / "mobile-dev.md").read_bytes() == source.read_bytes()


def test_foreign_file_with_a_project_agents_name_is_a_conflict_and_is_not_overwritten(ccpr_root, project_root):
    _write_project_agent(project_root, "mobile-dev")
    dest_dir = _dest_agents_dir(project_root)
    dest_dir.mkdir(parents=True)
    (dest_dir / "mobile-dev.md").write_text("project-authored, not a ccpr copy\n")

    result = sync_agents(ccpr_root, project_root)

    assert result.conflicts == [".claude/agents/mobile-dev.md"]
    assert (dest_dir / "mobile-dev.md").read_text() == "project-authored, not a ccpr copy\n"


def test_project_agent_source_symlink_is_never_copied(ccpr_root, project_root, tmp_path):
    real = tmp_path / "elsewhere.md"
    real.write_text("---\nname: mobile-dev\ndescription: Own agent.\n---\nPrompt.\n", encoding="utf-8")
    link = project_root / ".ccpr-custom" / "agents" / "mobile-dev.md"
    link.parent.mkdir(parents=True)
    link.symlink_to(real)

    result = sync_agents(ccpr_root, project_root)

    assert ".claude/agents/mobile-dev.md" not in result.created
    assert not (_dest_agents_dir(project_root) / "mobile-dev.md").exists()


def test_invalid_project_agent_source_is_never_copied(ccpr_root, project_root):
    _write_project_agent(project_root, "mobile-dev", "---\nname: mobile-dev\n---\nNo description.\n")
    _write_project_agent(project_root, "agent-one")

    result = sync_agents(ccpr_root, project_root)

    assert not (_dest_agents_dir(project_root) / "mobile-dev.md").exists()
    assert (_dest_agents_dir(project_root) / "agent-one.md").read_bytes() == (
        ccpr_root / "agents" / "agent-one.md"
    ).read_bytes()
    assert ".claude/agents/mobile-dev.md" not in result.created


def test_a_second_run_leaves_project_agent_copies_unchanged(ccpr_root, project_root):
    _write_project_agent(project_root, "mobile-dev")
    sync_agents(ccpr_root, project_root)
    gitignore_before = (project_root / ".gitignore").read_bytes()

    result = sync_agents(ccpr_root, project_root)

    assert ".claude/agents/mobile-dev.md" in result.unchanged
    assert result.created == [] and result.updated == [] and result.removed == []
    assert (project_root / ".gitignore").read_bytes() == gitignore_before


def _stale_copy_behind_a_link(project_root, tmp_path, linked):
    outside = tmp_path / "outside"
    (outside / "agents").mkdir(parents=True)
    stale = outside / "agents" / "old-agent.md"
    stale.write_text("stale copy\n", encoding="utf-8")
    if linked == ".claude":
        (project_root / ".claude").symlink_to(outside)
    else:
        (project_root / ".claude").mkdir()
        (project_root / ".claude" / "agents").symlink_to(outside / "agents")
    (project_root / ".gitignore").write_text(
        f"{GITIGNORE_MANAGED_START}\n.claude/agents/old-agent.md\n{GITIGNORE_MANAGED_END}\n", encoding="utf-8"
    )
    return outside, stale


@pytest.mark.parametrize("linked", [".claude", ".claude/agents"])
def test_sync_agents_refuses_a_linked_claude_dir_and_writes_and_removes_nothing_behind_it(
    ccpr_root, project_root, tmp_path, linked
):
    outside, stale = _stale_copy_behind_a_link(project_root, tmp_path, linked)
    gitignore_before = (project_root / ".gitignore").read_bytes()

    with pytest.raises(UnsafeStatePathError, match="refusing a symlinked path"):
        sync_agents(ccpr_root, project_root)

    assert stale.read_text(encoding="utf-8") == "stale copy\n"
    assert sorted(p.name for p in (outside / "agents").iterdir()) == ["old-agent.md"]
    assert (project_root / ".gitignore").read_bytes() == gitignore_before


def test_sync_agents_refuses_a_claude_dir_that_is_a_plain_file(ccpr_root, project_root):
    (project_root / ".claude").write_text("not a directory\n", encoding="utf-8")

    with pytest.raises(UnsafeStatePathError, match="expected a directory"):
        sync_agents(ccpr_root, project_root)
