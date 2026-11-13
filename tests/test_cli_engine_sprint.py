"""`ccpr sprint start|list` through the real entry point: the sprint of a
per-sprint iteration is created and recorded by `start`, `list` is read-only.
"""

import json
import subprocess
import sys
from pathlib import Path

from _cli_engine_test_helpers import DEFAULT_CONFIG, commit_all, make_project, run_ccpr, use_copy_data

KEYED_CONFIG = DEFAULT_CONFIG + "project:\n  type: cli\n  git_host: unknown\n  key: APP\n"


def _start_sprint_run(tmp_path, config=DEFAULT_CONFIG):
    project_root = make_project(tmp_path, config=config)
    started = run_ccpr(project_root, "runs", "start", "sprint-loop", "--json")
    assert started.returncode == 0, started.stderr
    return project_root, json.loads(started.stdout)["run"]


def test_sprint_start_creates_the_first_sprint_and_records_it_in_the_run(tmp_path):
    project_root, run_id = _start_sprint_run(tmp_path)

    result = run_ccpr(project_root, "sprint", "start", "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["run"] == run_id
    assert payload["sprint"] == "project Sprint 1"
    listed = json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"]
    assert listed[0]["sprint"] == "project Sprint 1"


def _keyed_config_with_setup(setup):
    commands = f'commands:\n  tests: "true"\n  setup: {json.dumps(setup)}\n'
    return KEYED_CONFIG.replace('commands:\n  tests: "true"\n', commands)


def _branch_of(path):
    return subprocess.run(
        ["git", "-C", str(path), "branch", "--show-current"], capture_output=True, text=True
    ).stdout.strip()


def test_sprint_start_makes_the_sprint_worktree_and_records_the_base_branch(tmp_path):
    project_root, run_id = _start_sprint_run(tmp_path, config=KEYED_CONFIG)
    base = _branch_of(project_root)

    result = run_ccpr(project_root, "sprint", "start", "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["sprint_base"] == base
    worktree = project_root.parent / "project.worktrees" / run_id
    assert Path(payload["sprint_worktree"]).resolve() == worktree.resolve()
    assert _branch_of(worktree) == "sprint/APP-Sprint-1"
    assert _branch_of(project_root) == base


def test_sprint_start_runs_commands_setup_in_the_sprint_worktree(tmp_path):
    setup = f'{sys.executable} -c \'open("setup-ran", "w").write("ok")\''
    project_root, run_id = _start_sprint_run(tmp_path, config=_keyed_config_with_setup(setup))

    result = run_ccpr(project_root, "sprint", "start")

    assert result.returncode == 0, result.stderr
    assert (project_root.parent / "project.worktrees" / run_id / "setup-ran").read_text() == "ok"
    assert not (project_root / "setup-ran").exists()


def test_sprint_start_with_a_failing_setup_exits_1_naming_the_cause_and_leaves_no_worktree(tmp_path):
    setup = f"{sys.executable} -c 'import sys; sys.exit(4)'"
    project_root, run_id = _start_sprint_run(tmp_path, config=_keyed_config_with_setup(setup))

    result = run_ccpr(project_root, "sprint", "start")

    assert result.returncode == 1
    assert "exit status 4" in result.stderr and "Traceback" not in result.stderr
    assert not (project_root.parent / "project.worktrees" / run_id).exists()


def test_sprint_start_after_a_failing_setup_names_starting_again_not_removing_what_is_gone(tmp_path):
    setup = f"{sys.executable} -c 'import sys; sys.exit(4)'"
    project_root, run_id = _start_sprint_run(tmp_path, config=_keyed_config_with_setup(setup))

    failed = run_ccpr(project_root, "sprint", "start")

    assert (
        "the worktree and branch were removed -- fix the setup, then run `ccpr sprint start` again -- "
        "the run has no sprint yet" in failed.stderr
    )
    assert "remove it, or move it away" not in failed.stderr
    # the command named in the message works once the setup is fixed
    (project_root / "ccpr.config.yml").write_text(_keyed_config_with_setup("true"), encoding="utf-8")
    commit_all(project_root, "fix the setup")
    again = run_ccpr(project_root, "sprint", "start", "--json")
    assert again.returncode == 0, again.stderr
    assert json.loads(again.stdout)["sprint"] == "APP Sprint 2"
    assert (project_root.parent / "project.worktrees" / run_id).is_dir()


def test_sprint_start_prints_the_worktree_path_in_plain_text(tmp_path):
    project_root, run_id = _start_sprint_run(tmp_path, config=KEYED_CONFIG)

    result = run_ccpr(project_root, "sprint", "start")

    expected = (project_root.parent / "project.worktrees" / run_id).resolve()
    assert f"worktree: {expected}" in result.stdout


def test_sprint_start_names_the_sprint_after_the_configured_project_key(tmp_path):
    project_root, _run_id = _start_sprint_run(tmp_path, config=KEYED_CONFIG)

    result = run_ccpr(project_root, "sprint", "start", "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["sprint"] == "APP Sprint 1"


def test_sprint_start_prints_the_sprint_name_in_plain_text(tmp_path):
    project_root, _run_id = _start_sprint_run(tmp_path, config=KEYED_CONFIG)

    result = run_ccpr(project_root, "sprint", "start")

    assert result.returncode == 0, result.stderr
    assert "APP Sprint 1" in result.stdout


def test_a_second_sprint_start_returns_the_same_sprint(tmp_path):
    project_root, _run_id = _start_sprint_run(tmp_path, config=KEYED_CONFIG)
    run_ccpr(project_root, "sprint", "start")

    result = run_ccpr(project_root, "sprint", "start", "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["sprint"] == "APP Sprint 1"
    sprints = json.loads(run_ccpr(project_root, "sprint", "list", "--json").stdout)
    assert [s["name"] for s in sprints] == ["APP Sprint 1"]


def test_sprint_start_accepts_an_explicit_run(tmp_path):
    project_root, run_id = _start_sprint_run(tmp_path, config=KEYED_CONFIG)
    run_ccpr(project_root, "runs", "start", "bugfix")

    result = run_ccpr(project_root, "sprint", "start", "--run", run_id, "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["run"] == run_id


def test_sprint_start_is_refused_in_a_phase_that_does_not_repeat_per_sprint(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")

    result = run_ccpr(project_root, "sprint", "start")

    assert result.returncode == 1
    assert "per-sprint" in result.stderr
    assert "Traceback" not in result.stderr
    assert json.loads(run_ccpr(project_root, "sprint", "list", "--json").stdout) == []


def test_sprint_start_without_an_open_run_is_a_clean_error(tmp_path):
    project_root = make_project(tmp_path)

    result = run_ccpr(project_root, "sprint", "start")

    assert result.returncode != 0
    assert "no open run" in result.stderr
    assert "Traceback" not in result.stderr


def test_sprint_start_turns_an_unexpected_failure_into_a_clean_engine_error(tmp_path, monkeypatch, capsys):
    from ccpr.commands import sprint_cmd
    from ccpr.engine import runs as runs_mod

    project_root, _run_id = _start_sprint_run(tmp_path)
    use_copy_data(monkeypatch, project_root)

    def _boom(*args, **kwargs):
        raise RuntimeError("simulated crash under a race")

    monkeypatch.setattr(runs_mod, "start_sprint", _boom)

    code = sprint_cmd.run(["start", "--project", str(project_root)])

    err = capsys.readouterr().err
    assert code == 1
    assert "simulated crash under a race" in err
    assert "Traceback" not in err


def test_sprint_list_on_a_fresh_project_is_empty(tmp_path):
    project_root = make_project(tmp_path)

    plain = run_ccpr(project_root, "sprint", "list")
    as_json = run_ccpr(project_root, "sprint", "list", "--json")

    assert plain.returncode == 0, plain.stderr
    assert "0 sprint(s)" in plain.stdout
    assert json.loads(as_json.stdout) == []


def test_sprint_list_shows_every_sprint_without_needing_a_run(tmp_path):
    project_root, _run_id = _start_sprint_run(tmp_path, config=KEYED_CONFIG)
    run_ccpr(project_root, "sprint", "start")

    result = run_ccpr(project_root, "sprint", "list")

    assert result.returncode == 0, result.stderr
    assert "1 sprint(s)" in result.stdout
    assert "APP Sprint 1" in result.stdout


def test_sprint_without_a_subcommand_is_a_usage_error(tmp_path):
    project_root = make_project(tmp_path)

    result = run_ccpr(project_root, "sprint")

    assert result.returncode == 2
    assert "start" in result.stderr and "list" in result.stderr


# -- sprint next-item ---------------------------------------------------------


def _add_item(project_root, title, *args):
    added = run_ccpr(
        project_root, "item", "add", "--title", title, "--type", "story", "--priority", "medium", "--json", *args
    )
    assert added.returncode == 0, added.stderr
    return json.loads(added.stdout)["fields"]["id"]


def test_sprint_next_item_names_the_next_ready_item_and_exits_zero(tmp_path):
    project_root, _run_id = _start_sprint_run(tmp_path)
    run_ccpr(project_root, "sprint", "start")
    item = _add_item(project_root, "Build me", "--state", "ready", "--sprint", "project Sprint 1")

    result = run_ccpr(project_root, "sprint", "next-item", "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["sprint"] == "project Sprint 1"
    assert payload["item"]["id"] == item and payload["item"]["title"] == "Build me"
    assert payload["remaining"] == []


def test_sprint_next_item_exits_three_and_says_why_when_nothing_is_pickable(tmp_path):
    project_root, _run_id = _start_sprint_run(tmp_path)
    run_ccpr(project_root, "sprint", "start")
    waiting = _add_item(project_root, "Not ready", "--sprint", "project Sprint 1")

    result = run_ccpr(project_root, "sprint", "next-item", "--json")

    assert result.returncode == 3, result.stderr
    payload = json.loads(result.stdout)
    assert payload["item"] is None
    assert payload["remaining"][0]["id"] == waiting and "not ready" in payload["remaining"][0]["reason"]


def test_sprint_next_item_in_text_names_the_item_or_the_reasons(tmp_path):
    project_root, _run_id = _start_sprint_run(tmp_path)
    run_ccpr(project_root, "sprint", "start")
    waiting = _add_item(project_root, "Not ready", "--sprint", "project Sprint 1")

    nothing = run_ccpr(project_root, "sprint", "next-item")
    ready = _add_item(project_root, "Go", "--state", "ready", "--sprint", "project Sprint 1")
    picked = run_ccpr(project_root, "sprint", "next-item")

    assert nothing.returncode == 3 and "nothing pickable" in nothing.stdout and waiting in nothing.stdout
    assert picked.returncode == 0 and picked.stdout.splitlines()[0].startswith(f"next: {ready}")


def test_sprint_next_item_without_a_started_sprint_is_an_error_pointing_to_sprint_start(tmp_path):
    project_root, _run_id = _start_sprint_run(tmp_path)

    result = run_ccpr(project_root, "sprint", "next-item")

    assert result.returncode == 1
    assert "sprint start" in result.stderr


def test_sprint_next_item_changes_nothing(tmp_path):
    project_root, _run_id = _start_sprint_run(tmp_path)
    run_ccpr(project_root, "sprint", "start")
    _add_item(project_root, "Go", "--state", "ready", "--sprint", "project Sprint 1")
    before = run_ccpr(project_root, "item", "list", "--json").stdout

    run_ccpr(project_root, "sprint", "next-item")

    assert run_ccpr(project_root, "item", "list", "--json").stdout == before
