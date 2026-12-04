"""Every command that builds a worktree refuses, before it creates anything, while git does not ignore
`.ccpr-worktrees/`, and the way its message names (`ccpr init`, commit `.gitignore`) leads to a working command.
"""

import json

from _cli_engine_test_helpers import git, make_project, run_ccpr
from _run_worktree_test_helpers import RECIPE, branches, run_files
from _sprint_worktree_test_helpers import KEYED_CONFIG
from _worktrees_ignore_way_out import follow_the_way_out


def _unignored_project(tmp_path, config):
    root = make_project(tmp_path, config=config, ignore_worktrees=False)
    (root / "ccpr.config.yml").write_text(config, encoding="utf-8")
    recipes = root.parent / "ccpr" / "src" / "ccpr" / "data" / "recipes"
    (recipes / "in-worktree.md").write_text(RECIPE.format(id="in-worktree", field="worktree: true\n"), encoding="utf-8")
    return root


def _nothing_created(root, head, before_branches):
    assert git(root, "rev-parse", "HEAD").strip() == head
    assert branches(root) == before_branches
    assert run_files(root) == []
    assert not (root / ".ccpr-worktrees").exists()
    assert git(root, "worktree", "list", "--porcelain").count("worktree ") == 1


def _state(root):
    return git(root, "rev-parse", "HEAD").strip(), branches(root)


def test_runs_start_of_a_worktree_recipe_refuses_creates_nothing_and_the_way_out_works(tmp_path):
    root = _unignored_project(
        tmp_path, 'version: 1\nwork_items:\n  provider: files\ncompanion_level: step\ncommands:\n  tests: "true"\n'
    )
    head, before = _state(root)

    refused = run_ccpr(root, "runs", "start", "in-worktree")

    assert refused.returncode == 1
    _nothing_created(root, head, before)
    follow_the_way_out(root, refused.stderr)
    started = run_ccpr(root, "runs", "start", "in-worktree", "--json")
    assert started.returncode == 0, started.stderr
    assert (root / ".ccpr-worktrees" / json.loads(started.stdout)["run"]).is_dir()


def test_sprint_worktree_refuses_creates_nothing_and_the_way_out_works(tmp_path):
    root = _unignored_project(tmp_path, KEYED_CONFIG)
    head, before = _state(root)

    refused = run_ccpr(root, "sprint", "worktree", "IC-1")

    assert refused.returncode == 1
    _nothing_created(root, head, before)
    follow_the_way_out(root, refused.stderr)
    created = run_ccpr(root, "sprint", "worktree", "IC-1", "--json")
    assert created.returncode == 0, created.stderr
    assert (root / ".ccpr-worktrees" / "IC-1").is_dir()


def test_sprint_start_refuses_creates_no_worktree_and_the_way_out_works(tmp_path):
    root = _unignored_project(tmp_path, KEYED_CONFIG)
    started = run_ccpr(root, "runs", "start", "sprint-loop", "--json")
    assert started.returncode == 0, started.stderr
    run_id = json.loads(started.stdout)["run"]
    head, before = _state(root)

    refused = run_ccpr(root, "sprint", "start", "--json")

    assert refused.returncode == 1
    assert git(root, "rev-parse", "HEAD").strip() == head and branches(root) == before
    assert not (root / ".ccpr-worktrees").exists()
    assert "sprint_worktree" not in (root / ".ccpr-state" / "runs" / f"{run_id}.md").read_text(encoding="utf-8")
    follow_the_way_out(root, refused.stderr)
    again = run_ccpr(root, "sprint", "start", "--json")
    assert again.returncode == 0, again.stderr
    assert (root / ".ccpr-worktrees" / run_id).is_dir()
