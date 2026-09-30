"""What a step file tells the orchestrator to commit must get past the state guard.

The guard denies every Bash command naming `.ccpr-state`, so a step that
sends the orchestrator to commit a path there can never be followed; the
engine commits its own state at its boundaries instead. This feeds the git
commands of the orchestrator's step files through the real guard, as the
main session would run them.
"""

import re
from pathlib import Path

import pytest

from ccpr.hooks.state import decide
from ccpr.schema.frontmatter import extract_frontmatter
from ccpr._vendor import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent

_CODE_SPAN = re.compile(r"`([^`\n]+)`")
_ITEM_START = re.compile(r"^\s*(?:\d+\.|-)\s+")
_COMMIT_ITEM = re.compile(r"^\s*(?:\d+\.|-)\s+Commit\b")
_PLACEHOLDER = re.compile(r"<[^>\n]+>")
_NEVER_INCLUDE = re.compile(r"never include `\.ccpr-state/?`")  # the prohibition itself is fine


def _orchestrator_step_files():
    files = []
    for path in sorted((REPO_ROOT / "phases").glob("*/*.md")):
        text = path.read_text(encoding="utf-8")
        if not text.startswith("---\n"):
            continue
        if yaml.safe_load(extract_frontmatter(text).text).get("agent") == "orchestrator":
            files.append(path)
    return files


def _items(text):
    items, current = [], []
    for line in text.splitlines():
        if _ITEM_START.match(line) and current:
            items.append("\n".join(current))
            current = []
        current.append(line)
    items.append("\n".join(current))
    return items


def _commit_commands(path):
    """The commands the file gives the orchestrator: every `git ...` code span,
    plus, for a list item that starts with "Commit", a commit of every code
    span in it that names a file (the step's prose is the command there).
    """
    body = path.read_text(encoding="utf-8")
    commands = [span for span in _CODE_SPAN.findall(body) if span.startswith("git ")]
    for item in _items(body):
        if _COMMIT_ITEM.match(item):
            for span in _CODE_SPAN.findall(item):
                if "/" in span or "." in span:
                    commands.append(f"git add -- {span}")
                    commands.append(f'git commit -m "chore: x" -- {span}')
    return [_PLACEHOLDER.sub("docs/file.md", command) for command in commands]


def _main_session_decision(command, project_root):
    payload = {
        "session_id": "sess-1",
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": command},
    }
    return decide(payload, ccpr_root=REPO_ROOT, env={"CLAUDE_PROJECT_DIR": str(project_root)})


def test_the_guard_still_denies_a_commit_naming_the_state_dir(tmp_path):
    result = _main_session_decision("git add -- .ccpr-state/sprints.yml", tmp_path)

    assert not result.allowed


@pytest.mark.parametrize(
    "step_file",
    _orchestrator_step_files(),
    ids=lambda path: f"{path.parent.name}/{path.name}",
)
def test_every_git_command_of_an_orchestrator_step_is_allowed_by_the_guard(step_file, tmp_path):
    denied = [
        (command, result.reason)
        for command in _commit_commands(step_file)
        if not (result := _main_session_decision(command, tmp_path)).allowed
    ]

    assert denied == []


@pytest.mark.parametrize("step_file", ["p5-sprint/close-stories.md", "setup/commit.md", "specialize/apply.md", "postmortem/reflect.md"])
def test_the_steps_that_commit_give_the_guard_something_to_check(step_file):
    commands = _commit_commands(REPO_ROOT / "phases" / step_file)

    assert any(command.startswith("git commit") for command in commands)


def test_the_postmortem_step_commits_a_rules_file_and_a_memory_file_each_on_its_own():
    commands = _commit_commands(REPO_ROOT / "phases" / "postmortem" / "reflect.md")

    commits = [command for command in commands if command.startswith("git commit")]
    assert any(".claude/rules/" in command for command in commits)
    assert any(".claude/agent-memory/" in command and "MEMORY.md" in command for command in commits)
    assert all("Instinct:" in command for command in commits if "docs/postmortems" not in command)


def test_no_step_recipe_or_orchestrator_file_tells_anyone_to_git_add_or_commit_the_state_dir():
    offenders = [
        f"{path.relative_to(REPO_ROOT)}:{number}"
        for folder in ("phases", "recipes", "orchestrator")
        for path in sorted((REPO_ROOT / folder).rglob("*.md"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if re.search(r"git (add|commit)", line) and ".ccpr-state" in _NEVER_INCLUDE.sub("", line)
    ]

    assert offenders == []
