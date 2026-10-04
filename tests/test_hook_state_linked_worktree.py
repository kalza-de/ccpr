"""The state guard applies its zone rules to a path inside a linked git worktree of
the project even when that worktree lies outside the project tree (the item
worktrees of the sprint build do): otherwise a subagent could write protected
files there and a normal `git merge` would land them on the main branch.
"""

import subprocess
from pathlib import Path

import pytest

from ccpr.hooks.state import decide

REPO_ROOT = Path(__file__).resolve().parent.parent
PROTECTED = [
    ".ccpr-state/runs/r-1.md",
    ".ccpr-state/workitems/wi-1.md",
    "ccpr.config.yml",
    ".claude/settings.json",
    ".claude/rules/constitution.md",
    ".ccpr-local/note.md",
]


def _git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


@pytest.fixture
def layout(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _git(project, "init", "-q")
    _git(project, "config", "user.email", "t@example.com")
    _git(project, "config", "user.name", "T")
    (project / "README.md").write_text("x", encoding="utf-8")
    _git(project, "add", "README.md")
    _git(project, "commit", "-q", "-m", "init")
    worktree = tmp_path / "project.worktrees" / "wi-1"
    _git(project, "worktree", "add", "-q", "-b", "item/wi-1", str(worktree), "HEAD")
    return project, worktree


def _write(project, path, tool="Write", agent_type=None):
    field = {"Write": "file_path", "Edit": "file_path", "MultiEdit": "file_path"}[tool]
    payload = {
        "session_id": "s", "hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {field: str(path)},
    }
    if agent_type is not None:
        payload.update(agent_id="a-1", agent_type=agent_type)
    return decide(payload, ccpr_root=REPO_ROOT, env={"CLAUDE_PROJECT_DIR": str(project)})


@pytest.mark.parametrize("tool", ["Write", "Edit", "MultiEdit"])
@pytest.mark.parametrize("relative", PROTECTED)
def test_a_subagent_may_not_write_a_protected_path_in_a_linked_worktree_outside_the_project(layout, tool, relative):
    project, worktree = layout

    result = _write(project, worktree / relative, tool, agent_type="senior-developer")

    assert not result.allowed, relative


@pytest.mark.parametrize("relative", [".ccpr-state/runs/r-1.md", ".ccpr-state/workitems/wi-1.md", ".git"])
def test_not_even_the_main_session_may_write_engine_state_in_a_linked_worktree(layout, relative):
    project, worktree = layout

    assert not _write(project, worktree / relative).allowed


def test_the_main_session_keeps_its_rights_to_the_files_it_may_write(layout):
    project, worktree = layout

    assert _write(project, worktree / "ccpr.config.yml").allowed
    assert _write(project, worktree / ".claude" / "settings.json").allowed


def test_ordinary_files_of_the_worktree_stay_writable_for_a_subagent(layout):
    project, worktree = layout

    assert _write(project, worktree / "src" / "feature.py", agent_type="senior-developer").allowed
    assert _write(project, worktree / "docs" / "note.md", "Edit", agent_type="senior-developer").allowed


def test_the_same_names_in_an_unrelated_repository_are_not_this_projects_state(layout, tmp_path):
    project, _worktree = layout
    other = tmp_path / "other"
    other.mkdir()
    _git(other, "init", "-q")

    assert _write(project, other / ".ccpr-state" / "x.md", agent_type="senior-developer").allowed


# -- findings are filed in the main checkout, never in an item worktree (IC-138) --


@pytest.mark.parametrize("agent_type", [None, "senior-developer", "qa-tester"])
def test_a_finding_may_not_be_filed_in_a_linked_worktree_and_the_message_names_the_main_checkout(layout, agent_type):
    project, worktree = layout

    result = _write(project, worktree / ".ccpr-state" / "inbox" / "incoming" / "f.md", agent_type=agent_type)

    assert not result.allowed
    assert str(project / ".ccpr-state" / "inbox" / "incoming") in result.reason
    assert "main checkout" in result.reason


def test_a_finding_may_still_be_filed_in_the_main_checkout(layout):
    project, _worktree = layout
    (project / ".ccpr-state" / "inbox" / "incoming").mkdir(parents=True)

    assert _write(project, project / ".ccpr-state" / "inbox" / "incoming" / "f.md", agent_type="qa-tester").allowed
