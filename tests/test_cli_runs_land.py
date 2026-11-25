"""`ccpr runs land`: prepare the landing of a run in a worktree through the real CLI."""

import json
import shutil
import subprocess

import pytest

from _cli_engine_test_helpers import git, run_ccpr
from _run_worktree_test_helpers import commit_file, land, project as _project, run_named, start as _start
from _run_worktree_test_helpers import worktree_of as _wt


def _started(tmp_path):
    root = _project(tmp_path, setup=None)
    return root, _start(root)["run"]


def _head(tree):
    return git(tree, "rev-parse", "HEAD").strip()


def test_land_with_an_unmoved_integration_branch_merges_nothing(tmp_path):
    root, run_id = _started(tmp_path)
    tip = commit_file(_wt(root, run_id), "feature.txt", "feature\n")

    result = land(root, "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["run"] == run_id
    assert payload["worktree"] == str(_wt(root, run_id))
    assert payload["branch"] == f"run/{run_id}"
    assert payload["integration_branch"] == "main"
    assert payload["merged"] is False
    assert payload["merge_commit"] is None
    assert payload["conflicts"] == []
    assert payload["protected"] == []
    assert _head(_wt(root, run_id)) == tip


def test_land_does_not_merge_when_the_integration_branch_moved_only_in_the_engine_state(tmp_path):
    root, run_id = _started(tmp_path)
    assert git(root, "log", "--format=%s", "-1").startswith(
        "chore(ccpr)"
    )  # the start commit is on main, not on the run
    tip = commit_file(_wt(root, run_id), "feature.txt", "feature\n")

    result = land(root, "--json")

    assert json.loads(result.stdout)["merged"] is False
    assert _head(_wt(root, run_id)) == tip


def test_land_merges_a_moved_integration_branch_with_a_merge_commit_in_the_worktree(tmp_path):
    root, run_id = _started(tmp_path)
    own = commit_file(_wt(root, run_id), "feature.txt", "feature\n")
    moved = commit_file(root, "other.txt", "other\n")

    result = land(root, "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    merge = _head(_wt(root, run_id))
    assert (payload["merged"], payload["merge_commit"], payload["conflicts"]) == (True, merge, [])
    assert git(_wt(root, run_id), "rev-parse", "HEAD^1", "HEAD^2").split() == [
        own,
        git(root, "rev-parse", "HEAD").strip(),
    ]
    assert git(_wt(root, run_id), "log", "-1", "--format=%s").strip() == f"Merge branch 'main' into run/{run_id}"
    assert (_wt(root, run_id) / "other.txt").read_text(encoding="utf-8") == "other\n"
    assert git(root, "branch", "--show-current").strip() == "main"
    assert moved in git(_wt(root, run_id), "log", "--format=%H").split()


def test_land_a_second_time_has_nothing_left_to_merge(tmp_path):
    root, run_id = _started(tmp_path)
    commit_file(root, "other.txt", "other\n")
    land(root)
    merge = _head(_wt(root, run_id))

    again = json.loads(land(root, "--json").stdout)

    assert (again["merged"], again["merge_commit"]) == (False, None)
    assert _head(_wt(root, run_id)) == merge


def test_land_prints_one_line_per_fact(tmp_path):
    root, run_id = _started(tmp_path)

    unmoved = land(root)
    commit_file(root, "other.txt", "other\n")
    merged = land(root)

    assert unmoved.stdout.splitlines() == [
        f"worktree: {_wt(root, run_id)}",
        "nothing to merge: main has no change that run/" + run_id + " lacks",
    ]
    assert merged.stdout.splitlines() == [
        f"worktree: {_wt(root, run_id)}",
        f"merged main into run/{run_id}: {_head(_wt(root, run_id))}",
    ]


def _conflict(tmp_path):
    root, run_id = _started(tmp_path)
    commit_file(_wt(root, run_id), "shared.txt", "run side\n")
    commit_file(root, "shared.txt", "main side\n")
    return root, run_id


def test_land_with_a_conflict_leaves_the_merge_open_lists_the_files_and_exits_one(tmp_path):
    root, run_id = _conflict(tmp_path)
    tip = _head(_wt(root, run_id))

    result = land(root)

    assert result.returncode == 1
    assert "conflicts in shared.txt" in result.stderr
    assert f"merge is left open in {_wt(root, run_id)}" in result.stderr
    assert _head(_wt(root, run_id)) == tip
    assert (
        git(_wt(root, run_id), "rev-parse", "--verify", "MERGE_HEAD").strip() == git(root, "rev-parse", "HEAD").strip()
    )
    assert "<<<<<<<" in (_wt(root, run_id) / "shared.txt").read_text(encoding="utf-8")


def test_land_with_a_conflict_prints_no_json_on_stdout_without_the_json_flag(tmp_path):
    root, _run_id = _conflict(tmp_path)

    result = land(root)

    assert (result.returncode, result.stdout) == (1, "")


def test_land_with_a_conflict_prints_the_conflicting_files_as_json_too(tmp_path):
    root, run_id = _conflict(tmp_path)

    result = land(root, "--json")

    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert (payload["merged"], payload["merge_commit"], payload["conflicts"]) == (False, None, ["shared.txt"])
    assert payload["run"] == run_id and payload["integration_branch"] == "main"
    assert "conflicts in shared.txt" in result.stderr


def test_the_way_out_of_a_conflict_works_through_the_cli_until_land_exits_zero(tmp_path):
    root, run_id = _conflict(tmp_path)
    message = land(root).stderr
    worktree = _wt(root, run_id)

    (worktree / "shared.txt").write_text("resolved\n", encoding="utf-8")
    assert run_named(message, " add ", files="shared.txt").returncode == 0
    assert run_named(message, "commit --no-edit").returncode == 0
    again = land(root, "--json")

    assert again.returncode == 0, again.stderr
    assert json.loads(again.stdout)["merged"] is False
    assert git(worktree, "log", "-1", "--format=%s").strip() == f"Merge branch 'main' into run/{run_id}"
    assert (worktree / "shared.txt").read_text(encoding="utf-8") == "resolved\n"


def test_land_while_a_merge_is_in_progress_names_how_to_finish_or_give_it_up(tmp_path):
    root, run_id = _conflict(tmp_path)
    land(root)
    worktree = _wt(root, run_id)

    result = land(root)

    assert result.returncode == 1
    assert f"a merge is in progress in {worktree}" in result.stderr
    assert "after resolving it finish it with" in result.stderr
    assert run_named(result.stderr, "merge --abort").returncode == 0  # the way to give it up
    assert git(worktree, "status", "--porcelain").strip() == ""
    assert land(root).returncode == 1  # and landing again meets the same conflict


@pytest.mark.parametrize(
    "path",
    [
        "ccpr.config.yml",
        ".claude/rules/constitution.md",
        ".claude/settings.json",
        ".claude/agents/x.md",
        ".ccpr-custom/phases/x.md",
        ".ccpr-state/x.yml",
        ".ccpr-state/runs/bugfix-0000.md",
    ],
)
def test_land_refuses_a_branch_that_changes_a_protected_path_naming_commit_and_path(tmp_path, path):
    root, run_id = _started(tmp_path)
    sha = commit_file(_wt(root, run_id), path, "changed\n", "touch a protected path")
    tip = _head(_wt(root, run_id))

    result = land(root)

    assert result.returncode == 1
    assert f"{sha[:7]} {path}" in result.stderr
    assert "only a human changes" in result.stderr
    assert _head(_wt(root, run_id)) == tip


def test_land_lets_a_change_to_a_rule_other_than_the_constitution_pass(tmp_path):
    root, run_id = _started(tmp_path)
    commit_file(_wt(root, run_id), ".claude/rules/mine.md", "a rule\n")

    result = land(root)

    assert result.returncode == 0, result.stderr


def test_land_does_not_see_a_git_ignored_settings_local_file_in_the_worktree(tmp_path):
    root, run_id = _started(tmp_path)
    tree = _wt(root, run_id)
    commit_file(tree, ".gitignore", ".claude/settings.local.json\n", "ignore the local settings")
    (tree / ".claude").mkdir(exist_ok=True)
    (tree / ".claude" / "settings.local.json").write_text("{}\n", encoding="utf-8")

    result = land(root)

    assert result.returncode == 0, result.stderr
    assert git(tree, "status", "--porcelain").strip() == ""


def test_land_lists_every_protected_commit_and_path(tmp_path):
    root, run_id = _started(tmp_path)
    first = commit_file(_wt(root, run_id), "ccpr.config.yml", "a\n")
    second = commit_file(_wt(root, run_id), ".claude/settings.json", "b\n")

    result = land(root)

    assert (
        f"{second[:7]} .claude/settings.json, {first[:7]} ccpr.config.yml" in result.stderr
    )  # newest first, as git logs
    assert "reset --keep" not in result.stderr  # no merge commit among them


def test_land_lets_a_change_under_the_agent_memory_pass(tmp_path):
    root, run_id = _started(tmp_path)
    commit_file(_wt(root, run_id), ".claude/agent-memory/senior-developer/MEMORY.md", "note\n")

    result = land(root, "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["protected"] == []


def test_land_refuses_a_protected_path_before_it_merges_anything(tmp_path):
    root, run_id = _started(tmp_path)
    commit_file(_wt(root, run_id), "ccpr.config.yml", "a\n")
    commit_file(root, "other.txt", "other\n")
    tip = _head(_wt(root, run_id))

    result = land(root)

    assert result.returncode == 1
    assert _head(_wt(root, run_id)) == tip


def test_a_conflict_resolution_that_touches_a_protected_path_is_refused_and_its_way_out_works(tmp_path):
    root, run_id = _conflict(tmp_path)
    worktree = _wt(root, run_id)
    land(root)
    (worktree / "shared.txt").write_text("resolved\n", encoding="utf-8")
    (worktree / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\nextra: 1\n", encoding="utf-8"
    )
    git(worktree, "add", "shared.txt", "ccpr.config.yml")
    git(worktree, "commit", "-q", "--no-edit")
    merge = _head(worktree)

    refused = land(root)

    assert refused.returncode == 1
    assert f"{merge[:7]} ccpr.config.yml" in refused.stderr
    assert "shared.txt" not in refused.stderr.split("only a human changes:")[1].split(" -- ")[0]
    assert f"if the merge commit {merge[:7]} is the tip of run/{run_id}, it is undone with" in refused.stderr
    assert "reset --hard" not in refused.stderr
    assert run_named(refused.stderr, "reset --keep").returncode == 0
    assert _head(worktree) == git(worktree, "rev-parse", f"{merge}^1").strip()
    assert "conflicts in shared.txt" in land(root).stderr  # the way out leads back to the conflict, resolved again


def test_land_refuses_a_dirty_worktree_and_committing_is_the_way_out(tmp_path):
    root, run_id = _started(tmp_path)
    worktree = _wt(root, run_id)
    commit_file(root, "other.txt", "other\n")
    (worktree / "scratch.txt").write_text("loose\n", encoding="utf-8")

    refused = land(root)

    assert refused.returncode == 1
    assert f"the worktree {worktree} has uncommitted changes: scratch.txt" in refused.stderr
    assert not (worktree / "other.txt").exists()
    assert run_named(refused.stderr, "add <paths>", paths="scratch.txt").returncode == 0
    assert run_named(refused.stderr, "commit -m", message="scratch").returncode == 0
    assert land(root).returncode == 0


def test_land_ignores_the_agent_memory_in_the_worktree_when_it_asks_about_uncommitted_changes(tmp_path):
    root, run_id = _started(tmp_path)
    memory = _wt(root, run_id) / ".claude" / "agent-memory" / "senior-developer"
    memory.mkdir(parents=True)
    (memory / "MEMORY.md").write_text("note\n", encoding="utf-8")

    assert land(root).returncode == 0


def test_land_of_a_run_without_a_worktree_succeeds_changes_nothing_and_says_there_is_nothing_to_land(tmp_path):
    root = _project(tmp_path, setup=None)
    run_id = _start(root, "plain")["run"]
    head = _head(root)

    result = land(root)

    assert result.returncode == 0, result.stderr
    assert result.stdout == f"nothing to land: run {run_id} has no worktree\n"
    assert _head(root) == head
    assert git(root, "status", "--porcelain").strip() == ""
    assert "run/" not in git(root, "branch", "--list", "run/*")


def test_land_of_a_run_without_a_worktree_reports_merged_false_in_json(tmp_path):
    root = _project(tmp_path, setup=None)
    run_id = _start(root, "plain")["run"]

    result = land(root, "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["run"] == run_id
    assert payload["merged"] is False
    assert payload["merge_commit"] is None
    assert payload["worktree"] is None
    assert payload["conflicts"] == [] and payload["protected"] == []


def test_land_names_the_way_out_when_the_worktree_directory_is_missing_and_it_works(tmp_path):
    root, run_id = _started(tmp_path)
    worktree = _wt(root, run_id)
    shutil.rmtree(worktree)

    refused = land(root)

    assert refused.returncode == 1
    assert f"the worktree {worktree} of run {run_id} is missing" in refused.stderr
    assert run_named(refused.stderr, "worktree prune").returncode == 0
    assert run_named(refused.stderr, "worktree add").returncode == 0
    assert land(root).returncode == 0


def test_land_refuses_when_the_main_checkout_is_on_a_detached_head_and_the_way_out_works(tmp_path):
    root, _run_id = _started(tmp_path)
    git(root, "checkout", "-q", "--detach")

    refused = land(root)

    assert refused.returncode == 1
    assert "detached HEAD" in refused.stderr
    git(root, "switch", "-q", "main")
    assert land(root).returncode == 0


@pytest.mark.parametrize("checked_out", ["detached", "other-branch"])
def test_land_refuses_a_worktree_that_does_not_have_the_run_branch_checked_out_and_the_way_out_works(
    tmp_path, checked_out
):
    root, run_id = _started(tmp_path)
    worktree = _wt(root, run_id)
    commit_file(root, "other.txt", "other\n")
    git(worktree, "switch", "-q", "--detach") if checked_out == "detached" else git(
        worktree, "switch", "-q", "-c", "scratch"
    )
    before = _head(worktree)

    refused = land(root)

    assert refused.returncode == 1
    expected = "a detached HEAD" if checked_out == "detached" else "the branch scratch"
    assert f"the worktree {worktree} has {expected} checked out, not run/{run_id}" in refused.stderr
    assert _head(worktree) == before
    assert not (worktree / "other.txt").exists()
    assert run_named(refused.stderr, "switch run/").returncode == 0
    assert land(root).returncode == 0
    assert (worktree / "other.txt").exists()


def test_land_checks_the_checked_out_branch_before_it_looks_at_uncommitted_changes(tmp_path):
    root, run_id = _started(tmp_path)
    worktree = _wt(root, run_id)
    git(worktree, "switch", "-q", "--detach")
    (worktree / "scratch.txt").write_text("loose\n", encoding="utf-8")

    refused = land(root)

    assert "checked out, not run/" in refused.stderr
    assert "uncommitted changes" not in refused.stderr


def test_land_refuses_when_the_run_branch_is_gone(tmp_path):
    root, run_id = _started(tmp_path)
    git(root, "worktree", "remove", "--force", str(_wt(root, run_id)))
    git(root, "branch", "-D", f"run/{run_id}")

    result = land(root)

    assert result.returncode == 1
    assert f"the branch run/{run_id} of run {run_id} does not exist" in result.stderr


def test_land_refuses_a_closed_run(tmp_path):
    root, run_id = _started(tmp_path)
    assert run_ccpr(root, "runs", "abandon", run_id, "--reason", "done with it").returncode == 0

    result = land(root, "--run", run_id)

    assert result.returncode == 1
    assert "not open" in result.stderr


def _hook(root, name, script):
    path = root / ".git" / "hooks" / name
    path.write_text("#!/bin/sh\n" + script, encoding="utf-8")
    path.chmod(0o755)


def test_a_merge_that_fails_without_a_conflict_is_refused_with_git_s_reason_and_leaves_nothing(tmp_path):
    root, run_id = _started(tmp_path)
    commit_file(root, "other.txt", "other\n")
    _hook(root, "pre-merge-commit", "echo 'no merges today' >&2\nexit 1\n")
    tip = _head(_wt(root, run_id))

    result = land(root)

    assert result.returncode == 1
    assert f"merging main into run/{run_id} failed in {_wt(root, run_id)}" in result.stderr
    assert _head(_wt(root, run_id)) == tip


def test_a_refused_landing_prints_nothing_on_stdout_in_json_mode_and_the_message_on_stderr(tmp_path):
    root, run_id = _started(tmp_path)
    commit_file(_wt(root, run_id), "ccpr.config.yml", "a\n")

    result = land(root, "--json")

    assert result.returncode == 1
    assert result.stdout == ""
    assert "only a human changes" in result.stderr


def test_land_is_refused_while_git_is_busy_in_the_main_checkout(tmp_path):
    root, run_id = _started(tmp_path)
    commit_file(_wt(root, run_id), "shared.txt", "run side\n")
    git(root, "switch", "-q", "-c", "side")
    commit_file(root, "shared.txt", "side\n")
    git(root, "switch", "-q", "main")
    commit_file(root, "shared.txt", "main\n")
    assert subprocess.run(["git", "-C", str(root), "merge", "side"], capture_output=True).returncode != 0
    head = _head(_wt(root, run_id))

    result = land(root)

    assert result.returncode == 1
    assert "a merge is in progress" in result.stderr and f"in {root}" in result.stderr
    assert _head(_wt(root, run_id)) == head


def test_land_gives_the_same_reason_as_status_when_the_range_cannot_be_determined(tmp_path):
    root, _run_id = _started(tmp_path)
    git(root, "checkout", "-q", "--detach")

    reason = json.loads(run_ccpr(root, "status", "--json").stdout)["review_range_error"]
    result = land(root)

    assert result.returncode == 1
    assert result.stderr.strip() == f"ccpr runs: error: {reason}"


def test_land_prints_the_worktree_path_without_terminal_escapes(tmp_path, monkeypatch, capsys):
    from ccpr import cli
    from ccpr.engine import landing

    from _cli_engine_test_helpers import use_copy_data

    root, _run_id = _started(tmp_path)
    use_copy_data(monkeypatch, root)
    result = landing.Landing("r", "/w\x1b[31m/path", "run/r", "main", merged=False)
    monkeypatch.setattr(landing, "land", lambda project_root, run_state: result)

    code = cli.main(["runs", "land", "--project", str(root)])

    out = capsys.readouterr().out
    assert code == 0
    assert out.splitlines()[0].startswith("worktree: /w")
    assert "\x1b" not in out


def test_the_way_to_give_up_a_conflict_works_through_the_cli_from_the_message_text(tmp_path):
    root, run_id = _conflict(tmp_path)
    message = land(root).stderr
    worktree = _wt(root, run_id)

    assert run_named(message, "merge --abort").returncode == 0

    assert git(worktree, "status", "--porcelain").strip() == ""
    assert not (worktree / "shared.txt").read_text(encoding="utf-8").startswith("<<<<<<<")


def _started_with_file(tmp_path, name):
    """A project whose main checkout holds `name` (committed) before the run starts; returns `(root, run id)`."""
    root = _project(tmp_path, setup=None)
    commit_file(root, name, "kept\n", "add a file before the run")
    return root, _start(root)["run"]


def _move(tree, source, target, message="move it"):
    (tree / target).parent.mkdir(parents=True, exist_ok=True)
    git(tree, "mv", source, target)
    git(tree, "commit", "-q", "-m", message)
    return _head(tree)


def test_land_refuses_a_rename_out_of_a_protected_directory_naming_the_old_path(tmp_path):
    root, run_id = _started_with_file(tmp_path, ".claude/agents/a.md")
    sha = _move(_wt(root, run_id), ".claude/agents/a.md", "docs/a.md")

    result = land(root)

    assert result.returncode == 1
    assert f"{sha[:7]} .claude/agents/a.md" in result.stderr


def test_land_refuses_a_rename_into_a_protected_directory_naming_the_new_path(tmp_path):
    root, run_id = _started_with_file(tmp_path, "docs/a.md")
    sha = _move(_wt(root, run_id), "docs/a.md", ".claude/agents/a.md")

    result = land(root)

    assert result.returncode == 1
    assert f"{sha[:7]} .claude/agents/a.md" in result.stderr


def test_land_refuses_a_commit_with_an_engine_subject_on_the_run_branch(tmp_path):
    root, run_id = _started(tmp_path)
    sha = commit_file(_wt(root, run_id), "ccpr.config.yml", "a\n", "chore(ccpr): x")

    result = land(root)

    assert result.returncode == 1
    assert f"{sha[:7]} ccpr.config.yml" in result.stderr
