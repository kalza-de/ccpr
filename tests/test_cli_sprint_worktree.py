"""`ccpr sprint worktree <id>` through the real entry point: exit codes, `--json`,
the plain text, the setup from `commands.setup` and the way out a refusal names.
"""

import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

from _git_operation_helpers import add_conflicting_branches, start_stopped_operation
from _cli_engine_test_helpers import (
    DEFAULT_CONFIG,
    ccpr_argv,
    commit_all,
    copy_src_root,
    ccpr_env,
    git,
    make_project,
    run_ccpr,
)

SETUP = f'{sys.executable} -c \'open("setup-ran", "w").write("ok")\''


def _project(tmp_path, setup=None):
    config = DEFAULT_CONFIG + (f"  setup: {json.dumps(setup)}\n" if setup else "")
    root = make_project(tmp_path, config=config)
    (root / ".gitignore").write_text("setup-ran\n", encoding="utf-8")
    commit_all(root, "ignore the setup marker")
    return root


def _worktree(project_root, item="IC-1"):
    return project_root / ".ccpr-worktrees" / item


def test_a_new_item_worktree_is_created_and_reported_as_json(tmp_path):
    project_root = _project(tmp_path)

    result = run_ccpr(project_root, "sprint", "worktree", "IC-1", "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert Path(payload["worktree"]).resolve() == _worktree(project_root).resolve()
    assert payload["branch"] == "item/IC-1"
    assert payload["integration_branch"] == git(project_root, "branch", "--show-current").strip()
    assert payload["created"] is True and payload["rebased"] is False
    assert payload["commits"] == [] and payload["setup"] is None
    assert git(_worktree(project_root), "branch", "--show-current").strip() == "item/IC-1"


def test_sprint_worktree_creates_the_item_worktree_inside_the_project(tmp_path):
    project_root = _project(tmp_path)

    result = run_ccpr(project_root, "sprint", "worktree", "IC-1", "--json")

    assert result.returncode == 0, result.stderr
    assert Path(json.loads(result.stdout)["worktree"]) == project_root.resolve() / ".ccpr-worktrees" / "IC-1"
    assert not (project_root.parent / "project.worktrees").exists()


def test_commits_of_a_rebased_branch_carry_the_new_hash_and_subject(tmp_path):
    project_root = _project(tmp_path)
    run_ccpr(project_root, "sprint", "worktree", "IC-1")
    worktree = _worktree(project_root)
    (worktree / "item.txt").write_text("x\n", encoding="utf-8")
    git(worktree, "add", "item.txt")
    git(worktree, "commit", "-q", "-m", "feat: item work")
    (project_root / "later.txt").write_text("y\n", encoding="utf-8")
    commit_all(project_root, "feat: later")

    result = run_ccpr(project_root, "sprint", "worktree", "IC-1", "--json")

    payload = json.loads(result.stdout)
    assert payload["created"] is False and payload["rebased"] is True
    assert payload["commits"] == [{"hash": git(worktree, "rev-parse", "HEAD").strip(), "subject": "feat: item work"}]


def test_commands_setup_runs_in_the_worktree_and_is_reported(tmp_path):
    project_root = _project(tmp_path, setup=SETUP)

    result = run_ccpr(project_root, "sprint", "worktree", "IC-1", "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["setup"] == {"command": SETUP, "status": "ok"}
    assert (_worktree(project_root) / "setup-ran").read_text(encoding="utf-8") == "ok"
    assert not (project_root / "setup-ran").exists()


def test_a_failing_setup_exits_1_names_the_command_and_keeps_the_worktree(tmp_path):
    failing = f"{sys.executable} -c 'import sys; print(\"no network\"); sys.exit(4)'"
    project_root = _project(tmp_path, setup=failing)

    result = run_ccpr(project_root, "sprint", "worktree", "IC-1")

    assert result.returncode == 1
    assert failing in result.stderr and "exit status 4" in result.stderr and "no network" in result.stderr
    assert _worktree(project_root).is_dir()


def test_plain_output_says_when_no_setup_is_configured(tmp_path):
    project_root = _project(tmp_path)

    result = run_ccpr(project_root, "sprint", "worktree", "IC-1")

    assert result.returncode == 0, result.stderr
    assert "worktree ready:" in result.stdout and "item/IC-1 (created)" in result.stdout
    assert "no commands.setup in ccpr.config.yml: nothing was run" in result.stdout


def test_plain_output_names_the_setup_that_ran(tmp_path):
    project_root = _project(tmp_path, setup=SETUP)

    result = run_ccpr(project_root, "sprint", "worktree", "IC-1")

    assert f"setup ok: {SETUP}" in result.stdout


def test_a_dirty_worktree_exits_1_and_lists_the_paths(tmp_path):
    project_root = _project(tmp_path)
    run_ccpr(project_root, "sprint", "worktree", "IC-1")
    (_worktree(project_root) / "scratch.txt").write_text("x\n", encoding="utf-8")

    result = run_ccpr(project_root, "sprint", "worktree", "IC-1", "--json")

    assert result.returncode == 1
    assert "scratch.txt" in result.stderr and result.stdout == ""


def test_the_way_out_of_a_foreign_worktree_refusal_works_when_run_from_the_message(tmp_path):
    project_root = _project(tmp_path)
    git(project_root, "worktree", "add", "-q", "-b", "other", str(_worktree(project_root)))
    refused = run_ccpr(project_root, "sprint", "worktree", "IC-1")
    assert refused.returncode == 1

    first, second = re.findall(r"`([^`]+)`", refused.stderr)
    removed = subprocess.run(shlex.split(first), cwd=project_root, capture_output=True, text=True)
    assert removed.returncode == 0, removed.stderr
    assert second.startswith("ccpr sprint worktree IC-1")
    retried = run_ccpr(project_root, *shlex.split(second)[1:])

    assert retried.returncode == 0, retried.stderr
    assert git(_worktree(project_root), "branch", "--show-current").strip() == "item/IC-1"


def test_a_detached_main_checkout_exits_1_and_creates_nothing(tmp_path):
    project_root = _project(tmp_path)
    git(project_root, "checkout", "-q", "--detach")

    result = run_ccpr(project_root, "sprint", "worktree", "IC-1")

    assert result.returncode == 1 and "detached HEAD" in result.stderr
    assert not _worktree(project_root).exists()


def test_an_item_branch_in_the_main_checkout_exits_1_and_creates_nothing(tmp_path):
    project_root = _project(tmp_path)
    git(project_root, "checkout", "-q", "-b", "item/IC-9")

    result = run_ccpr(project_root, "sprint", "worktree", "IC-1")

    assert result.returncode == 1 and "item/IC-9" in result.stderr
    assert not _worktree(project_root).exists()


def test_an_invalid_item_id_exits_1(tmp_path):
    project_root = _project(tmp_path)

    result = run_ccpr(project_root, "sprint", "worktree", "../x")

    assert result.returncode == 1 and "invalid item id" in result.stderr


def test_the_item_id_is_required(tmp_path):
    project_root = _project(tmp_path)

    assert run_ccpr(project_root, "sprint", "worktree").returncode == 2


def test_a_git_operation_in_progress_in_the_main_checkout_refuses_and_creates_nothing(tmp_path):
    project_root = _project(tmp_path)
    add_conflicting_branches(project_root)
    start_stopped_operation(project_root, "merge")

    result = run_ccpr(project_root, "sprint", "worktree", "IC-1")

    assert result.returncode == 1 and "merge is in progress" in result.stderr
    assert not _worktree(project_root).exists()


def _commit_in(root, name, subject):
    (root / name).write_text("x\n", encoding="utf-8")
    git(root, "add", name)
    git(root, "commit", "-q", "-m", subject)


def test_plain_output_of_a_new_worktree_is_exactly_these_lines(tmp_path):
    project_root = _project(tmp_path)
    integration = git(project_root, "branch", "--show-current").strip()

    result = run_ccpr(project_root, "sprint", "worktree", "IC-1")

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        f"worktree ready: {_worktree(project_root).resolve()}",
        f"  branch item/IC-1 (created), integration branch {integration}, not rebased",
        "  no commands.setup in ccpr.config.yml: nothing was run",
    ]


def test_plain_output_of_an_up_to_date_existing_worktree_says_existing_and_not_rebased(tmp_path):
    project_root = _project(tmp_path)
    integration = git(project_root, "branch", "--show-current").strip()
    run_ccpr(project_root, "sprint", "worktree", "IC-1")

    result = run_ccpr(project_root, "sprint", "worktree", "IC-1")

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[1] == (
        f"  branch item/IC-1 (existing), integration branch {integration}, not rebased"
    )


def test_plain_output_lists_each_item_commit_as_hash_and_sanitized_subject_after_a_rebase(tmp_path):
    project_root = _project(tmp_path)
    integration = git(project_root, "branch", "--show-current").strip()
    run_ccpr(project_root, "sprint", "worktree", "IC-1")
    worktree = _worktree(project_root)
    _commit_in(worktree, "a.txt", "feat: first")
    _commit_in(worktree, "b.txt", "feat: red\x1b[31m and\rspoofed")
    first, second = git(worktree, "log", "--reverse", "--format=%H", f"{integration}..HEAD").split()
    (project_root / "later.txt").write_text("y\n", encoding="utf-8")
    commit_all(project_root, "feat: later")

    result = run_ccpr(project_root, "sprint", "worktree", "IC-1")

    assert result.returncode == 0, result.stderr
    hashes = git(worktree, "log", "--reverse", "--format=%H", f"{integration}..HEAD").split()
    assert hashes != [first, second]
    assert result.stdout.splitlines()[1:4] == [
        f"  branch item/IC-1 (existing), integration branch {integration}, rebased",
        f"  {hashes[0]} feat: first",
        f"  {hashes[1]} feat: red\\x1b[31m and\\x0dspoofed",
    ]
    assert "\x1b" not in result.stdout and "\r" not in result.stdout


def test_plain_output_shows_a_control_character_of_the_setup_command_sanitized(tmp_path):
    setup = f"{sys.executable} -c pass \x1b[31m"
    project_root = _project(tmp_path, setup=setup)

    result = run_ccpr(project_root, "sprint", "worktree", "IC-1")

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == f"  setup ok: {sys.executable} -c pass \\x1b[31m"
    assert "\x1b" not in result.stdout


def test_plain_output_shows_a_control_character_of_the_worktree_path_sanitized(tmp_path):
    project_root = _project(tmp_path)
    odd_root = project_root.with_name("pro\x1bject")
    project_root.rename(odd_root)

    result = run_ccpr(odd_root, "sprint", "worktree", "IC-1")

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[0].endswith("pro\\x1bject/.ccpr-worktrees/IC-1")
    assert "\x1b" not in result.stdout


def test_plain_output_shows_a_control_character_of_the_integration_branch_sanitized(tmp_path):
    project_root = _project(tmp_path)
    git(project_root, "branch", "-m", "trunk\u0085next")

    result = run_ccpr(project_root, "sprint", "worktree", "IC-1")

    assert result.returncode == 0, result.stderr
    assert (
        result.stdout.splitlines()[1] == r"  branch item/IC-1 (created), integration branch trunk\x85next, not rebased"
    )
    assert "\u0085" not in result.stdout


def test_a_dirty_path_with_a_control_character_is_listed_sanitized(tmp_path):
    project_root = _project(tmp_path)
    run_ccpr(project_root, "sprint", "worktree", "IC-1")
    (_worktree(project_root) / "evil\x1b[31m.txt").write_text("x\n", encoding="utf-8")

    result = run_ccpr(project_root, "sprint", "worktree", "IC-1")

    assert result.returncode == 1
    assert "uncommitted or untracked files: evil\\x1b[31m.txt" in result.stderr
    assert "\x1b" not in result.stderr


def test_a_project_without_a_config_file_still_gets_its_worktree_and_runs_no_setup(tmp_path):
    project_root = _project(tmp_path)
    (project_root / "ccpr.config.yml").unlink()
    commit_all(project_root, "drop the config")

    result = run_ccpr(project_root, "sprint", "worktree", "IC-1")

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == "  no commands.setup in ccpr.config.yml: nothing was run"
    assert _worktree(project_root).is_dir()


def test_a_config_without_commands_still_gets_its_worktree_and_runs_no_setup(tmp_path):
    root = make_project(tmp_path, config="version: 1\nwork_items:\n  provider: files\ncompanion_level: step\n")

    result = run_ccpr(root, "sprint", "worktree", "IC-1")

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == "  no commands.setup in ccpr.config.yml: nothing was run"
    assert _worktree(root).is_dir()


def test_the_project_option_names_the_project_when_run_from_a_directory_outside_it(tmp_path):
    project_root = _project(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    result = subprocess.run(
        ccpr_argv("sprint", "worktree", "IC-1", "--project", str(project_root)),
        capture_output=True,
        text=True,
        cwd=str(elsewhere),
        env=ccpr_env(copy_src_root(project_root)),
    )

    assert result.returncode == 0, result.stderr
    assert git(_worktree(project_root), "branch", "--show-current").strip() == "item/IC-1"
    assert list(elsewhere.iterdir()) == []
