"""`ccpr sprint run` against a fake `claude` binary (`CCPR_CLAUDE_BIN`): the runner
starts one session per pickable item, judges the outcome from the item, parks what
ended without a result, and finishes with a closing session.
"""

import json
import os
import re
import shlex
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from _cli_engine_test_helpers import (
    ccpr_argv,
    ccpr_data_dir,
    ccpr_env,
    copy_src_root,
    fake_installed_ccpr,
    git,
    make_project,
    run_ccpr,
    use_copy_data,
)
from ccpr.commands import context
from ccpr.engine import itemflow, sprintrun, workitems, worktrees

FAKE_CLAUDE = Path(__file__).resolve().parent / "_fake_claude.py"


def _fake_claude_bin(tmp_path):
    """The fake `claude` as an executable that runs `_fake_claude.py` under this
    test's interpreter, which has ccpr's dependencies; a `python3` on PATH may not.
    """
    wrapper = tmp_path / "fake-claude"
    wrapper.write_text(
        f'#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(str(FAKE_CLAUDE))} "$@"\n', encoding="utf-8"
    )
    wrapper.chmod(0o755)
    return wrapper


def _env(tmp_path, scenario, claude=None):
    env = dict(os.environ)
    env.update(
        CCPR_CLAUDE_BIN=str(claude or _fake_claude_bin(tmp_path)),
        FAKE_CLAUDE_LOG=str(tmp_path / "claude-calls.jsonl"),
        FAKE_CLAUDE_SCENARIO=json.dumps(scenario),
    )
    return env


def _calls(tmp_path):
    path = tmp_path / "claude-calls.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def _clean_project(tmp_path):
    """A project whose `git status` stays clean: the lock file is ignored as `ccpr init` arranges."""
    project_root = make_project(tmp_path)
    state = project_root / ".ccpr-state"
    state.mkdir()
    (state / ".gitignore").write_text("*.lock\n*.tmp\n", encoding="utf-8")
    git(project_root, "add", ".ccpr-state/.gitignore")
    git(project_root, "commit", "-q", "-m", "ignore ccpr locks")
    return project_root


def _project(tmp_path, recipe="unattended-loop"):
    project_root = _clean_project(tmp_path)
    started = run_ccpr(project_root, "runs", "start", recipe, "--json")
    assert started.returncode == 0, started.stderr
    run_id = json.loads(started.stdout)["run"]
    assert run_ccpr(project_root, "sprint", "start").returncode == 0
    return project_root, run_id


def _item(project_root, title, state="ready", priority="medium"):
    added = run_ccpr(
        project_root,
        "item",
        "add",
        "--title",
        title,
        "--type",
        "story",
        "--priority",
        priority,
        "--state",
        state,
        "--sprint",
        "project Sprint 1",
        "--json",
    )
    assert added.returncode == 0, added.stderr
    return json.loads(added.stdout)["fields"]["id"]


def _state(project_root, item_id):
    return json.loads(run_ccpr(project_root, "item", "show", item_id, "--json").stdout)["fields"]["state"]


def _run(project_root, tmp_path, scenario, *args, claude=None):
    return run_ccpr(project_root, "sprint", "run", *args, env=_env(tmp_path, scenario, claude))


def test_a_done_item_is_followed_by_the_closing_session_that_completes_the_step(tmp_path):
    project_root, run_id = _project(tmp_path)
    item = _item(project_root, "A")

    result = _run(project_root, tmp_path, {item: [["resolve"], ["merge"], ["accept"]], "final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    assert _state(project_root, item) == "done"
    assert f"{item}: done" in result.stdout and "1 done, 0 parked" in result.stdout
    assert "the step is done" in result.stdout
    calls = _calls(tmp_path)
    assert len(calls) == 2  # one session for the item, one closing session
    assert Path(calls[0]["cwd"]).resolve() == project_root.resolve()
    assert calls[0]["stdin"] == ""
    argv = calls[0]["argv"]
    assert argv[:3] == ["-p", "--permission-mode", "acceptEdits"]
    assert "--add-dir" in argv and argv[argv.index("--add-dir") + 1].endswith("project.worktrees")
    # every variadic flag is closed by the next flag, and the prompt follows `--`
    tools = argv[argv.index("--allowedTools") + 1 : argv.index("--add-dir")]
    assert "--disallowedTools" not in argv
    assert "Bash(ccpr *)" in tools
    worktree = sprintrun.item_worktree(project_root, item)
    assert f"Bash(git -C {worktree} commit *)" in tools
    sprint_worktree = worktrees.run_worktree_path(project_root, run_id)  # `<project>.worktrees/<run id>`
    assert f"Bash(git -C {sprint_worktree} merge *)" in tools
    assert f"Bash(git -C {sprint_worktree} branch -d *)" in tools
    assert f"Bash(git -C {os.path.abspath(project_root)} merge *)" not in tools
    assert not any(
        rule.startswith("Bash(git -C *") or rule.startswith("Bash(git ") and " -C " not in rule for rule in tools
    )
    assert "Bash(true)" in tools and "Bash(true *)" in tools  # the project's test command (DEFAULT_CONFIG: "true")
    assert argv[-2] == "--", "the prompt follows `--`, independent of the variadic --add-dir"
    assert f"exactly one item: {item}." in argv[-1] and run_id in argv[-1] and "build.md" in argv[-1]
    assert "nothing pickable" in calls[1]["argv"][-1]


def test_a_run_that_started_its_sprint_in_the_main_checkout_gets_the_sprint_rules_on_the_project_root(tmp_path):
    from _engine_test_helpers import FILES_WORK_ITEMS_CONFIG
    from _legacy_sprint import start_legacy_sprint

    project_root = _clean_project(tmp_path)
    run_id = json.loads(run_ccpr(project_root, "runs", "start", "unattended-loop", "--json").stdout)["run"]
    start_legacy_sprint(None, project_root, run_id, work_items_config=FILES_WORK_ITEMS_CONFIG)
    item = _item(project_root, "A")

    _run(project_root, tmp_path, {item: [["resolve"], ["merge"], ["accept"]], "final": [["step-done"]]})

    argv = _calls(tmp_path)[0]["argv"]
    root = os.path.abspath(project_root)
    assert f"Bash(git -C {root} merge *)" in argv and f"Bash(git -C {root} branch -d *)" in argv
    assert not any(str(worktrees.run_worktree_path(project_root, run_id)) in arg for arg in argv[:-1])


def test_an_item_session_gets_the_rules_of_its_worktree_and_the_closing_session_those_of_the_project_root_only(
    tmp_path,
):
    project_root, _run_id = _project(tmp_path)
    item = _item(project_root, "A")

    _run(project_root, tmp_path, {item: [["resolve"], ["merge"], ["accept"]], "final": [["step-done"]]})

    item_argv, closing_argv = (call["argv"] for call in _calls(tmp_path))
    worktree = sprintrun.item_worktree(project_root, item)
    root = os.path.abspath(project_root)
    assert f"Bash(git -C {worktree} status)" in item_argv
    assert f"Bash(git -C {root} worktree remove *)" in item_argv
    assert not any(worktree in arg for arg in closing_argv[:-1])
    assert f"Bash(git -C {root} status)" in closing_argv
    assert not any(
        " merge" in arg or " commit" in arg or " add" in arg for arg in closing_argv if arg.startswith("Bash(git")
    )
    assert "Bash(cd)" in item_argv and "Bash(cd)" not in closing_argv
    assert "Bash(true)" not in closing_argv


def test_the_prompts_name_the_exact_paths_and_the_git_c_form(tmp_path):
    project_root, _run_id = _project(tmp_path)
    item = _item(project_root, "A")

    _run(project_root, tmp_path, {item: [["resolve"], ["merge"], ["accept"]], "final": [["step-done"]]})

    item_prompt, closing_prompt = (call["argv"][-1] for call in _calls(tmp_path))
    root = os.path.abspath(project_root)
    assert (
        f"The project root is {root} and the worktree of the item is {sprintrun.item_worktree(project_root, item)}; "
        "every git command runs as `git -C <that path> ...`, the project root for the main checkout and the "
        "worktree for the item's code." in item_prompt
    )
    assert (
        f"The project root is {root}; the only git commands allowed are `git -C {root} status`, `log` and `diff`."
        in closing_prompt
    )
    assert "worktree" not in closing_prompt


def test_each_session_is_bound_to_the_run_through_the_existing_session_binding(tmp_path):
    project_root, run_id = _project(tmp_path)
    item = _item(project_root, "A")

    _run(project_root, tmp_path, {item: [["resolve"], ["merge"], ["accept"]], "final": [["step-done"]]})

    argv = _calls(tmp_path)[0]["argv"]
    session_id = argv[argv.index("--session-id") + 1]
    binding = project_root / ".git" / "ccpr" / "sessions" / session_id
    assert binding.read_text(encoding="utf-8").strip() == run_id


def test_an_item_that_ended_open_with_a_new_question_is_parked_and_the_next_one_is_built(tmp_path):
    project_root, _run_id = _project(tmp_path)
    first = _item(project_root, "A", priority="high")
    second = _item(project_root, "B")

    result = _run(
        project_root,
        tmp_path,
        {first: [["ask", "Which table?"]], second: [["resolve"], ["merge"], ["accept"]], "final": [["step-done"]]},
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert _state(project_root, first) == "open" and _state(project_root, second) == "done"
    assert f"parked {first}: - " in result.stdout and "Which table?" in result.stdout


@pytest.mark.parametrize("action,expected", [([], "exit 0, state ready"), ([["exit", 3]], "exit 3, state ready")])
def test_a_session_without_a_result_is_parked_by_the_runner_with_its_log(tmp_path, action, expected):
    project_root, run_id = _project(tmp_path)
    item = _item(project_root, "A")

    result = _run(project_root, tmp_path, {item: action, "final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    assert _state(project_root, item) == "open"
    body = json.loads(run_ccpr(project_root, "item", "show", item, "--json").stdout)["body"]
    assert f"session ended without result ({expected}); branch item/{item} does not exist; log: " in body
    log_dir = project_root / ".git" / "ccpr" / "runner" / run_id
    assert [p.name for p in log_dir.glob(f"*-{item}.log")]
    assert f"log: ccpr/runner/{run_id}/" in body and str(tmp_path) not in body, "no local path into a shared tracker"


def _parked_body(project_root, tmp_path, item, steps):
    result = _run(project_root, tmp_path, {item: steps, "final": [["step-done"]]})
    assert result.returncode == 0, result.stdout + result.stderr
    body = json.loads(run_ccpr(project_root, "item", "show", item, "--json").stdout)["body"]
    return body, result.stdout


def test_the_park_reason_names_the_log_but_carries_no_part_of_the_session_output(tmp_path):
    project_root, run_id = _project(tmp_path)
    item = _item(project_root, "A")
    leaked = [
        "https://user:hunter2@tracker.example.internal:8443/path",
        "tracker.example.internal:8443",
        "192.0.2.10",
        "2001:db8::1",
        "Authorization: Bearer abc123secret",
        "token=s3cr3tvalue",
    ]

    body, stdout = _parked_body(project_root, tmp_path, item, [["say", "failed against " + " and ".join(leaked)]])

    for text in (body, stdout):
        for part in leaked + ["hunter2", "abc123secret", "s3cr3tvalue", "failed against", "last output"]:
            assert part not in text
    assert f"session ended without result (exit 0, state ready); branch item/{item} does not exist; log: " in body
    assert f"log: ccpr/runner/{run_id}/" in body


def test_a_session_that_outlives_the_timeout_is_killed_and_the_item_parked(tmp_path):
    project_root, _run_id = _project(tmp_path)
    item = _item(project_root, "A")

    result = _run(project_root, tmp_path, {item: [["sleep", 30]], "final": [["step-done"]]}, "--timeout", "3")

    assert result.returncode == 0, result.stdout + result.stderr
    assert (
        "exit timeout, state ready" in json.loads(run_ccpr(project_root, "item", "show", item, "--json").stdout)["body"]
    )


def test_the_runner_fails_when_the_closing_session_does_not_finish_the_step(tmp_path):
    project_root, _run_id = _project(tmp_path)

    result = _run(project_root, tmp_path, {"final": []})

    assert result.returncode == 1
    assert "is not done after the closing session" in result.stdout


def test_the_runner_refuses_a_run_whose_current_step_is_not_unattended(tmp_path):
    project_root, _run_id = _project(tmp_path, recipe="sprint-loop")

    result = _run(project_root, tmp_path, {})

    assert result.returncode == 1
    assert "unattended" in result.stderr and "implement" in result.stderr
    assert _calls(tmp_path) == []


def test_the_runner_refuses_a_dirty_main_checkout(tmp_path):
    project_root, _run_id = _project(tmp_path)
    _item(project_root, "A")
    (project_root / "stray.txt").write_text("x", encoding="utf-8")

    result = _run(project_root, tmp_path, {})

    assert result.returncode == 1 and "uncommitted changes" in result.stderr
    assert _calls(tmp_path) == []


def test_the_runner_refuses_on_an_item_branch(tmp_path):
    project_root, _run_id = _project(tmp_path)
    git(project_root, "checkout", "-q", "-b", "item/x")

    result = _run(project_root, tmp_path, {})

    assert result.returncode == 1 and "item/x" in result.stderr
    assert _calls(tmp_path) == []


def test_the_runner_needs_the_claude_binary(tmp_path):
    project_root, _run_id = _project(tmp_path)

    result = _run(project_root, tmp_path, {}, claude=tmp_path / "no-such-claude")

    assert result.returncode == 1 and "claude" in result.stderr


def test_the_runner_needs_a_started_sprint(tmp_path):
    project_root = _clean_project(tmp_path)
    assert run_ccpr(project_root, "runs", "start", "unattended-loop").returncode == 0

    result = _run(project_root, tmp_path, {})

    assert result.returncode == 1 and "sprint start" in result.stderr


def test_the_same_item_picked_twice_in_a_row_stops_the_runner(tmp_path, monkeypatch):
    # Parking changes the state, so this only happens if the park did not take effect
    # (simulated here); the guard must stop the loop instead of spinning.
    project_root, run_id = _project(tmp_path)
    item = _item(project_root, "A")
    ctx = context.build_context(data_root=ccpr_data_dir(project_root), project=str(project_root))
    provider = workitems.get_provider(ctx.project_root, ctx.config.work_items)
    monkeypatch.setattr(itemflow, "ask", lambda *a, **k: None)

    result = sprintrun.run_sprint(
        ctx.resolution,
        project_root,
        run_id,
        lambda: provider,
        claude_bin="claude",
        timeout=5,
        say=lambda line: None,
        run_session=lambda argv, cwd, log, timeout, on_start=None: 0,
    )

    assert result.stopped is not None and "loop guard" in result.stopped and item in result.stopped
    assert result.parked == [(item, result.parked[0][1])]
    assert not result.step_done


def test_a_failing_park_stops_the_runner_with_an_error(tmp_path, monkeypatch):
    project_root, run_id = _project(tmp_path)
    item = _item(project_root, "A")
    ctx = context.build_context(data_root=ccpr_data_dir(project_root), project=str(project_root))
    provider = workitems.get_provider(ctx.project_root, ctx.config.work_items)

    def failing_ask(*args, **kwargs):
        raise workitems.WorkItemValidationError("tracker refused")

    monkeypatch.setattr(itemflow, "ask", failing_ask)

    result = sprintrun.run_sprint(
        ctx.resolution,
        project_root,
        run_id,
        lambda: provider,
        claude_bin="claude",
        timeout=5,
        say=lambda line: None,
        run_session=lambda argv, cwd, log, timeout, on_start=None: 0,
    )

    assert result.stopped == f"could not park {item}: tracker refused"
    assert not result.ok


def test_ctrl_c_stops_cleanly_after_the_child_was_dealt_with(tmp_path):
    project_root, run_id = _project(tmp_path)
    _item(project_root, "A")
    ctx = context.build_context(data_root=ccpr_data_dir(project_root), project=str(project_root))
    provider = workitems.get_provider(ctx.project_root, ctx.config.work_items)

    def interrupted(argv, cwd, log, timeout, on_start=None):
        raise KeyboardInterrupt

    result = sprintrun.run_sprint(
        ctx.resolution,
        project_root,
        run_id,
        lambda: provider,
        claude_bin="claude",
        timeout=5,
        say=lambda line: None,
        run_session=interrupted,
    )

    assert result.stopped == "interrupted" and not result.ok


# -- what the runner does not trust ---------------------------------------------


def _git_output(project_root, *args):
    return git(project_root, *args).strip()


def test_a_session_that_leaves_the_checkout_on_an_item_branch_stops_the_runner_without_parking(tmp_path):
    project_root, _run_id = _project(tmp_path)
    item = _item(project_root, "A", priority="high")
    _item(project_root, "B")

    result = _run(project_root, tmp_path, {item: [["checkout-item"]]})

    assert result.returncode == 1
    assert "item/" in result.stdout and "log:" in result.stdout
    assert _state(project_root, item) == "ready"  # nothing was written to the item
    assert len(_calls(tmp_path)) == 1


@pytest.mark.parametrize("action,expected", [("checkout-other", "'other'"), ("dirty", "uncommitted changes")])
def test_a_session_that_leaves_another_branch_or_a_dirty_checkout_stops_the_runner(tmp_path, action, expected):
    project_root, _run_id = _project(tmp_path)
    item = _item(project_root, "A")

    result = _run(project_root, tmp_path, {item: [[action]]})

    assert result.returncode == 1 and expected in result.stdout
    assert _state(project_root, item) == "ready"
    assert len(_calls(tmp_path)) == 1


def test_agent_memory_written_by_a_session_neither_dirties_the_checkout_nor_counts_as_a_protected_change(tmp_path):
    project_root, _run_id = _project(tmp_path)
    first = _item(project_root, "A", priority="high")
    second = _item(project_root, "B")

    result = _run(
        project_root,
        tmp_path,
        {first: [["memory"]], second: [["memory-commit"]], "final": [["step-done"]]},
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "stopped" not in result.stdout


def test_a_dirty_claude_settings_file_still_stops_the_runner(tmp_path):
    project_root, _run_id = _project(tmp_path)
    item = _item(project_root, "A")

    result = _run(project_root, tmp_path, {item: [["dirty-settings"]]})

    assert result.returncode == 1 and "uncommitted changes" in result.stdout


def test_a_wont_do_outcome_and_a_left_sprint_are_recorded_not_parked(tmp_path):
    project_root, _run_id = _project(tmp_path)
    dropped = _item(project_root, "A", priority="high")
    moved = _item(project_root, "B")

    result = _run(
        project_root,
        tmp_path,
        {dropped: [["wont-do"]], moved: [["leave-sprint"]], "final": [["step-done"]]},
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert f"ended  {dropped}: closed by session: wont-do" in result.stdout
    assert f"ended  {moved}: left the sprint" in result.stdout
    assert _state(project_root, dropped) == "wont-do"
    assert "0 done, 0 parked" in result.stdout


def test_done_without_a_merged_branch_stops_the_runner(tmp_path):
    project_root, _run_id = _project(tmp_path)
    item = _item(project_root, "A")

    result = _run(project_root, tmp_path, {item: [["set-done"]], "final": [["step-done"]]})

    assert result.returncode == 1
    assert "not merged" in result.stdout and "human must look" in result.stdout
    assert len(_calls(tmp_path)) == 1  # no closing session after that


def test_done_is_trusted_when_the_branch_was_deleted_after_a_merge_commit_naming_the_item(tmp_path):
    project_root, _run_id = _project(tmp_path)
    item = _item(project_root, "A")

    result = _run(project_root, tmp_path, {item: [["resolve"], ["merge-delete"], ["accept"]], "final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    assert _state(project_root, item) == "done"


def test_a_session_commit_that_touches_a_protected_path_stops_the_runner(tmp_path):
    project_root, _run_id = _project(tmp_path)
    item = _item(project_root, "A")

    result = _run(project_root, tmp_path, {item: [["protected-commit"]]})

    assert result.returncode == 1
    assert "protected paths (ccpr.config.yml)" in result.stdout


def test_a_session_commit_that_adds_a_rule_does_not_stop_the_runner(tmp_path):
    project_root, _run_id = _project(tmp_path)
    item = _item(project_root, "A")

    result = _run(project_root, tmp_path, {item: [["rule-commit"]]})

    assert "protected paths" not in result.stdout


def test_a_grandchild_that_ignores_sigterm_does_not_outlive_the_killed_session(tmp_path):
    project_root, _run_id = _project(tmp_path)
    item = _item(project_root, "A")
    pidfile = tmp_path / "orphan.pid"

    result = _run(
        project_root,
        tmp_path,
        {item: [["spawn-orphan", str(pidfile)], ["sleep", 60]], "final": [["step-done"]]},
        "--timeout",
        "3",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    pid = int(pidfile.read_text())
    for _ in range(40):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        os.kill(pid, 9)
        pytest.fail("the grandchild survived the kill of its session")


def test_the_closing_session_completes_the_step_even_when_no_item_was_ever_pickable(tmp_path):
    project_root, _run_id = _project(tmp_path)

    result = _run(project_root, tmp_path, {"final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    assert "0 done, 0 parked" in result.stdout and "the step is done" in result.stdout
    assert len(_calls(tmp_path)) == 1


def test_a_run_whose_step_is_already_done_starts_no_session(tmp_path):
    project_root, _run_id = _project(tmp_path)
    assert run_ccpr(project_root, "step", "done", "build").returncode == 0

    # the step is done, so the current step is no longer an unattended one
    result = _run(project_root, tmp_path, {})

    assert result.returncode == 1 and "unattended" in result.stderr
    assert _calls(tmp_path) == []


def test_sigterm_ends_the_runner_like_ctrl_c_with_a_summary_and_exit_130(tmp_path):
    project_root, _run_id = _project(tmp_path)
    item = _item(project_root, "A")
    process = subprocess.Popen(
        ccpr_argv("sprint", "run"),
        cwd=project_root,
        env=ccpr_env(copy_src_root(project_root), _env(tmp_path, {item: [["sleep", 60]]})),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    for _ in range(100):  # wait until the session has started
        if _calls(tmp_path):
            break
        time.sleep(0.1)
    process.send_signal(signal.SIGTERM)
    out, _err = process.communicate(timeout=30)

    assert process.returncode == 130
    assert "stopped: interrupted" in out


class _ListingCachingProvider:
    """Wraps a provider like the tracker one behaves: `list_items` is cached for the
    life of the instance (dropped only by the instance's own writes); `get_item` is live.
    """

    def __init__(self, inner):
        self._inner = inner
        self._listing = None

    def list_items(self, **filters):
        if self._listing is None:
            self._listing = self._inner.list_items()
        return [i for i in self._listing if all(getattr(i.fields, k) == v for k, v in filters.items() if v is not None)]

    def __getattr__(self, name):
        return getattr(self._inner, name)


def test_the_runner_reads_the_sprint_afresh_so_a_cached_listing_cannot_make_it_pick_a_done_item_again(tmp_path):
    project_root, run_id = _project(tmp_path)
    item = _item(project_root, "A")
    ctx = context.build_context(data_root=ccpr_data_dir(project_root), project=str(project_root))
    out_of_band = workitems.get_provider(ctx.project_root, ctx.config.work_items)

    def session_that_builds_and_accepts(argv, cwd, log, timeout, on_start=None):
        for step in (
            ["checkout", "-q", "-b", f"item/{item}"],
            ["commit", "-q", "--allow-empty", "-m", "feat: work"],
            ["checkout", "-q", "-"],
            ["merge", "-q", "--no-ff", "-m", f"feat: A ({item})", f"item/{item}"],
        ):
            git(worktrees.run_worktree_path(project_root, run_id), *step)  # items are merged in the sprint worktree
        out_of_band.update_item(item, state="done")
        return 0

    created = []

    def make_provider():
        created.append(_ListingCachingProvider(workitems.get_provider(ctx.project_root, ctx.config.work_items)))
        return created[-1]

    result = sprintrun.run_sprint(
        ctx.resolution,
        project_root,
        run_id,
        make_provider,
        claude_bin="claude",
        timeout=5,
        say=lambda line: None,
        run_session=session_that_builds_and_accepts,
    )

    assert result.done == [item]
    assert "loop guard" not in (result.stopped or "")
    assert len(created) >= 2  # a fresh provider for each read, not one for the whole run


def test_a_park_text_says_whether_the_items_branch_is_merged(tmp_path):
    project_root, _run_id = _project(tmp_path)
    merged = _item(project_root, "A", priority="high")
    unmerged = _item(project_root, "B")

    result = _run(project_root, tmp_path, {merged: [["merge"]], unmerged: [], "final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    body = json.loads(run_ccpr(project_root, "item", "show", merged, "--json").stdout)["body"]
    assert f"branch item/{merged} is merged into " in body


def _wait_until_gone(pid):
    for _ in range(40):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.1)
    os.kill(pid, 9)
    return False


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGHUP])
def test_a_signalled_runner_takes_the_whole_session_with_it(tmp_path, sig):
    project_root, _run_id = _project(tmp_path)
    item = _item(project_root, "A")
    pidfile = tmp_path / "orphan.pid"
    scenario = {item: [["spawn-orphan", str(pidfile)], ["sleep", 60]]}
    process = subprocess.Popen(
        ccpr_argv("sprint", "run"),
        cwd=project_root,
        env=ccpr_env(copy_src_root(project_root), _env(tmp_path, scenario)),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    for _ in range(100):  # wait until the session has started its grandchild
        if pidfile.exists() and pidfile.read_text().strip():
            break
        time.sleep(0.1)
    process.send_signal(sig)
    process.communicate(timeout=30)

    assert pidfile.exists() and pidfile.read_text().strip(), "the session never started its grandchild (no pidfile)"
    assert _wait_until_gone(int(pidfile.read_text())), "the grandchild survived the signalled runner"


def _marker_path(project_root, run_id):
    return project_root / ".git" / "ccpr" / "runner" / run_id / "session.json"


def _start_runner(project_root, tmp_path, scenario):
    return subprocess.Popen(
        ccpr_argv("sprint", "run"),
        cwd=project_root,
        env=ccpr_env(copy_src_root(project_root), _env(tmp_path, scenario)),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _wait_for(path):
    for _ in range(100):
        if path.exists():
            return
        time.sleep(0.1)
    pytest.fail(f"{path.name} never appeared")


def test_a_running_session_leaves_a_marker_naming_its_group_item_and_starting_head(tmp_path):
    project_root, run_id = _project(tmp_path)
    item = _item(project_root, "A")
    head = _git_output(project_root, "rev-parse", "HEAD")
    process = _start_runner(project_root, tmp_path, {item: [["sleep", 60]]})
    try:
        marker = _marker_path(project_root, run_id)
        _wait_for(marker)
        fields = json.loads(marker.read_text(encoding="utf-8"))
    finally:
        process.send_signal(signal.SIGTERM)
        process.communicate(timeout=30)

    assert fields["item"] == item and fields["head_before"] == head
    assert fields["pid"] == fields["pgid"] and isinstance(fields["pid"], int)


def test_a_new_marker_records_the_branch_the_runner_started_on(tmp_path):
    project_root, run_id = _project(tmp_path)
    item = _item(project_root, "A")
    start_branch = _git_output(project_root, "branch", "--show-current")
    process = _start_runner(project_root, tmp_path, {item: [["sleep", 60]]})
    try:
        marker = _marker_path(project_root, run_id)
        _wait_for(marker)
        fields = json.loads(marker.read_text(encoding="utf-8"))
    finally:
        process.send_signal(signal.SIGTERM)
        process.communicate(timeout=30)

    assert start_branch == "main"  # the main checkout stays on its base branch while the sprint is in its worktree
    assert fields["start_branch"] == start_branch


def test_the_marker_is_gone_after_a_session_whose_checks_ran(tmp_path):
    project_root, run_id = _project(tmp_path)
    item = _item(project_root, "A")

    result = _run(project_root, tmp_path, {item: [["resolve"], ["merge"], ["accept"]], "final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    assert not _marker_path(project_root, run_id).exists()


def test_the_marker_is_gone_when_the_checks_stopped_the_run(tmp_path):
    project_root, run_id = _project(tmp_path)
    item = _item(project_root, "A")

    result = _run(project_root, tmp_path, {item: [["protected-commit"]]})

    assert result.returncode == 1 and "protected paths" in result.stdout
    assert not _marker_path(project_root, run_id).exists()


def test_the_closing_session_leaves_a_marker_too(tmp_path):
    project_root, run_id = _project(tmp_path)
    process = _start_runner(project_root, tmp_path, {"final": [["sleep", 60]]})
    try:
        marker = _marker_path(project_root, run_id)
        _wait_for(marker)
        fields = json.loads(marker.read_text(encoding="utf-8"))
    finally:
        process.send_signal(signal.SIGTERM)
        process.communicate(timeout=30)

    assert fields["item"] == "final"


def test_the_marker_stays_when_the_runner_is_interrupted_because_its_checks_did_not_run(tmp_path):
    project_root, run_id = _project(tmp_path)
    item = _item(project_root, "A")
    process = _start_runner(project_root, tmp_path, {item: [["sleep", 60]]})
    marker = _marker_path(project_root, run_id)
    try:
        _wait_for(marker)
    finally:
        process.send_signal(signal.SIGTERM)
        process.communicate(timeout=30)

    assert process.returncode == 130
    assert marker.exists()


def _write_marker(project_root, run_id, pid, item, head_before=None, **extra):
    """A marker in the shape of the previous version; `extra` adds fields of the newer one. A sprint in its
    worktree gets that worktree's head as `sprint_head_before`, which its marker always has.
    """
    head_before = head_before or _git_output(project_root, "rev-parse", "HEAD")
    sprint_worktree = worktrees.run_worktree_path(project_root, run_id)
    if sprint_worktree.is_dir():
        extra = {"sprint_head_before": _git_output(sprint_worktree, "rev-parse", "HEAD"), **extra}
    marker = _marker_path(project_root, run_id)
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(
        json.dumps({"pid": pid, "pgid": pid, "item": item, "head_before": head_before, **extra}), encoding="utf-8"
    )
    return marker


def _dead_group_pid():
    """A process group id that no longer exists: a short-lived session leader, reaped."""
    child = subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=True)
    child.wait()
    return child.pid


def test_a_start_is_refused_while_a_session_of_the_run_is_still_alive(tmp_path):
    project_root, run_id = _project(tmp_path)
    item = _item(project_root, "A")
    leader = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], start_new_session=True)
    try:
        marker = _write_marker(project_root, run_id, leader.pid, item)

        result = _run(project_root, tmp_path, {item: [["resolve"], ["merge"], ["accept"]], "final": [["step-done"]]})
    finally:
        os.killpg(leader.pid, signal.SIGKILL)
        leader.wait()

    assert result.returncode == 1
    assert f"pid {leader.pid}" in result.stderr and item in result.stderr
    assert "still running" in result.stderr
    assert _calls(tmp_path) == []
    assert marker.exists()


def test_a_marker_of_a_dead_session_with_clean_commits_is_rechecked_removed_and_the_run_goes_on(tmp_path):
    project_root, run_id = _project(tmp_path)
    item = _item(project_root, "A")
    marker = _write_marker(project_root, run_id, _dead_group_pid(), item)
    head = _git_output(project_root, "rev-parse", "HEAD")

    result = _run(project_root, tmp_path, {item: [["resolve"], ["merge"], ["accept"]], "final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    assert f"a previous session ended uncleanly; re-checked {head[:7]}..HEAD: clean" in result.stdout
    assert not marker.exists() and _state(project_root, item) == "done"


def test_a_marker_without_start_branch_is_accepted_and_takes_the_current_branch_as_start_branch(tmp_path):
    project_root, run_id = _project(tmp_path)
    item = _item(project_root, "A")
    marker = _write_marker(project_root, run_id, _dead_group_pid(), item)
    assert "start_branch" not in json.loads(marker.read_text(encoding="utf-8"))

    result = _run(project_root, tmp_path, {item: [["resolve"], ["merge"], ["accept"]], "final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    assert not marker.exists()


def test_a_marker_whose_start_branch_is_the_current_branch_is_rechecked_and_removed(tmp_path):
    project_root, run_id = _project(tmp_path)
    item = _item(project_root, "A")
    start_branch = _git_output(project_root, "branch", "--show-current")
    marker = _write_marker(project_root, run_id, _dead_group_pid(), item, start_branch=start_branch)

    result = _run(project_root, tmp_path, {item: [["resolve"], ["merge"], ["accept"]], "final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    assert not marker.exists()


def test_a_marker_whose_start_branch_differs_from_the_current_branch_refuses_the_start_naming_both(tmp_path):
    project_root, run_id = _project(tmp_path)
    item = _item(project_root, "A")
    marker = _write_marker(project_root, run_id, _dead_group_pid(), item, start_branch="sprint/elsewhere")
    current = _git_output(project_root, "branch", "--show-current")

    result = _run(project_root, tmp_path, {item: [["resolve"], ["merge"], ["accept"]], "final": [["step-done"]]})

    assert result.returncode == 1
    assert f"the main checkout is on {current!r}, the runner started on 'sprint/elsewhere'" in result.stderr
    assert str(marker.name) in result.stderr
    assert marker.exists() and _calls(tmp_path) == []


def test_a_protected_commit_made_after_the_marker_head_refuses_the_start_and_keeps_the_marker(tmp_path):
    project_root, run_id = _project(tmp_path)
    item = _item(project_root, "A")
    marker = _write_marker(project_root, run_id, _dead_group_pid(), item)
    with (project_root / "ccpr.config.yml").open("a", encoding="utf-8") as config:
        config.write("# changed by an orphan\n")
    git(project_root, "add", "ccpr.config.yml")
    git(project_root, "commit", "-q", "-m", "feat: sneaky")

    result = _run(project_root, tmp_path, {item: [["resolve"], ["merge"], ["accept"]], "final": [["step-done"]]})

    assert result.returncode == 1
    assert "protected paths (ccpr.config.yml)" in result.stderr and str(marker.name) in result.stderr
    assert marker.exists() and _calls(tmp_path) == []


def test_an_item_marker_whose_item_reads_done_without_a_merge_refuses_the_start(tmp_path):
    project_root, run_id = _project(tmp_path)
    item = _item(project_root, "A")
    marker = _write_marker(project_root, run_id, _dead_group_pid(), item)
    assert run_ccpr(project_root, "item", "set", item, "--state", "done").returncode == 0

    result = _run(project_root, tmp_path, {"final": [["step-done"]]})

    assert result.returncode == 1
    assert f"{item} is done but item/{item} is not merged" in result.stderr
    assert marker.exists() and _calls(tmp_path) == []


def test_a_marker_whose_item_left_the_sprint_and_reads_done_without_a_merge_does_not_refuse_the_start(tmp_path):
    project_root, run_id = _project(tmp_path)
    item = _item(project_root, "A")
    marker = _write_marker(project_root, run_id, _dead_group_pid(), item)
    moved = run_ccpr(project_root, "item", "set", item, "--state", "done", "--clear-sprint")
    assert moved.returncode == 0, moved.stderr

    result = _run(project_root, tmp_path, {"final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    assert not marker.exists()


def test_a_marker_naming_an_item_the_provider_cannot_read_refuses_the_start_and_keeps_the_marker(tmp_path):
    project_root, run_id = _project(tmp_path)
    marker = _write_marker(project_root, run_id, _dead_group_pid(), "NOPE-999")

    result = _run(project_root, tmp_path, {"final": [["step-done"]]})

    assert result.returncode == 1
    assert "item NOPE-999 could not be read" in result.stderr and f"marker: {marker}" in result.stderr
    assert "Traceback" not in result.stderr
    assert marker.exists() and _calls(tmp_path) == []


@pytest.mark.parametrize(
    "content",
    [
        "{not json",
        "[]",
        json.dumps({"pid": 1, "pgid": 1, "item": "x"}),
        json.dumps({"pid": "1", "pgid": 1, "item": "x", "head_before": "abc"}),
        json.dumps({"pid": 1, "pgid": 0, "item": "x", "head_before": "abc"}),
        json.dumps({"pid": 1, "pgid": 1, "item": 7, "head_before": "abc"}),
        json.dumps({"pid": True, "pgid": True, "item": "x", "head_before": "abc"}),
        json.dumps({"pid": 1, "pgid": 1, "item": "x", "head_before": "abc", "start_branch": 7}),
        json.dumps({"pid": 1, "pgid": 1, "item": "x", "head_before": "abc", "start_branch": ""}),
    ],
)
def test_a_malformed_marker_refuses_the_start_naming_the_file(tmp_path, content):
    project_root, run_id = _project(tmp_path)
    item = _item(project_root, "A")
    marker = _marker_path(project_root, run_id)
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(content, encoding="utf-8")

    result = _run(project_root, tmp_path, {item: [], "final": [["step-done"]]})

    assert result.returncode == 1
    assert f"session marker {marker} is unreadable or malformed" in result.stderr
    assert "Traceback" not in result.stderr
    assert marker.exists() and _calls(tmp_path) == []


def test_an_unreadable_marker_refuses_the_start_naming_the_file(tmp_path):
    project_root, run_id = _project(tmp_path)
    marker = _marker_path(project_root, run_id)
    marker.mkdir(parents=True)  # a directory where the file should be

    result = _run(project_root, tmp_path, {"final": [["step-done"]]})

    assert result.returncode == 1
    assert f"session marker {marker} is unreadable or malformed" in result.stderr
    assert "Traceback" not in result.stderr
    assert _calls(tmp_path) == []


def test_the_summary_names_the_item_whose_session_was_interrupted(tmp_path):
    project_root, _run_id = _project(tmp_path)
    item = _item(project_root, "A")
    process = subprocess.Popen(
        ccpr_argv("sprint", "run"),
        cwd=project_root,
        env=ccpr_env(copy_src_root(project_root), _env(tmp_path, {item: [["sleep", 60]]})),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    for _ in range(100):
        if _calls(tmp_path):
            break
        time.sleep(0.1)
    process.send_signal(signal.SIGTERM)
    out, _err = process.communicate(timeout=30)

    assert f"interrupted while working on {item}" in out


def test_a_step_a_session_marked_done_while_items_are_still_pickable_stops_the_runner(tmp_path):
    project_root, _run_id = _project(tmp_path)
    first = _item(project_root, "A", priority="high")
    _item(project_root, "B")

    result = _run(project_root, tmp_path, {first: [["resolve"], ["merge"], ["accept"], ["step-done"]]})

    assert result.returncode == 1
    assert "was marked done by a session while" in result.stdout


def test_the_runner_refuses_up_front_when_the_tracker_cannot_set_resolved(tmp_path):
    project_root, run_id = _project(tmp_path)
    ctx = context.build_context(data_root=ccpr_data_dir(project_root), project=str(project_root))

    class _NoResolved:
        def check_states_settable(self, states):
            raise workitems.WorkItemValidationError("state_map has no entry for resolved")

    with pytest.raises(workitems.WorkItemValidationError, match="resolved"):
        sprintrun.run_sprint(
            ctx.resolution,
            project_root,
            run_id,
            _NoResolved,
            claude_bin="claude",
            timeout=5,
            say=lambda line: None,
            run_session=lambda *a, **k: pytest.fail("no session may start"),
        )


def test_a_fresh_branch_without_commits_of_its_own_is_not_called_merged(tmp_path):
    project_root, _run_id = _project(tmp_path)
    item = _item(project_root, "A")

    parked = _run(project_root, tmp_path, {item: [["empty-branch"]], "final": [["step-done"]]})

    assert parked.returncode == 0, parked.stdout + parked.stderr
    body = json.loads(run_ccpr(project_root, "item", "show", item, "--json").stdout)["body"]
    assert f"branch item/{item} exists with no commits of its own" in body
    assert "is merged" not in body


def test_a_tag_named_like_an_unmerged_item_branch_does_not_make_the_park_text_call_it_merged(tmp_path):
    project_root, _run_id = _project(tmp_path)
    item = _item(project_root, "A")

    parked = _run(project_root, tmp_path, {item: [["tagged-unmerged-branch"]], "final": [["step-done"]]})

    assert parked.returncode == 0, parked.stdout + parked.stderr
    body = json.loads(run_ccpr(project_root, "item", "show", item, "--json").stdout)["body"]
    assert f"branch item/{item} is not merged" in body


def test_done_with_only_an_empty_branch_is_not_trusted(tmp_path):
    project_root, _run_id = _project(tmp_path)
    item = _item(project_root, "A")

    result = _run(project_root, tmp_path, {item: [["empty-branch"], ["set-done"]]})

    assert result.returncode == 1 and "not merged" in result.stdout


def test_a_branch_deleted_after_its_merge_is_reported_as_merged_and_deleted(tmp_path):
    project_root, _run_id = _project(tmp_path)
    item = _item(project_root, "A")

    result = _run(project_root, tmp_path, {item: [["merge-delete"]], "final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    body = json.loads(run_ccpr(project_root, "item", "show", item, "--json").stdout)["body"]
    assert f"branch item/{item} was merged into " in body and "and deleted" in body


def _read_rule_directories(argv):
    return [
        Path(arg[len("Read(/") : -len("/**)")]) for arg in argv if arg.startswith("Read(//") and arg.endswith("/**)")
    ]


def _assert_each_session_may_read_its_step_document(tmp_path):
    calls = _calls(tmp_path)
    assert len(calls) == 2  # the item session and the closing session
    for call in calls:
        argv = call["argv"]
        document = Path(re.search(r"step file (\S+)", argv[-1]).group(1))
        assert document.is_absolute() and document.name == "build.md"
        read_dirs = _read_rule_directories(argv)
        assert any(document.is_relative_to(directory) for directory in read_dirs), (document, read_dirs)
        assert any(document.resolve().is_relative_to(directory) for directory in read_dirs), (document, read_dirs)
        assert argv.count("--add-dir") == 1
        assert argv[argv.index("--add-dir") + 1].endswith("project.worktrees")


def test_each_session_may_read_the_step_document_it_is_told_to_follow(tmp_path):
    project_root, _run_id = _project(tmp_path)
    item = _item(project_root, "A")
    data_dir = ccpr_data_dir(project_root).resolve()
    assert not data_dir.is_relative_to(project_root.resolve())  # the installed-package situation

    result = _run(project_root, tmp_path, {item: [["resolve"], ["merge"], ["accept"]], "final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    _assert_each_session_may_read_its_step_document(tmp_path)


def test_each_session_may_read_the_step_document_when_the_data_root_is_reached_through_a_symlink(tmp_path):
    project_root, _run_id = _project(tmp_path)
    item = _item(project_root, "A")
    ccpr_copy = tmp_path / "ccpr"
    ccpr_copy.rename(tmp_path / "ccpr-real")
    ccpr_copy.symlink_to(tmp_path / "ccpr-real")

    result = _run(project_root, tmp_path, {item: [["resolve"], ["merge"], ["accept"]], "final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    prompt = _calls(tmp_path)[0]["argv"][-1]
    assert f"{tmp_path}/ccpr/src/ccpr/data/" in prompt  # the prompt keeps the link path
    _assert_each_session_may_read_its_step_document(tmp_path)


# -- which run `ccpr sprint run` takes when several are open ----------------


def _unbound_env(tmp_path, scenario, session_id=None):
    """`_env()` without an inherited `CCPR_SESSION_ID`; `session_id` sets one."""
    env = _env(tmp_path, scenario)
    env.pop("CCPR_SESSION_ID", None)
    if session_id is not None:
        env["CCPR_SESSION_ID"] = session_id
    return env


def _start_run(project_root, recipe):
    started = run_ccpr(project_root, "runs", "start", recipe, "--json", env=_unbound_env(project_root.parent, {}))
    assert started.returncode == 0, started.stderr
    return json.loads(started.stdout)["run"]


def _start_sprint_run(project_root, recipe="unattended-loop"):
    run_id = _start_run(project_root, recipe)
    started = run_ccpr(project_root, "sprint", "start", "--run", run_id, env=_unbound_env(project_root.parent, {}))
    assert started.returncode == 0, started.stderr
    return run_id


def _sessions_dir(project_root):
    return project_root / ".git" / "ccpr" / "sessions"


def _sprint_run_among_others(tmp_path):
    """The sprint run, a run of a recipe without sprints, and one item (in the
    sprint of the first run) that the fake claude builds.
    """
    project_root = _clean_project(tmp_path)
    sprint_run = _start_sprint_run(project_root)
    sprintless_run = _start_run(project_root, "unattended-loop")
    return project_root, sprint_run, sprintless_run, _item(project_root, "A")


def _select_run(project_root, tmp_path, *args, session_id=None, scenario=None):
    env = _unbound_env(tmp_path, scenario or {}, session_id)
    return run_ccpr(project_root, "sprint", "run", *args, env=env)


def _build_scenario(item):
    return {item: [["resolve"], ["merge"], ["accept"]]}


def test_the_only_open_run_with_a_sprint_is_run_although_other_runs_are_open(tmp_path):
    project_root, sprint_run, _sprintless_run, item = _sprint_run_among_others(tmp_path)

    result = _select_run(project_root, tmp_path, scenario=_build_scenario(item))

    assert f"{item}: done" in result.stdout
    assert (project_root / ".git" / "ccpr" / "runner" / sprint_run).is_dir()


def test_two_open_runs_with_a_sprint_are_refused_naming_both_and_nothing_is_started(tmp_path):
    project_root = _clean_project(tmp_path)
    second, first = sorted([_start_sprint_run(project_root), _start_sprint_run(project_root)], reverse=True)
    _start_run(project_root, "unattended-loop")
    head = git(project_root, "rev-parse", "HEAD")

    result = _select_run(project_root, tmp_path)

    assert result.returncode == 2, result.stderr
    assert result.stderr == (
        f"ccpr sprint: error: several open runs have a sprint ({first}, {second}) -- pass --run <id> to pick one\n"
    )
    assert _calls(tmp_path) == []
    assert git(project_root, "rev-parse", "HEAD") == head and git(project_root, "status", "--porcelain") == ""


def test_open_runs_without_a_sprint_are_refused_naming_them_with_exit_1(tmp_path):
    project_root = _clean_project(tmp_path)
    second, first = sorted(
        [_start_run(project_root, "unattended-loop"), _start_run(project_root, "bugfix")], reverse=True
    )

    result = _select_run(project_root, tmp_path)

    assert result.returncode == 1, result.stderr
    assert result.stderr == (
        f"ccpr sprint: error: none of the open runs ({first}, {second}) has a sprint for this iteration -- "
        "run `ccpr sprint start` first, or pass --run <id>\n"
    )
    assert _calls(tmp_path) == []


def test_without_an_open_run_the_refusal_is_the_one_of_every_run_command(tmp_path):
    project_root = _clean_project(tmp_path)

    result = _select_run(project_root, tmp_path)

    assert result.returncode == 3, result.stderr
    assert "no open run -- start one with `runs start <recipe>`" in result.stderr
    assert _calls(tmp_path) == []


def test_without_an_open_run_a_run_file_that_does_not_load_is_named_with_exit_1(tmp_path):
    project_root = _clean_project(tmp_path)
    (project_root / ".ccpr-state" / "runs").mkdir(parents=True)
    (project_root / ".ccpr-state" / "runs" / "broken-1234.md").write_text("no front matter", encoding="utf-8")

    result = _select_run(project_root, tmp_path)

    assert result.returncode == 1, result.stderr
    assert "broken-1234.md is invalid" in result.stderr
    assert _calls(tmp_path) == []


def test_without_an_open_run_a_session_binding_is_not_read(tmp_path):
    project_root = _clean_project(tmp_path)
    (project_root / ".ccpr-state" / "runs").mkdir(parents=True)
    (project_root / ".ccpr-state" / "runs" / "broken-1234.md").write_text("no front matter", encoding="utf-8")
    binding = _sessions_dir(project_root) / "human-session"
    binding.parent.mkdir(parents=True, exist_ok=True)
    binding.write_bytes(b"\xff\xfe not a run id")

    result = _select_run(project_root, tmp_path, session_id="human-session")

    assert result.returncode == 1, result.stderr
    assert result.stderr.startswith("ccpr sprint: error: run file ")
    assert "broken-1234.md is invalid" in result.stderr
    assert binding.read_bytes() == b"\xff\xfe not a run id"
    assert _calls(tmp_path) == []


def test_run_flag_naming_the_run_without_a_sprint_wins_over_the_run_that_has_one(tmp_path):
    project_root, _sprint_run, sprintless_run, _item_id = _sprint_run_among_others(tmp_path)

    result = _select_run(project_root, tmp_path, "--run", sprintless_run)

    assert result.returncode == 1, result.stderr
    assert f"run {sprintless_run!r} has no sprint for this iteration -- run `ccpr sprint start` first" in result.stderr
    assert _calls(tmp_path) == []


def test_run_flag_picks_one_of_two_runs_with_a_sprint(tmp_path):
    project_root = _clean_project(tmp_path)
    first = _start_sprint_run(project_root)
    item = _item(project_root, "A")
    _start_sprint_run(project_root)

    result = _select_run(project_root, tmp_path, "--run", first, scenario=_build_scenario(item))

    assert f"{item}: done" in result.stdout
    assert (project_root / ".git" / "ccpr" / "runner" / first).is_dir()


def test_a_session_bound_to_the_run_without_a_sprint_does_not_steer_the_choice_and_stays_bound(tmp_path):
    project_root, sprint_run, sprintless_run, item = _sprint_run_among_others(tmp_path)
    binding = _sessions_dir(project_root) / "human-session"
    binding.parent.mkdir(parents=True, exist_ok=True)
    binding.write_text(sprintless_run, encoding="utf-8")

    _select_run(project_root, tmp_path, session_id="human-session", scenario=_build_scenario(item))

    assert (project_root / ".git" / "ccpr" / "runner" / sprint_run).is_dir()
    assert binding.read_text(encoding="utf-8").strip() == sprintless_run


def test_an_unbound_session_gets_no_binding_from_the_runner(tmp_path):
    project_root, _sprint_run, _sprintless_run, item = _sprint_run_among_others(tmp_path)

    _select_run(project_root, tmp_path, session_id="human-session", scenario=_build_scenario(item))

    assert _calls(tmp_path)
    assert not (_sessions_dir(project_root) / "human-session").exists()


def test_the_only_open_run_is_used_by_an_unbound_session_without_binding_it(tmp_path):
    project_root = _clean_project(tmp_path)
    sprint_run = _start_sprint_run(project_root)
    item = _item(project_root, "A")

    _select_run(project_root, tmp_path, session_id="human-session", scenario=_build_scenario(item))

    assert (project_root / ".git" / "ccpr" / "runner" / sprint_run).is_dir()
    assert not (_sessions_dir(project_root) / "human-session").exists()


def _has_a_sprint(run_file):
    text = run_file.read_text(encoding="utf-8")
    return "\nsprint:" in text and "\nsprint: null" not in text


def test_a_closed_run_that_kept_its_sprint_is_not_a_candidate_beside_the_open_run_with_a_sprint(tmp_path):
    project_root = _clean_project(tmp_path)
    abandoned = _start_sprint_run(project_root)
    open_run = _start_sprint_run(project_root)
    abandoned_file = project_root / ".ccpr-state" / "runs" / f"{abandoned}.md"
    assert _has_a_sprint(abandoned_file)
    ended = run_ccpr(project_root, "runs", "abandon", abandoned, "--reason", "test")
    assert ended.returncode == 0, ended.stderr
    assert "status: closed" in abandoned_file.read_text(encoding="utf-8") and _has_a_sprint(abandoned_file)

    _select_run(project_root, tmp_path)

    assert (project_root / ".git" / "ccpr" / "runner" / open_run).is_dir()
    assert not (project_root / ".git" / "ccpr" / "runner" / abandoned).exists()


def test_the_only_run_with_a_sprint_is_selected_and_refused_when_its_step_is_not_unattended(tmp_path):
    project_root = _clean_project(tmp_path)
    sprint_run = _start_sprint_run(project_root, recipe="sprint-loop")
    _start_run(project_root, "unattended-loop")
    head = git(project_root, "rev-parse", "HEAD")

    result = _select_run(project_root, tmp_path)

    assert result.returncode == 1, result.stderr
    assert "unattended" in result.stderr and "implement" in result.stderr
    assert "none of the open runs" not in result.stderr
    assert _calls(tmp_path) == []
    assert not (project_root / ".git" / "ccpr" / "runner" / sprint_run).exists()
    assert git(project_root, "rev-parse", "HEAD") == head and git(project_root, "status", "--porcelain") == ""


def test_a_run_file_that_does_not_load_does_not_stop_the_only_run_with_a_sprint(tmp_path):
    project_root, sprint_run, _sprintless_run, item = _sprint_run_among_others(tmp_path)
    (project_root / ".ccpr-state" / "runs" / "broken-1234.md").write_text("no front matter", encoding="utf-8")
    git(project_root, "add", ".ccpr-state/runs/broken-1234.md")
    git(project_root, "commit", "-q", "-m", "broken run file")

    _select_run(project_root, tmp_path, scenario=_build_scenario(item))

    assert (project_root / ".git" / "ccpr" / "runner" / sprint_run).is_dir()


def test_a_lone_open_run_without_a_sprint_recorded_under_a_newer_ccpr_gets_the_no_sprint_refusal_and_nothing_is_written(
    tmp_path,
):
    project_root = _clean_project(tmp_path)
    fake_installed_ccpr(project_root, "0.4.1")
    only = _start_run(project_root, "unattended-loop")
    fake_installed_ccpr(project_root, "0.4.0")
    head = git(project_root, "rev-parse", "HEAD")

    result = _select_run(project_root, tmp_path)

    assert result.returncode == 1, result.stderr
    assert result.stderr == (
        f"ccpr sprint: error: none of the open runs ({only}) has a sprint for this iteration -- "
        "run `ccpr sprint start` first, or pass --run <id>\n"
    )
    assert _calls(tmp_path) == []
    assert git(project_root, "rev-parse", "HEAD") == head and git(project_root, "status", "--porcelain") == ""


def test_open_runs_without_a_sprint_and_a_run_file_that_does_not_load_name_the_file_too(tmp_path):
    project_root = _clean_project(tmp_path)
    only = _start_run(project_root, "unattended-loop")
    (project_root / ".ccpr-state" / "runs" / "broken-1234.md").write_text("no front matter", encoding="utf-8")

    result = _select_run(project_root, tmp_path)

    assert result.returncode == 1, result.stderr
    assert f"none of the open runs ({only}) has a sprint" in result.stderr
    assert "run file " in result.stderr and "broken-1234.md is invalid" in result.stderr
    assert _calls(tmp_path) == []


def test_the_chosen_run_is_refused_with_exit_4_when_the_installed_ccpr_is_older_than_the_run(tmp_path):
    project_root = _clean_project(tmp_path)
    fake_installed_ccpr(project_root, "0.4.0")
    sprint_run = _start_sprint_run(project_root)
    _start_run(project_root, "unattended-loop")
    fake_installed_ccpr(project_root, "0.3.9")

    result = _select_run(project_root, tmp_path)

    assert result.returncode == 4, result.stderr
    assert f"run {sprint_run} needs ccpr >= 0.4.0, installed is 0.3.9" in result.stderr
    assert _calls(tmp_path) == []


def _run_with_claude_json(project_root, tmp_path, scenario, claude_json, *, extra_env=None, project_arg=()):
    """`sprint run` with `HOME` a tmp dir; `claude_json` is the text of its `.claude.json` or None for none."""
    home = tmp_path / "home"
    home.mkdir()
    if claude_json is not None:
        (home / ".claude.json").write_text(claude_json, encoding="utf-8")
    env = _env(tmp_path, scenario)
    env["HOME"] = str(home)
    env.pop("CLAUDE_CONFIG_DIR", None)
    env.update(extra_env or {})
    return run_ccpr(project_root, "sprint", "run", *project_arg, env=env), home / ".claude.json"


def _trust(path, accepted):
    return json.dumps({"projects": {str(path): {"hasTrustDialogAccepted": accepted}}})


def _one_item_run(tmp_path):
    project_root, _run_id = _project(tmp_path)
    item = _item(project_root, "A")
    return project_root, {item: [["resolve"], ["merge"], ["accept"]], "final": [["step-done"]]}


def test_a_trusted_project_gets_no_trust_message(tmp_path):
    project_root, scenario = _one_item_run(tmp_path)

    result, _file = _run_with_claude_json(project_root, tmp_path, scenario, _trust(os.path.abspath(project_root), True))

    assert result.returncode == 0, result.stderr
    assert "trust" not in result.stderr and len(_calls(tmp_path)) == 2


def test_a_project_trusted_under_its_realpath_gets_no_trust_message(tmp_path, monkeypatch, capsys):
    """The CLI hands over a resolved project root, so the realpath form is reached through the function."""
    from ccpr.commands import sprint_cmd

    project = tmp_path / "project"
    project.mkdir()
    link = tmp_path / "link-to-project"
    link.symlink_to(project)
    home = tmp_path / "home"
    home.mkdir()
    (home / ".claude.json").write_text(_trust(os.path.realpath(link), True), encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))

    sprint_cmd._warn_when_project_is_untrusted(link)

    assert capsys.readouterr().err == ""


def test_an_untrusted_project_is_named_with_the_way_out_and_the_session_still_starts(tmp_path):
    project_root, scenario = _one_item_run(tmp_path)

    result, _file = _run_with_claude_json(
        project_root, tmp_path, scenario, _trust(os.path.abspath(project_root), False)
    )

    assert result.returncode == 0, result.stderr
    assert "warning:" in result.stderr and os.path.abspath(project_root) in result.stderr
    assert "not trusted" in result.stderr and ".claude/settings.json" in result.stderr
    assert "interactively" in result.stderr and "trust dialog" in result.stderr
    assert len(_calls(tmp_path)) == 2


def test_a_project_missing_from_claude_json_counts_as_untrusted(tmp_path):
    project_root, scenario = _one_item_run(tmp_path)

    result, _file = _run_with_claude_json(project_root, tmp_path, scenario, json.dumps({"projects": {}}))

    assert "not trusted" in result.stderr and len(_calls(tmp_path)) == 2


@pytest.mark.parametrize("claude_json", [None, "{not json", "[1, 2]", json.dumps({"other": 1})])
def test_an_unreadable_or_unknown_claude_json_gives_a_notice_not_a_crash(tmp_path, claude_json):
    project_root, scenario = _one_item_run(tmp_path)

    result, file = _run_with_claude_json(project_root, tmp_path, scenario, claude_json)

    assert result.returncode == 0, result.stderr
    assert "could not check whether Claude Code trusts this project" in result.stderr and str(file) in result.stderr
    assert "Traceback" not in result.stderr and "not trusted" not in result.stderr
    assert len(_calls(tmp_path)) == 2
    assert not file.exists() or file.read_text(encoding="utf-8") == (claude_json or "")


def test_claude_config_dir_names_the_config_file_that_is_read(tmp_path):
    project_root, scenario = _one_item_run(tmp_path)
    config_dir = tmp_path / "config-dir"
    config_dir.mkdir()
    (config_dir / ".claude.json").write_text(_trust(os.path.abspath(project_root), True), encoding="utf-8")

    result, _file = _run_with_claude_json(
        project_root,
        tmp_path,
        scenario,
        _trust(os.path.abspath(project_root), False),
        extra_env={"CLAUDE_CONFIG_DIR": str(config_dir)},
    )

    assert result.returncode == 0, result.stderr
    assert "trust" not in result.stderr and len(_calls(tmp_path)) == 2


def test_an_empty_claude_config_dir_falls_back_to_the_home_directory(tmp_path):
    project_root, scenario = _one_item_run(tmp_path)

    result, _file = _run_with_claude_json(
        project_root,
        tmp_path,
        scenario,
        _trust(os.path.abspath(project_root), False),
        extra_env={"CLAUDE_CONFIG_DIR": ""},
    )

    assert "not trusted" in result.stderr


def test_a_project_started_in_a_subdirectory_is_trusted_by_the_repository_root(tmp_path):
    project_root, scenario = _one_item_run(tmp_path)
    subdir = project_root / "nested" / "dir"
    subdir.mkdir(parents=True)

    result, _file = _run_with_claude_json(
        project_root,
        tmp_path,
        scenario,
        _trust(os.path.realpath(project_root), True),
        project_arg=("--project", str(subdir)),
    )

    assert result.returncode == 0, result.stderr
    assert "trust" not in result.stderr and len(_calls(tmp_path)) == 2


def test_a_symlinked_claude_json_is_followed_for_the_trust_check(tmp_path):
    project_root, scenario = _one_item_run(tmp_path)
    home = tmp_path / "home"
    home.mkdir()
    target = tmp_path / "dotfiles-claude.json"
    target.write_text(_trust(os.path.abspath(project_root), True), encoding="utf-8")
    (home / ".claude.json").symlink_to(target)
    env = _env(tmp_path, scenario)
    env["HOME"] = str(home)
    env.pop("CLAUDE_CONFIG_DIR", None)

    result = run_ccpr(project_root, "sprint", "run", env=env)

    assert result.returncode == 0, result.stderr
    assert "trust" not in result.stderr and len(_calls(tmp_path)) == 2


def test_a_missing_claude_json_notice_names_the_way_out(tmp_path):
    project_root, scenario = _one_item_run(tmp_path)

    result, file = _run_with_claude_json(project_root, tmp_path, scenario, None)

    assert "could not check whether Claude Code trusts this project" in result.stderr and str(file) in result.stderr
    assert "start Claude Code once interactively in the project and accept the trust dialog" in result.stderr


def test_the_trust_warning_is_on_stderr_before_the_first_session_is_run(tmp_path, monkeypatch, capsys):
    import argparse

    from ccpr.commands import sprint_cmd

    project_root, _scenario = _one_item_run(tmp_path)
    use_copy_data(monkeypatch, project_root)
    home = tmp_path / "home"
    home.mkdir()
    (home / ".claude.json").write_text(_trust(os.path.abspath(project_root), False), encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CCPR_CLAUDE_BIN", str(_fake_claude_bin(tmp_path)))
    stderr_when_the_runner_starts = []

    def record_stderr_and_stop(*_args, **_kwargs):
        stderr_when_the_runner_starts.append(capsys.readouterr().err)
        raise RuntimeError("stop before any session")

    monkeypatch.setattr(sprintrun, "run_sprint", record_stderr_and_stop)

    with pytest.raises(RuntimeError, match="stop before any session"):
        sprint_cmd._run_run(argparse.Namespace(project=str(project_root), run=None, timeout=60))

    assert len(stderr_when_the_runner_starts) == 1
    assert "has not trusted" in stderr_when_the_runner_starts[0]


def _bin_dir_with_ccpr(tmp_path, name="runner-install"):
    """A fake install's bin directory holding a `ccpr` file."""
    bin_dir = tmp_path / name / "bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / "ccpr").write_text("#!/bin/sh\n", encoding="utf-8")
    (bin_dir / "ccpr").chmod(0o755)
    return bin_dir


def _run_in_process(project_root, tmp_path, monkeypatch, scenario, runner_bin_dir):
    """`sprint run` in this process with `runner_bin_dir` as the runner's interpreter directory;
    the fake claude is built first, as it runs under the real interpreter."""
    import argparse

    from ccpr.commands import sprint_cmd

    use_copy_data(monkeypatch, project_root)
    home = tmp_path / "home"
    home.mkdir()
    (home / ".claude.json").write_text(_trust(os.path.abspath(project_root), True), encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    for name, value in _env(tmp_path, scenario).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(sys, "executable", str(runner_bin_dir / "python"))
    return sprint_cmd._run_run(argparse.Namespace(project=str(project_root), run=None, timeout=60))


def _stderr_at_each_session_start(tmp_path, monkeypatch, capsys, path, runner_bin_dir):
    """Run one sprint with PATH `path` and the runner's interpreter in `runner_bin_dir`; returns what stderr
    held when each session started, then what it held after the run."""
    project_root, scenario = _one_item_run(tmp_path)
    monkeypatch.setenv("PATH", path)
    seen = []
    real_run_sprint = sprintrun.run_sprint
    real_run_session = sprintrun.run_session

    def record_stderr_then_run(*args, **kwargs):
        seen.append(capsys.readouterr().err)
        return real_run_session(*args, **kwargs)

    monkeypatch.setattr(
        sprintrun,
        "run_sprint",
        lambda *args, **kwargs: real_run_sprint(*args, **kwargs, run_session=record_stderr_then_run),
    )
    _run_in_process(project_root, tmp_path, monkeypatch, scenario, runner_bin_dir)
    seen.append(capsys.readouterr().err)
    return seen


def test_no_install_warning_when_the_ccpr_on_path_is_a_symlink_to_the_runners_ccpr(tmp_path, monkeypatch, capsys):
    bin_dir = _bin_dir_with_ccpr(tmp_path)
    link_dir = tmp_path / "local-bin"
    link_dir.mkdir()
    (link_dir / "ccpr").symlink_to(bin_dir / "ccpr")

    seen = _stderr_at_each_session_start(tmp_path, monkeypatch, capsys, f"{link_dir}:/usr/bin:/bin", bin_dir)

    assert "first on PATH" not in "".join(seen)
    assert len(_calls(tmp_path)) == 2


def test_a_different_ccpr_on_path_is_warned_once_before_the_first_session_and_the_sessions_run_with_path_unchanged(
    tmp_path, monkeypatch, capsys
):
    bin_dir = _bin_dir_with_ccpr(tmp_path)
    other_dir = _bin_dir_with_ccpr(tmp_path, "other-install")
    path = f"{other_dir}:/usr/bin:/bin"

    seen = _stderr_at_each_session_start(tmp_path, monkeypatch, capsys, path, bin_dir)

    warning = seen[0]
    assert "warning:" in warning and "ccpr sprint run" in warning
    assert str(bin_dir / "ccpr") in warning and str(other_dir / "ccpr") in warning
    assert "session hooks run the `ccpr` on PATH" in warning
    assert "start `ccpr sprint run` from the install that is first on PATH" in warning
    assert "first on PATH" not in "".join(seen[1:])
    calls = _calls(tmp_path)
    assert len(calls) == 2 and all(call["path"] == path for call in calls)


def test_no_ccpr_on_path_is_warned_before_the_first_session(tmp_path, monkeypatch, capsys):
    bin_dir = _bin_dir_with_ccpr(tmp_path)

    seen = _stderr_at_each_session_start(tmp_path, monkeypatch, capsys, "/usr/bin:/bin", bin_dir)

    assert "no ccpr on PATH" in seen[0] and str(bin_dir / "ccpr") in seen[0]
    assert "start `ccpr sprint run` from the install that is first on PATH" in seen[0]
    assert len(_calls(tmp_path)) == 2


def test_no_ccpr_beside_the_runner_is_warned_before_the_first_session(tmp_path, monkeypatch, capsys):
    bare_bin = tmp_path / "bare-bin"
    bare_bin.mkdir()
    path_dir = _bin_dir_with_ccpr(tmp_path, "path-install")

    seen = _stderr_at_each_session_start(tmp_path, monkeypatch, capsys, f"{path_dir}:/usr/bin:/bin", bare_bin)

    assert "no ccpr beside the interpreter" in seen[0] and str(bare_bin / "ccpr") in seen[0]
    assert str(path_dir / "ccpr") in seen[0]
    assert "start `ccpr sprint run` from the install that is first on PATH" in seen[0]
    assert len(_calls(tmp_path)) == 2
