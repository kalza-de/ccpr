"""`ccpr sprint run` for a sprint that lives in its own worktree (`sprint_worktree: true` in the run file): the
runner checks the main checkout (on `sprint_base`) and the sprint worktree (on `sprint/<name>`), and looks for the
merge of a finished item in the sprint worktree. A sprint checked out in the main checkout keeps its behaviour;
the tests of that layout are the ones in this file built on `_legacy_project`.
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import time

import pytest

from _cli_engine_test_helpers import (
    ccpr_argv,
    ccpr_data_dir,
    ccpr_env,
    copy_src_root,
    git,
    make_project,
    run_ccpr,
)
from ccpr.commands import context
from ccpr.engine import gitops, sprintrun, worktrees, workitems

FAKE_CLAUDE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_fake_claude.py")
SPRINT_NAME = "project Sprint 1"
SPRINT_BRANCH = gitops.sprint_branch(SPRINT_NAME)
BUILT = [["resolve"], ["merge"], ["accept"]]


def _fake_claude_bin(tmp_path):
    wrapper = tmp_path / "fake-claude"
    wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE_CLAUDE}" "$@"\n', encoding="utf-8")
    wrapper.chmod(0o755)
    return wrapper


def _env(tmp_path, scenario):
    env = dict(os.environ)
    env.update(
        CCPR_CLAUDE_BIN=str(_fake_claude_bin(tmp_path)),
        FAKE_CLAUDE_LOG=str(tmp_path / "claude-calls.jsonl"),
        FAKE_CLAUDE_SCENARIO=json.dumps(scenario),
    )
    return env


def _calls(tmp_path):
    path = tmp_path / "claude-calls.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def _clean_project(tmp_path):
    project_root = make_project(tmp_path)
    state = project_root / ".ccpr-state"
    state.mkdir()
    (state / ".gitignore").write_text("*.lock\n*.tmp\n", encoding="utf-8")
    git(project_root, "add", ".ccpr-state/.gitignore")
    git(project_root, "commit", "-q", "-m", "ignore ccpr locks")
    return project_root


def _project(tmp_path):
    """A project with a started `unattended-loop` run whose sprint lives in its worktree: `(root, run id, sprint worktree)`."""
    project_root = _clean_project(tmp_path)
    started = run_ccpr(project_root, "runs", "start", "unattended-loop", "--json")
    assert started.returncode == 0, started.stderr
    run_id = json.loads(started.stdout)["run"]
    assert run_ccpr(project_root, "sprint", "start").returncode == 0
    return project_root, run_id, worktrees.run_worktree_path(project_root, run_id)


def _legacy_project(tmp_path):
    from _engine_test_helpers import FILES_WORK_ITEMS_CONFIG
    from _legacy_sprint import start_legacy_sprint

    project_root = _clean_project(tmp_path)
    run_id = json.loads(run_ccpr(project_root, "runs", "start", "unattended-loop", "--json").stdout)["run"]
    start_legacy_sprint(None, project_root, run_id, work_items_config=FILES_WORK_ITEMS_CONFIG)
    return project_root, run_id


def _item(project_root, title, priority="medium"):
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
        "ready",
        "--sprint",
        SPRINT_NAME,
        "--json",
    )
    assert added.returncode == 0, added.stderr
    return json.loads(added.stdout)["fields"]["id"]


def _state(project_root, item_id):
    return json.loads(run_ccpr(project_root, "item", "show", item_id, "--json").stdout)["fields"]["state"]


def _run(project_root, tmp_path, scenario):
    return run_ccpr(project_root, "sprint", "run", env=_env(tmp_path, scenario))


def _head(repo):
    return git(repo, "rev-parse", "HEAD").strip()


def _marker_path(project_root, run_id):
    return project_root / ".git" / "ccpr" / "runner" / run_id / "session.json"


def _write_marker(project_root, run_id, item, **fields):
    child = subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=True)
    child.wait()
    marker = _marker_path(project_root, run_id)
    marker.parent.mkdir(parents=True, exist_ok=True)
    content = {"pid": child.pid, "pgid": child.pid, "item": item, "head_before": _head(project_root), **fields}
    marker.write_text(json.dumps(content), encoding="utf-8")
    return marker


def _wait_for_call_record(tmp_path):
    """The runner writes the marker right after spawning the session; the fake `claude` records its call a moment
    later. Wait for that complete line, or a SIGTERM may kill the fake before it recorded anything.
    """
    log = tmp_path / "claude-calls.jsonl"
    for _ in range(100):
        if log.exists() and log.read_text(encoding="utf-8").endswith("\n"):
            return
        time.sleep(0.1)
    pytest.fail("the fake claude never recorded its call in claude-calls.jsonl")


def _marker_while_a_session_runs(project_root, run_id, tmp_path, scenario):
    process = subprocess.Popen(
        ccpr_argv("sprint", "run"),
        cwd=project_root,
        env=ccpr_env(copy_src_root(project_root), _env(tmp_path, scenario)),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    marker = _marker_path(project_root, run_id)
    try:
        for _ in range(100):
            if marker.exists():
                break
            time.sleep(0.1)
        else:
            pytest.fail("session.json never appeared")
        _wait_for_call_record(tmp_path)
        return json.loads(marker.read_text(encoding="utf-8"))
    finally:
        process.send_signal(signal.SIGTERM)
        process.communicate(timeout=30)


def _merge_item_into(repo, item):
    """What a session does with a finished item: the item's branch with one commit, merged `--no-ff`."""
    branch = git(repo, "branch", "--show-current").strip()
    git(repo, "checkout", "-q", "-b", f"item/{item}")
    git(repo, "commit", "-q", "--allow-empty", "-m", "feat: work")
    git(repo, "checkout", "-q", branch)
    git(repo, "merge", "-q", "--no-ff", "-m", f"feat: {item} title ({item})", f"item/{item}")


# --- the layout and the happy path -----------------------------------------------------------------------------


def test_an_item_merged_in_the_sprint_worktree_is_done_and_the_main_checkout_gets_no_merge(tmp_path):
    project_root, _run_id, sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")
    sprint_before = _head(sprint_worktree)

    result = _run(project_root, tmp_path, {item: BUILT, "final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    assert _state(project_root, item) == "done"
    assert f"({item})" in git(sprint_worktree, "log", "--merges", "--format=%s")
    assert f"({item})" not in git(project_root, "log", "--merges", "--format=%s")
    assert git(project_root, "branch", "--show-current").strip() == "main"
    assert git(sprint_worktree, "branch", "--show-current").strip() == SPRINT_BRANCH
    assert _head(sprint_worktree) != sprint_before


def test_the_engine_commits_of_the_build_step_land_on_the_main_checkout_not_on_the_sprint_branch(tmp_path):
    project_root, _run_id, sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")
    sprint_before, main_before = _head(sprint_worktree), _head(project_root)
    ccpr_env_vars = _env(tmp_path, {})

    for argv in (
        ["item", "set", item, "--state", "in-progress"],
        ["sprint", "worktree", item],
        ["item", "resolve", item],
        ["item", "ask", item, "a question"],
    ):
        done = run_ccpr(project_root, *argv, env=ccpr_env_vars)
        assert done.returncode == 0, f"{argv}: {done.stdout}{done.stderr}"

    assert git(sprint_worktree, "rev-parse", SPRINT_BRANCH).strip() == sprint_before
    assert _head(project_root) != main_before  # the engine did commit, on the main checkout's branch
    assert git(project_root, "log", "--format=%s", f"{main_before}..HEAD").count("chore(ccpr):") >= 1
    assert gitops.branch_exists(project_root, f"item/{item}")


# --- the item prompt -------------------------------------------------------------------------------------------


def test_the_item_prompt_names_the_sprint_worktree_as_the_place_items_are_merged(tmp_path):
    project_root, _run_id, sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")

    _run(project_root, tmp_path, {item: BUILT, "final": [["step-done"]]})

    item_prompt, closing_prompt = (call["argv"][-1] for call in _calls(tmp_path))
    assert (
        f"The sprint worktree is {sprint_worktree}, the place where the item is merged into the sprint branch "
        f"{SPRINT_BRANCH}; git there runs as `git -C {sprint_worktree} ...`." in item_prompt
    )
    assert "sprint worktree" not in closing_prompt


def test_the_prompt_and_the_marker_of_a_sprint_in_the_main_checkout_do_not_mention_a_sprint_worktree(tmp_path):
    project_root, run_id = _legacy_project(tmp_path)
    item = _item(project_root, "A")

    fields = _marker_while_a_session_runs(project_root, run_id, tmp_path, {item: [["sleep", 60]]})

    prompt = _calls(tmp_path)[0]["argv"][-1]
    assert "sprint worktree" not in prompt
    assert prompt.endswith(
        f"The project root is {os.path.abspath(project_root)} and the worktree of the item is "
        f"{sprintrun.item_worktree(project_root, item)}; every git command runs as `git -C <that path> ...`, "
        "the project root for the main checkout and the worktree for the item's code."
    )
    assert set(fields) == {"pid", "pgid", "item", "head_before", "start_branch"}


# --- the start -------------------------------------------------------------------------------------------------


def test_a_main_checkout_on_another_branch_than_the_sprint_base_refuses_the_start_naming_both(tmp_path):
    project_root, _run_id, _sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")
    git(project_root, "checkout", "-q", "-b", "feature")

    result = _run(project_root, tmp_path, {item: BUILT})

    assert result.returncode == 1
    assert "main checkout" in result.stderr and "'feature'" in result.stderr and "'main'" in result.stderr
    assert _calls(tmp_path) == []


def test_a_run_without_sprint_base_in_its_worktree_layout_refuses_the_start(tmp_path):
    project_root, run_id, _sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")
    run_file = project_root / ".ccpr-state" / "runs" / f"{run_id}.md"
    text = run_file.read_text(encoding="utf-8")
    assert "sprint_base: main\n" in text
    run_file.write_text(text.replace("sprint_base: main\n", ""), encoding="utf-8")
    git(project_root, "commit", "-q", "-am", "edit the run file")

    result = _run(project_root, tmp_path, {item: BUILT})

    assert result.returncode == 1
    assert "records no sprint_base" in result.stderr and "Traceback" not in result.stderr
    assert _calls(tmp_path) == []


def test_a_missing_sprint_worktree_refuses_the_start_naming_its_path(tmp_path):
    project_root, _run_id, sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")
    shutil.rmtree(sprint_worktree)

    result = _run(project_root, tmp_path, {item: BUILT})

    assert result.returncode == 1
    assert "sprint worktree" in result.stderr and str(sprint_worktree) in result.stderr
    assert "does not exist" in result.stderr
    assert "Traceback" not in result.stderr and _calls(tmp_path) == []


def test_a_dirty_sprint_worktree_refuses_the_start_before_any_session(tmp_path):
    project_root, _run_id, sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")
    (sprint_worktree / "stray.txt").write_text("x", encoding="utf-8")

    result = _run(project_root, tmp_path, {item: BUILT})

    assert result.returncode == 1
    assert "sprint worktree" in result.stderr and "uncommitted changes" in result.stderr
    assert _calls(tmp_path) == []


def test_a_detached_sprint_worktree_refuses_the_start(tmp_path):
    project_root, _run_id, sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")
    git(sprint_worktree, "checkout", "-q", "--detach")

    result = _run(project_root, tmp_path, {item: BUILT})

    assert result.returncode == 1
    assert "sprint worktree" in result.stderr and "detached HEAD" in result.stderr and SPRINT_BRANCH in result.stderr
    assert _calls(tmp_path) == []


def test_a_sprint_worktree_on_another_branch_refuses_the_start_naming_both_branches(tmp_path):
    project_root, _run_id, sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")
    git(sprint_worktree, "checkout", "-q", "-b", "elsewhere")

    result = _run(project_root, tmp_path, {item: BUILT})

    assert result.returncode == 1
    assert (
        "sprint worktree" in result.stderr and "'elsewhere'" in result.stderr and f"'{SPRINT_BRANCH}'" in result.stderr
    )
    assert _calls(tmp_path) == []


def test_a_merge_in_progress_in_the_sprint_worktree_refuses_the_start(tmp_path):
    project_root, _run_id, sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")
    merge_head = sprint_worktree / git(sprint_worktree, "rev-parse", "--git-path", "MERGE_HEAD").strip()
    merge_head.write_text(_head(sprint_worktree) + "\n", encoding="utf-8")

    result = _run(project_root, tmp_path, {item: BUILT})

    assert result.returncode == 1
    assert "sprint worktree" in result.stderr and "merge is in progress" in result.stderr
    assert _calls(tmp_path) == []


# --- after a session -------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "action,expected",
    [
        ("sprint-dirty", ["sprint worktree", "uncommitted changes"]),
        ("sprint-checkout-other", ["sprint worktree", "'other'", f"'{SPRINT_BRANCH}'"]),
        ("sprint-merge-in-progress", ["sprint worktree", "merge is in progress"]),
        ("sprint-vanish", ["sprint worktree", "does not exist"]),
        ("dirty", ["main checkout", "uncommitted changes"]),
        ("checkout-other", ["main checkout", "'other'", "'main'"]),
    ],
)
def test_a_session_that_leaves_a_checkout_unusable_stops_the_runner_before_the_item_is_judged(
    tmp_path, action, expected
):
    project_root, _run_id, _sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")
    _item(project_root, "B", priority="low")

    result = _run(project_root, tmp_path, {item: [["resolve"], [action]]})

    assert result.returncode == 1, result.stdout + result.stderr
    assert all(text in result.stdout for text in expected), result.stdout
    assert "Traceback" not in result.stdout + result.stderr
    assert _state(project_root, item) == "resolved"  # not judged, not parked
    assert len(_calls(tmp_path)) == 1


def test_a_missing_sprint_worktree_after_a_session_names_its_path(tmp_path):
    project_root, _run_id, sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")

    result = _run(project_root, tmp_path, {item: [["sprint-vanish"]]})

    assert result.returncode == 1 and str(sprint_worktree) in result.stdout


def test_agent_memory_in_the_sprint_worktree_does_not_dirty_it(tmp_path):
    project_root, _run_id, _sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")

    result = _run(project_root, tmp_path, {item: BUILT[:1] + [["sprint-memory"]] + BUILT[1:], "final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr


def test_a_non_engine_commit_on_the_sprint_branch_that_touches_a_protected_path_stops_the_runner(tmp_path):
    project_root, _run_id, _sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")

    result = _run(project_root, tmp_path, {item: [["sprint-protected-commit"]]})

    assert result.returncode == 1
    assert "protected paths in the sprint worktree (ccpr.config.yml)" in result.stdout
    assert not _marker_path(project_root, _run_id).exists()


def test_an_engine_looking_commit_on_the_sprint_branch_is_not_skipped_by_the_protected_path_check(tmp_path):
    project_root, _run_id, _sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")

    result = _run(project_root, tmp_path, {item: [["sprint-engine-commit"]]})

    assert result.returncode == 1
    assert "protected paths in the sprint worktree (.ccpr-state/sneaky.txt)" in result.stdout


def test_a_protected_commit_made_on_the_sprint_branch_before_the_session_is_not_blamed_on_it(tmp_path):
    project_root, _run_id, sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")
    (sprint_worktree / "ccpr.config.yml").write_text("# changed by a human before the run\n", encoding="utf-8")
    git(sprint_worktree, "commit", "-q", "-am", "chore: human edit before the run")

    result = _run(project_root, tmp_path, {item: BUILT, "final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    assert "protected paths" not in result.stdout


def test_done_without_a_merge_stops_the_runner_naming_the_sprint_branch(tmp_path):
    project_root, _run_id, _sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")
    assert not gitops.branch_exists(project_root, f"item/{item}")

    result = _run(project_root, tmp_path, {item: [["set-done"]], "final": [["step-done"]]})

    assert result.returncode == 1
    assert f"{item} is done but item/{item} is not merged into '{SPRINT_BRANCH}'" in result.stdout
    assert len(_calls(tmp_path)) == 1


def test_done_with_the_merge_in_the_main_checkout_instead_of_the_sprint_worktree_stops_the_runner(tmp_path):
    project_root, _run_id, _sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")

    result = _run(
        project_root, tmp_path, {item: [["resolve"], ["merge-in-main-checkout"], ["accept"]], "final": [["step-done"]]}
    )

    assert result.returncode == 1
    assert f"{item} is done but item/{item} is not merged into '{SPRINT_BRANCH}'" in result.stdout


def test_a_merge_commit_that_was_in_the_sprint_branch_before_the_session_does_not_prove_the_item_done(tmp_path):
    project_root, _run_id, sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")
    _merge_item_into(sprint_worktree, item)

    result = _run(project_root, tmp_path, {item: [["set-done"]], "final": [["step-done"]]})

    assert result.returncode == 1
    assert f"{item} is done but item/{item} is not merged into '{SPRINT_BRANCH}'" in result.stdout


def test_a_deleted_item_branch_with_its_merge_in_the_sprint_worktree_counts_as_merged(tmp_path):
    project_root, _run_id, _sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")

    result = _run(project_root, tmp_path, {item: [["resolve"], ["merge-delete"], ["accept"]], "final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr


def test_a_park_text_names_the_sprint_branch_an_item_was_merged_into(tmp_path):
    project_root, _run_id, _sprint_worktree = _project(tmp_path)
    merged = _item(project_root, "A", priority="high")
    deleted = _item(project_root, "B", priority="medium")

    result = _run(project_root, tmp_path, {merged: [["merge"]], deleted: [["merge-delete"]], "final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    merged_body = json.loads(run_ccpr(project_root, "item", "show", merged, "--json").stdout)["body"]
    deleted_body = json.loads(run_ccpr(project_root, "item", "show", deleted, "--json").stdout)["body"]
    assert f"branch item/{merged} is merged into {SPRINT_BRANCH}" in merged_body
    assert f"branch item/{deleted} was merged into {SPRINT_BRANCH} and deleted" in deleted_body


def test_a_park_text_does_not_call_a_merge_in_the_main_checkout_a_merge_into_the_sprint(tmp_path):
    project_root, _run_id, _sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")

    result = _run(project_root, tmp_path, {item: [["merge-in-main-checkout"]], "final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    body = json.loads(run_ccpr(project_root, "item", "show", item, "--json").stdout)["body"]
    assert f"branch item/{item} is not merged" in body


# --- the checks around the loop and the closing session --------------------------------------------------------


def _in_process_runner(tmp_path, project_root, run_id, on_provider_call):
    """`run_sprint` with a session that does nothing and a provider factory that calls `on_provider_call(n)`
    on its n-th call (n from 1); returns `(result, number of sessions)`.
    """
    ctx = context.build_context(data_root=ccpr_data_dir(project_root), project=str(project_root))
    provider = workitems.get_provider(ctx.project_root, ctx.config.work_items)
    calls = []
    sessions = []

    def make_provider():
        calls.append(None)
        on_provider_call(len(calls))
        return provider

    result = sprintrun.run_sprint(
        ctx.resolution,
        project_root,
        run_id,
        make_provider,
        claude_bin="claude",
        timeout=5,
        say=lambda line: None,
        run_session=lambda argv, cwd, log, timeout, on_start=None: sessions.append(argv) or 0,
    )
    return result, len(sessions)


@pytest.mark.parametrize("which", ["sprint", "main"])
def test_both_checkouts_are_checked_again_before_the_next_item(tmp_path, which):
    project_root, run_id, sprint_worktree = _project(tmp_path)
    _item(project_root, "A", priority="high")
    _item(project_root, "B")
    target = sprint_worktree if which == "sprint" else project_root

    def dirty_after_the_first_item_was_judged(call):
        # calls: 1 start, 2 first top of loop, 3 after the first session; the next top of loop must see the stray file
        if call == 3:
            (target / "stray.txt").write_text("x", encoding="utf-8")

    result, sessions = _in_process_runner(tmp_path, project_root, run_id, dirty_after_the_first_item_was_judged)

    assert sessions == 1
    assert result.stopped is not None and "uncommitted changes" in result.stopped
    assert ("sprint worktree" if which == "sprint" else "main checkout") in result.stopped


@pytest.mark.parametrize("action,expected", [("sprint-dirty", "sprint worktree"), ("dirty", "main checkout")])
def test_both_checkouts_are_checked_after_the_closing_session(tmp_path, action, expected):
    project_root, _run_id, _sprint_worktree = _project(tmp_path)

    result = _run(project_root, tmp_path, {"final": [["step-done"], [action]]})

    assert result.returncode == 1
    assert expected in result.stdout and "uncommitted changes" in result.stdout
    assert "the step is done" not in result.stdout


def test_a_protected_commit_on_the_sprint_branch_after_the_closing_session_stops_the_runner(tmp_path):
    project_root, _run_id, _sprint_worktree = _project(tmp_path)

    result = _run(project_root, tmp_path, {"final": [["step-done"], ["sprint-protected-commit"]]})

    assert result.returncode == 1
    assert "protected paths in the sprint worktree (ccpr.config.yml)" in result.stdout


# --- the marker ------------------------------------------------------------------------------------------------


def test_the_marker_of_an_item_session_records_the_sprint_worktree_head(tmp_path):
    project_root, run_id, sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")
    sprint_head, main_head = _head(sprint_worktree), _head(project_root)
    assert sprint_head != main_head

    fields = _marker_while_a_session_runs(project_root, run_id, tmp_path, {item: [["sleep", 60]]})

    assert fields["sprint_head_before"] == sprint_head
    assert fields["head_before"] == main_head


def test_the_marker_of_the_closing_session_records_the_sprint_worktree_head(tmp_path):
    project_root, run_id, sprint_worktree = _project(tmp_path)
    sprint_head = _head(sprint_worktree)

    fields = _marker_while_a_session_runs(project_root, run_id, tmp_path, {"final": [["sleep", 60]]})

    assert fields["item"] == sprintrun.FINAL_SESSION and fields["sprint_head_before"] == sprint_head


@pytest.mark.parametrize("value", [7, "", None, ["x"]])
def test_a_marker_whose_sprint_head_is_not_a_non_empty_string_refuses_the_start(tmp_path, value):
    project_root, run_id, _sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")
    marker = _write_marker(project_root, run_id, item, sprint_head_before=value)

    result = _run(project_root, tmp_path, {item: BUILT, "final": [["step-done"]]})

    assert result.returncode == 1
    assert f"session marker {marker} is unreadable or malformed" in result.stderr
    assert "sprint_head_before is not a non-empty string" in result.stderr
    assert marker.exists() and _calls(tmp_path) == []


def test_a_marker_of_a_dead_session_with_a_clean_sprint_worktree_is_rechecked_and_removed(tmp_path):
    project_root, run_id, sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")
    marker = _write_marker(project_root, run_id, item, sprint_head_before=_head(sprint_worktree))
    main_head, sprint_head = _head(project_root), _head(sprint_worktree)

    result = _run(project_root, tmp_path, {item: BUILT, "final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    assert f"re-checked {main_head[:7]}..HEAD: clean (sprint worktree {sprint_head[:7]}..HEAD)" in result.stdout
    assert not marker.exists()


def test_a_marker_without_the_sprint_head_refuses_the_start_naming_the_marker(tmp_path):
    project_root, run_id, _sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")
    marker = _write_marker(project_root, run_id, item)
    assert "sprint_head_before" not in json.loads(marker.read_text(encoding="utf-8"))

    result = _run(project_root, tmp_path, {item: BUILT, "final": [["step-done"]]})

    assert result.returncode == 1
    assert str(marker) in result.stderr and "sprint_head_before" in result.stderr
    assert "Traceback" not in result.stderr
    assert marker.exists() and _calls(tmp_path) == []


def test_a_protected_commit_on_the_sprint_branch_since_the_marker_refuses_the_start_and_keeps_the_marker(tmp_path):
    project_root, run_id, sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")
    marker = _write_marker(project_root, run_id, item, sprint_head_before=_head(sprint_worktree))
    with (sprint_worktree / ".ccpr-state" / "sneaky.txt").open("a", encoding="utf-8") as sneaky:
        sneaky.write("x\n")
    git(sprint_worktree, "add", ".ccpr-state/sneaky.txt")
    git(sprint_worktree, "commit", "-q", "-m", "chore(ccpr): looks like the engine")

    result = _run(project_root, tmp_path, {item: BUILT, "final": [["step-done"]]})

    assert result.returncode == 1
    assert "protected paths in the sprint worktree (.ccpr-state/sneaky.txt)" in result.stderr
    assert str(marker.name) in result.stderr
    assert marker.exists() and _calls(tmp_path) == []


def test_an_item_marker_whose_item_reads_done_without_a_merge_in_the_sprint_branch_refuses_the_start(tmp_path):
    project_root, run_id, sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")
    marker = _write_marker(project_root, run_id, item, sprint_head_before=_head(sprint_worktree))
    assert run_ccpr(project_root, "item", "set", item, "--state", "done").returncode == 0

    result = _run(project_root, tmp_path, {"final": [["step-done"]]})

    assert result.returncode == 1
    assert f"{item} is done but item/{item} is not merged into '{SPRINT_BRANCH}'" in result.stderr
    assert marker.exists() and _calls(tmp_path) == []


def test_an_item_marker_whose_item_reads_done_with_its_merge_in_the_sprint_branch_goes_on(tmp_path):
    project_root, run_id, sprint_worktree = _project(tmp_path)
    item = _item(project_root, "A")
    marker = _write_marker(project_root, run_id, item, sprint_head_before=_head(sprint_worktree))
    _merge_item_into(sprint_worktree, item)
    assert run_ccpr(project_root, "item", "set", item, "--state", "done").returncode == 0

    result = _run(project_root, tmp_path, {"final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    assert not marker.exists()


def test_the_recheck_refuses_a_dirty_sprint_worktree_and_keeps_the_marker(tmp_path):
    project_root, run_id, sprint_worktree = _project(tmp_path)
    marker = _write_marker(project_root, run_id, sprintrun.FINAL_SESSION, sprint_head_before=_head(sprint_worktree))
    (sprint_worktree / "stray.txt").write_text("x", encoding="utf-8")
    checkout = sprintrun.SprintWorktree(str(sprint_worktree), SPRINT_BRANCH)
    said = []

    with pytest.raises(sprintrun.RunnerRefusedError) as raised:
        sprintrun.recheck_unclean_end(
            project_root,
            json.loads(marker.read_text(encoding="utf-8")),
            marker,
            "main",
            SPRINT_NAME,
            None,
            said.append,
            sprint_worktree=checkout,
        )

    assert "sprint worktree" in str(raised.value) and "uncommitted changes" in str(raised.value)
    assert str(marker) in str(raised.value)
    assert marker.exists() and said == []


def test_the_recheck_of_a_marker_of_an_old_layout_run_needs_no_sprint_head(tmp_path):
    project_root, run_id = _legacy_project(tmp_path)
    item = _item(project_root, "A")
    marker = _write_marker(project_root, run_id, item)

    result = _run(project_root, tmp_path, {item: BUILT, "final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    assert "clean" in result.stdout and "sprint worktree" not in result.stdout
    assert not marker.exists()
    assert git(project_root, "log", "--merges", "--format=%s").count(f"({item})") == 1


def test_the_old_layout_still_merges_checks_and_parks_in_the_main_checkout(tmp_path):
    project_root, _run_id = _legacy_project(tmp_path)
    item = _item(project_root, "A")
    unmerged = _item(project_root, "B", priority="low")

    result = _run(project_root, tmp_path, {item: BUILT, unmerged: [], "final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    assert f"({item})" in git(project_root, "log", "--merges", "--format=%s")
    assert _state(project_root, unmerged) == "open"  # parked with a question, as before


def test_a_sprint_in_the_main_checkout_stops_on_a_done_item_without_a_merge_naming_its_branch(tmp_path):
    project_root, _run_id = _legacy_project(tmp_path)
    item = _item(project_root, "A")
    branch = git(project_root, "branch", "--show-current").strip()

    result = _run(project_root, tmp_path, {item: [["set-done"]], "final": [["step-done"]]})

    assert result.returncode == 1
    assert f"{item} is done but item/{item} is not merged into '{branch}'" in result.stdout


def test_a_sprint_in_the_main_checkout_parks_with_the_branch_it_was_merged_into(tmp_path):
    project_root, _run_id = _legacy_project(tmp_path)
    item = _item(project_root, "A")
    branch = git(project_root, "branch", "--show-current").strip()

    result = _run(project_root, tmp_path, {item: [["merge"]], "final": [["step-done"]]})

    assert result.returncode == 0, result.stdout + result.stderr
    body = json.loads(run_ccpr(project_root, "item", "show", item, "--json").stdout)["body"]
    assert f"branch item/{item} is merged into {branch}" in body


def test_the_recheck_of_a_sprint_in_the_main_checkout_looks_for_the_merge_there(tmp_path):
    project_root, run_id = _legacy_project(tmp_path)
    merged, unmerged = _item(project_root, "A"), _item(project_root, "B", priority="low")
    branch = git(project_root, "branch", "--show-current").strip()
    marker = _write_marker(project_root, run_id, unmerged)
    assert run_ccpr(project_root, "item", "set", unmerged, "--state", "done").returncode == 0

    refused = _run(project_root, tmp_path, {"final": [["step-done"]]})

    assert refused.returncode == 1
    assert f"{unmerged} is done but item/{unmerged} is not merged into '{branch}'" in refused.stderr
    assert marker.exists() and _calls(tmp_path) == []

    marker.unlink()
    marker = _write_marker(project_root, run_id, merged)
    _merge_item_into(project_root, merged)
    assert run_ccpr(project_root, "item", "set", merged, "--state", "done").returncode == 0
    assert run_ccpr(project_root, "item", "set", unmerged, "--state", "open").returncode == 0

    goes_on = _run(project_root, tmp_path, {"final": [["step-done"]]})

    assert goes_on.returncode == 0, goes_on.stdout + goes_on.stderr
    assert not marker.exists()


def test_a_sprint_in_the_main_checkout_does_not_take_a_merge_from_before_the_session_as_the_proof(tmp_path):
    project_root, _run_id = _legacy_project(tmp_path)
    item = _item(project_root, "A")
    _merge_item_into(project_root, item)

    result = _run(project_root, tmp_path, {item: [["set-done"]], "final": [["step-done"]]})

    assert result.returncode == 1
    assert f"{item} is done but item/{item} is not merged" in result.stdout
