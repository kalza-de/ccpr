"""Which sessions the local run-session record names: a session that acts on a run (`runs start`, `runs select`,
a command that changes the run, also with `--run`) is recorded for it; a session that only looked at the run
(`ccpr status`, `ccpr next`, a binding made by them) is not, so `ccpr runs measure` does not count its work.
"""

import json
import os

from _cli_engine_test_helpers import fake_installed_ccpr, make_project, run_ccpr
from ccpr.engine import bindings

STARTER = "starter-session"
WORKER = "worker-session"
LOOKER = "looker-session"


def _env(session):
    env = {k: v for k, v in os.environ.items() if k != "CCPR_SESSION_ID"}
    if session is not None:
        env["CCPR_SESSION_ID"] = session
    return env


def _start(root, session=None):
    started = run_ccpr(root, "runs", "start", "bugfix", "--json", env=_env(session))
    assert started.returncode == 0, started.stderr
    return json.loads(started.stdout)["run"]


def _recorded(root, run_id):
    return bindings.recorded_sessions(root, run_id)


def test_runs_start_records_its_session(tmp_path):
    root = make_project(tmp_path)

    run_id = _start(root, STARTER)

    assert _recorded(root, run_id) == [STARTER]


def test_runs_select_records_its_session(tmp_path):
    root = make_project(tmp_path)
    run_id = _start(root)

    selected = run_ccpr(root, "runs", "select", run_id, env=_env(WORKER))

    assert selected.returncode == 0, selected.stderr
    assert _recorded(root, run_id) == [WORKER]


def test_step_done_records_its_session(tmp_path):
    root = make_project(tmp_path)
    run_id = _start(root)

    done = run_ccpr(root, "step", "done", "investigate", env=_env(WORKER))

    assert done.returncode == 0, done.stderr
    assert _recorded(root, run_id) == [WORKER]


def test_step_done_records_a_session_that_ran_status_first(tmp_path):
    root = make_project(tmp_path)
    run_id = _start(root)
    assert run_ccpr(root, "status", env=_env(WORKER)).returncode == 0
    assert bindings.bound_run(root, WORKER) == run_id

    done = run_ccpr(root, "step", "done", "investigate", env=_env(WORKER))

    assert done.returncode == 0, done.stderr
    assert _recorded(root, run_id) == [WORKER]


def test_a_command_with_run_flag_records_its_session_and_binds_nothing(tmp_path):
    root = make_project(tmp_path)
    run_id = _start(root, STARTER)

    done = run_ccpr(root, "step", "done", "investigate", "--run", run_id, env=_env(WORKER))

    assert done.returncode == 0, done.stderr
    assert _recorded(root, run_id) == [STARTER, WORKER]
    assert bindings.bound_run(root, WORKER) is None


def test_a_command_without_a_session_id_records_nothing(tmp_path):
    root = make_project(tmp_path)
    run_id = _start(root)

    done = run_ccpr(root, "step", "done", "investigate", env=_env(None))

    assert done.returncode == 0, done.stderr
    assert _recorded(root, run_id) == []


def test_a_command_with_an_unsafe_session_id_works_and_records_nothing(tmp_path):
    root = make_project(tmp_path)
    run_id = _start(root)

    done = run_ccpr(root, "step", "done", "investigate", "--run", run_id, env=_env("bad id/.."))

    assert done.returncode == 0, done.stderr
    assert _recorded(root, run_id) == []


def test_a_refused_command_records_nothing(tmp_path):
    root = make_project(tmp_path)
    fake_installed_ccpr(root, "0.4.1")
    run_id = _start(root)
    fake_installed_ccpr(root, "0.4.0")

    refused = run_ccpr(root, "step", "done", "investigate", env=_env(WORKER))

    assert refused.returncode == 4, refused.stderr
    assert _recorded(root, run_id) == []


def test_status_and_next_bind_the_session_but_do_not_record_it(tmp_path):
    root = make_project(tmp_path)
    run_id = _start(root)

    status = run_ccpr(root, "status", env=_env(LOOKER))
    next_action = run_ccpr(root, "next", env=_env(LOOKER))

    assert status.returncode == 0 and next_action.returncode == 0, status.stderr + next_action.stderr
    assert bindings.bound_run(root, LOOKER) == run_id
    assert _recorded(root, run_id) == []


def test_next_with_a_run_flag_records_nothing(tmp_path):
    root = make_project(tmp_path)
    run_id = _start(root)

    result = run_ccpr(root, "next", "--run", run_id, env=_env(LOOKER))

    assert result.returncode == 0, result.stderr
    assert _recorded(root, run_id) == []


def test_a_command_still_works_when_the_record_cannot_be_written(tmp_path):
    root = make_project(tmp_path)
    run_id = _start(root)
    blocker = root / ".git" / "ccpr" / "run-sessions"
    blocker.parent.mkdir(parents=True, exist_ok=True)
    blocker.write_text("a file where the directory should be")

    done = run_ccpr(root, "step", "done", "investigate", env=_env(WORKER))

    assert done.returncode == 0, done.stderr
    assert done.stderr == ""
    assert _recorded(root, run_id) == []
