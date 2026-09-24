"""Tests for `ccpr.install.agents` -- agent copy sync + managed .gitignore block."""

import os
import shutil
from pathlib import Path

import pytest

from ccpr.install.agents import GITIGNORE_MANAGED_END, GITIGNORE_MANAGED_START, sync_agents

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
