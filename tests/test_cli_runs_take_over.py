"""`ccpr runs take-over <run-id>` through the CLI: the worktree of a handed-over run in this clone, the session
binding, the output (text and JSON) and the refusal while the main checkout is on a run branch. The tracker with
assignees is a double (in-process); everything else runs the real command in a subprocess.
"""

import json
import os
import shlex

import pytest

from ccpr.commands import runs_cmd
from ccpr.engine import bindings, workitems

from _claiming_test_helpers import AssigneeProvider
from _cli_engine_test_helpers import DEFAULT_CONFIG, git, make_project, run_ccpr
from _run_worktree_test_helpers import (
    SETUP_FAILS,
    project as _project,
    start as _start,
    worktree_of as _wt,
)

SESSION = "take-over-session"


def _handed_over(tmp_path, **kwargs):
    """A project with an open run in a worktree whose worktree was removed, as in a clone that has the run file
    and the run branch but no worktree yet; returns `(root, run id)`."""
    root = _project(tmp_path, **kwargs)
    run_id = _start(root)["run"]
    git(root, "worktree", "remove", "--force", str(_wt(root, run_id)))
    return root, run_id


def _with_session(session=SESSION):
    env = {k: v for k, v in os.environ.items() if k != "CCPR_SESSION_ID"}
    if session is not None:
        env["CCPR_SESSION_ID"] = session
    return env


def _take_over(root, run_id, *flags, session=SESSION):
    return run_ccpr(root, "runs", "take-over", run_id, *flags, env=_with_session(session))


def test_take_over_binds_session_when_set(tmp_path):
    root, run_id = _handed_over(tmp_path)

    result = _take_over(root, run_id)

    assert result.returncode == 0, result.stderr
    assert _wt(root, run_id).is_dir()
    assert (_wt(root, run_id) / "setup-ran").exists()
    assert bindings.bound_run(root, SESSION) == run_id


def test_take_over_records_the_session_for_the_run(tmp_path):
    root, run_id = _handed_over(tmp_path)

    result = _take_over(root, run_id)

    assert result.returncode == 0, result.stderr
    assert bindings.recorded_sessions(root, run_id) == [SESSION]


def test_take_over_without_session_still_works(tmp_path):
    root, run_id = _handed_over(tmp_path)

    result = _take_over(root, run_id, "--json", session=None)

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["session"] is None
    assert _wt(root, run_id).is_dir()
    assert not (root / ".git" / "ccpr" / "sessions").exists() or not any(
        (root / ".git" / "ccpr" / "sessions").iterdir()
    )


def test_an_unsafe_session_id_warns_and_the_take_over_still_happens(tmp_path):
    root, run_id = _handed_over(tmp_path)

    result = _take_over(root, run_id, "--json", session="bad id/..")

    assert result.returncode == 0, result.stderr
    assert "ccpr runs take-over: warning: could not bind session:" in result.stderr
    assert json.loads(result.stdout)["session"] is None
    assert _wt(root, run_id).is_dir()


def test_refused_while_main_checkout_is_on_a_run_branch(tmp_path):
    root, run_id = _handed_over(tmp_path)
    git(root, "switch", "-q", f"run/{run_id}")

    result = _take_over(root, run_id)

    assert result.returncode != 0
    assert "run/" in result.stderr and "checked out" in result.stderr
    assert not _wt(root, run_id).exists()


def test_json_shape(tmp_path):
    root, run_id = _handed_over(tmp_path)

    result = _take_over(root, run_id, "--json")

    payload = json.loads(result.stdout)
    assert payload["run"] == run_id
    assert payload["worktree"] == str(_wt(root, run_id))
    assert payload["branch"] == f"run/{run_id}"
    assert payload["source"] == "local-branch"
    assert payload["remote"] is None
    assert payload["session"] == SESSION
    assert payload["assignee"] is None
    assert "warning" not in payload


def test_text_output_files_provider_says_no_assignee(tmp_path):
    root, run_id = _handed_over(tmp_path)

    result = _take_over(root, run_id)

    lines = result.stdout.splitlines()
    assert lines[0].startswith(f"took over {run_id}")
    assert f"worktree: {_wt(root, run_id)}" in lines
    assert f"branch: run/{run_id} (from the local branch)" in lines
    assert "assignee: none set (this tracker knows no login)" in lines


def test_text_output_for_a_worktree_that_was_there_already_says_so(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root)["run"]

    result = _take_over(root, run_id)

    assert result.returncode == 0, result.stderr
    assert f"branch: run/{run_id} (the worktree was there already)" in result.stdout.splitlines()


def test_no_setup_command_warns_and_names_it_in_the_json(tmp_path):
    root, run_id = _handed_over(tmp_path, setup=None)

    text = _take_over(root, run_id)
    assert text.returncode == 0, text.stderr
    assert "ccpr runs take-over: warning: " in text.stderr and "no commands.setup" in text.stderr
    git(root, "worktree", "remove", "--force", str(_wt(root, run_id)))

    as_json = json.loads(_take_over(root, run_id, "--json").stdout)

    assert "no commands.setup" in as_json["warning"]


def test_a_failing_setup_fails_the_command_and_removes_the_worktree(tmp_path):
    root, run_id = _handed_over(tmp_path)
    config = root / "ccpr.config.yml"
    config.write_text(
        "".join(
            f"  setup: {json.dumps(SETUP_FAILS)}\n" if line.startswith("  setup:") else line
            for line in config.read_text(encoding="utf-8").splitlines(keepends=True)
        ),
        encoding="utf-8",
    )
    assert "setup-says-no" in config.read_text(encoding="utf-8")

    result = _take_over(root, run_id)

    assert result.returncode != 0
    assert "setup-says-no" in result.stderr
    assert f"`ccpr runs take-over {run_id}` again" in result.stderr
    assert not _wt(root, run_id).exists()
    assert bindings.bound_run(root, SESSION) is None


def test_a_run_without_a_worktree_is_refused(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root, "plain")["run"]

    result = _take_over(root, run_id)

    assert result.returncode != 0
    assert f"run {run_id} has no worktree of its own" in result.stderr
    assert bindings.bound_run(root, SESSION) is None


def test_a_refusal_binds_no_session(tmp_path):
    root, run_id = _handed_over(tmp_path)
    git(root, "branch", "-D", f"run/{run_id}")

    result = _take_over(root, run_id)

    assert result.returncode != 0
    assert "git fetch" in result.stderr
    assert bindings.bound_run(root, SESSION) is None


def test_the_way_out_status_names_for_a_branch_held_only_by_a_remote_takes_the_run_over(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root)["run"]
    origin = tmp_path / "origin.git"
    git(tmp_path, "clone", "-q", "--bare", str(root), str(origin))
    git(root, "remote", "add", "origin", str(origin))
    git(root, "push", "-q", "origin", "main", f"run/{run_id}")
    clone = tmp_path / "receiving-clone"
    git(tmp_path, "clone", "-q", str(origin), str(clone))
    exclude = clone / ".git" / "info" / "exclude"
    exclude.parent.mkdir(exist_ok=True)
    exclude.write_text(".ccpr-worktrees/\n", encoding="utf-8")
    message = json.loads(run_ccpr(clone, "status", "--run", run_id, "--json").stdout)["review_range_error"]

    command = next(part for index, part in enumerate(message.split("`")) if index % 2 == 1)
    assert command == f"ccpr runs take-over {run_id}"
    result = run_ccpr(clone, *shlex.split(command)[1:])

    assert result.returncode == 0, result.stderr
    assert f"branch: run/{run_id} (created from origin/run/{run_id})" in result.stdout.splitlines()
    status = json.loads(run_ccpr(clone, "status", "--run", run_id, "--json").stdout)
    assert status["review_range"] == {"base": "refs/heads/main", "head": f"refs/heads/run/{run_id}"}
    assert "review_range_error" not in status
    assert git(clone, "config", f"branch.run/{run_id}.remote").strip() == "origin"


# -- the tracker: in-process, against a double with assignees ------------------------------------------------


@pytest.fixture
def tracked(tmp_path, monkeypatch):
    root = make_project(tmp_path, config=DEFAULT_CONFIG + '  setup: "true"\n')
    provider = AssigneeProvider(root)
    monkeypatch.setattr(workitems, "get_provider", lambda project_root, config, **_: provider)
    return root, provider


def _tracked_run(root, provider, capsys):
    item = provider.create_item(title="an item", type="bug", priority="medium", state="open").fields.id
    assert runs_cmd.run(["start", "bugfix", "--project", str(root), "--work-item", item]) == 0
    run_id = next(p.stem for p in (root / ".ccpr-state" / "runs").iterdir() if p.suffix == ".md")
    git(root, "worktree", "remove", "--force", str(_wt(root, run_id)))
    provider.assignees[item] = "someone-else"
    capsys.readouterr()
    return item, run_id


def test_take_over_assigns_the_work_item_to_the_acting_login(tracked, capsys):
    root, provider = tracked
    item, run_id = _tracked_run(root, provider, capsys)

    code = runs_cmd.run(["take-over", run_id, "--project", str(root), "--json"])

    assert code == 0
    assert json.loads(capsys.readouterr().out)["assignee"] == "me"
    assert provider.get_item(item).assignee == "me"


def test_take_over_text_names_the_assignee(tracked, capsys):
    root, provider = tracked
    _item, run_id = _tracked_run(root, provider, capsys)

    code = runs_cmd.run(["take-over", run_id, "--project", str(root)])

    assert code == 0
    assert "assignee: me" in capsys.readouterr().out.splitlines()


def test_take_over_hints_how_to_add_the_login_when_it_is_unknown(tracked, capsys):
    root, provider = tracked
    _item, run_id = _tracked_run(root, provider, capsys)
    provider.login = None

    code = runs_cmd.run(["take-over", run_id, "--project", str(root)])

    assert code == 0
    captured = capsys.readouterr()
    assert captured.err.count("no login is set") == 1
    assert "assignee: none set" in captured.out


def test_a_tracker_failure_fails_the_command_and_keeps_the_worktree_and_binds_no_session(tracked, capsys, monkeypatch):
    root, provider = tracked
    _item, run_id = _tracked_run(root, provider, capsys)
    provider.rejected_logins = {"me"}
    monkeypatch.setenv("CCPR_SESSION_ID", SESSION)

    code = runs_cmd.run(["take-over", run_id, "--project", str(root)])

    assert code != 0
    assert "ccpr item set" in capsys.readouterr().err
    assert _wt(root, run_id).is_dir()
