"""Every engine write of a non-run `.ccpr-state` file commits exactly its own
files at once (IC-122): afterwards `git status` shows nothing under
`.ccpr-state/` (bar the work-item lock sentinel), the new commits carry only the
expected paths, and a user's `git commit -am` finds no engine state to take.
"""

import json
import subprocess
import sys

import pytest
from _cli_engine_test_helpers import copy_src_root, git, make_project, run_ccpr

_ENTRY = """\
---
timestamp: "2026-01-01T00:00:00+00:00"
source:
  agent: dev
kind: bug
severity: low
location: some/file.py:10
summary: a small finding outside the assignment
---
Details go here.
"""


def _ok(project_root, *args):
    result = run_ccpr(project_root, *args)
    assert result.returncode == 0, (args, result.stderr)
    return result


def _dirty_state(project_root):
    lines = git(project_root, "status", "--porcelain", "--untracked-files=all", "--", ".ccpr-state").splitlines()
    return [line for line in lines if not line.endswith("workitems.lock")]


def _commits_since(project_root, before):
    """`[(subject, [paths])]` of the commits made after `before`, oldest first."""
    shas = git(project_root, "rev-list", "--reverse", f"{before}..HEAD").split()
    return [
        (
            git(project_root, "log", "-1", "--format=%s", sha).strip(),
            sorted(git(project_root, "show", "--name-only", "--format=", sha).split()),
        )
        for sha in shas
    ]


def _add_item(project_root, item_type="task"):
    added = _ok(project_root, "item", "add", "--title", "t", "--type", item_type, "--priority", "medium", "--json")
    return json.loads(added.stdout)["fields"]["id"]


def _incoming(project_root, name="finding.md", content=_ENTRY):
    path = project_root / ".ccpr-state" / "inbox" / "incoming" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_item_add_commits_the_new_item_file(tmp_path):
    project_root = make_project(tmp_path)
    before = git(project_root, "rev-parse", "HEAD").strip()

    item = _add_item(project_root)

    assert _commits_since(project_root, before) == [
        (f"chore(ccpr): item {item} add", [f".ccpr-state/workitems/{item}.md"])
    ]
    assert _dirty_state(project_root) == []


def test_item_set_commits_the_changed_item_file(tmp_path):
    project_root = make_project(tmp_path)
    item = _add_item(project_root)
    before = git(project_root, "rev-parse", "HEAD").strip()

    _ok(project_root, "item", "set", item, "--state", "done")

    assert _commits_since(project_root, before) == [
        (f"chore(ccpr): item {item} set", [f".ccpr-state/workitems/{item}.md"])
    ]
    assert _dirty_state(project_root) == []


def test_item_set_without_a_change_makes_no_commit_and_no_error(tmp_path):
    project_root = make_project(tmp_path)
    item = _add_item(project_root)
    before = git(project_root, "rev-parse", "HEAD").strip()

    _ok(project_root, "item", "set", item, "--state", "open")

    assert _commits_since(project_root, before) == []


def test_milestone_add_commits_milestones_yml(tmp_path):
    project_root = make_project(tmp_path)
    before = git(project_root, "rev-parse", "HEAD").strip()

    _ok(project_root, "milestone", "add", "m1", "--target", "2030-01-01")

    assert _commits_since(project_root, before) == [("chore(ccpr): milestone m1 add", [".ccpr-state/milestones.yml"])]
    assert _dirty_state(project_root) == []


def test_milestone_release_commits_milestones_yml(tmp_path):
    project_root = make_project(tmp_path)
    _ok(project_root, "milestone", "add", "m1")
    before = git(project_root, "rev-parse", "HEAD").strip()

    _ok(project_root, "milestone", "release", "m1")

    assert _commits_since(project_root, before) == [
        ("chore(ccpr): milestone m1 release", [".ccpr-state/milestones.yml"])
    ]
    assert _dirty_state(project_root) == []


def test_sprint_start_commits_the_sprint_list_and_then_the_run_file(tmp_path):
    project_root = make_project(tmp_path)
    run_id = json.loads(_ok(project_root, "runs", "start", "sprint-loop", "--json").stdout)["run"]
    before = git(project_root, "rev-parse", "HEAD").strip()

    _ok(project_root, "sprint", "start")

    assert _commits_since(project_root, before) == [
        ("chore(ccpr): sprint project Sprint 1 create", [".ccpr-state/sprints.yml"]),
        (f"chore(ccpr): {run_id} sprint", [f".ccpr-state/runs/{run_id}.md"]),
    ]
    assert _dirty_state(project_root) == []


def test_inbox_ingest_commits_all_new_and_rejected_files_in_one_commit(tmp_path):
    project_root = make_project(tmp_path)
    _incoming(project_root, "finding.md")
    _incoming(project_root, "bad.md", content="---\nkind: bug\n---\nbad\n")
    before = git(project_root, "rev-parse", "HEAD").strip()

    result = run_ccpr(project_root, "inbox", "ingest")

    assert result.returncode == 1  # a rejected file makes ingest fail loudly, the files are committed all the same
    [(subject, paths)] = _commits_since(project_root, before)
    assert subject.startswith("chore(ccpr): inbox ingest")
    assert len(paths) == 3
    assert sum(p.startswith(".ccpr-state/inbox/entries/") for p in paths) == 1
    assert ".ccpr-state/inbox/rejected/bad.md" in paths and ".ccpr-state/inbox/rejected/bad.md.reason" in paths
    assert _dirty_state(project_root) == []


def test_inbox_ingest_of_nothing_makes_no_commit(tmp_path):
    project_root = make_project(tmp_path)
    before = git(project_root, "rev-parse", "HEAD").strip()

    _ok(project_root, "inbox", "ingest")

    assert _commits_since(project_root, before) == []


def test_inbox_resolve_commits_the_changed_entry(tmp_path):
    project_root = make_project(tmp_path)
    _incoming(project_root)
    _ok(project_root, "inbox", "ingest")
    [entry] = (project_root / ".ccpr-state" / "inbox" / "entries").glob("*.md")
    before = git(project_root, "rev-parse", "HEAD").strip()

    _ok(project_root, "inbox", "resolve", entry.stem, "--reject", "not a real problem")

    assert _commits_since(project_root, before) == [
        (f"chore(ccpr): inbox {entry.stem} rejected", [f".ccpr-state/inbox/entries/{entry.name}"])
    ]
    assert _dirty_state(project_root) == []


def test_decide_pass_with_conditions_commits_the_run_file(tmp_path):
    project_root = make_project(tmp_path)
    _ok(project_root, "runs", "start", "bugfix")
    _ok(project_root, "step", "done", "investigate")
    _ok(project_root, "outcome", "bug")
    for _ in range(3):
        run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=fail:not ready")
    [decision] = json.loads(_ok(project_root, "status", "--json").stdout)["decisions_open"]

    added = _ok(
        project_root, "item", "add", "--title", "follow-up work", "--type", "task", "--priority", "medium", "--json"
    )
    item_id = json.loads(added.stdout)["fields"]["id"]

    _ok(project_root, "decide", decision, "pass-with-conditions", "--item", item_id)

    assert _dirty_state(project_root) == []
    assert (
        git(project_root, "status", "--porcelain", "--untracked-files=all", "--", ".ccpr-state").count("workitems/")
        == 0
    )


def test_a_user_commit_of_all_tracked_changes_after_engine_commands_finds_no_engine_state(tmp_path):
    project_root = make_project(tmp_path)
    item = _add_item(project_root)
    _ok(project_root, "item", "set", item, "--state", "done")
    _ok(project_root, "milestone", "add", "m1", "--target", "2030-01-01")
    _incoming(project_root)
    _ok(project_root, "inbox", "ingest")
    (project_root / "ccpr.config.yml").write_text((project_root / "ccpr.config.yml").read_text() + "# touched\n")

    git(project_root, "commit", "-q", "-am", "user work")

    assert git(project_root, "show", "--name-only", "--format=", "HEAD").split() == ["ccpr.config.yml"]
    assert _dirty_state(project_root) == []


KILLED_AFTER_THE_WRITE = """
import os, sys
sys.path.insert(0, {scripts!r})
from ccpr.engine import gitops
def _die(*args, **kwargs):
    os._exit(137)  # the state file is written, its commit never happens
gitops.commit_paths = _die
gitops.commit_changes = _die
from ccpr.cli import main
sys.exit(main({argv!r}))
"""


@pytest.mark.parametrize("command", [("item", "add", "--title", "t", "--type", "task", "--priority", "medium")])
def test_a_command_killed_between_the_state_write_and_its_commit_leaves_a_file_the_next_commands_cope_with(
    tmp_path, command
):
    project_root = make_project(tmp_path)
    code = KILLED_AFTER_THE_WRITE.format(scripts=str(copy_src_root(project_root)), argv=list(command))

    killed = subprocess.run([sys.executable, "-c", code], cwd=str(project_root), capture_output=True, text=True)

    assert killed.returncode == 137, killed.stderr
    assert len(_dirty_state(project_root)) == 1  # the written, uncommitted item file
    after = run_ccpr(project_root, "item", "add", "--title", "u", "--type", "task", "--priority", "medium")
    assert after.returncode == 0, after.stderr
    listed = json.loads(_ok(project_root, "item", "list", "--json").stdout)
    assert len(listed) == 2
