"""A run file is trusted only if it equals what `HEAD` holds (IC-122). A process
killed between the run-file write and its commit therefore leaves a file that
every engine read refuses with the way out named, and `git checkout` of that
file is all it takes to carry on.
"""

import json
import subprocess
import sys
import warnings

import pytest
from _cli_engine_test_helpers import git, make_project, run_ccpr
from ccpr.engine import integrity, runs

KILLED_AFTER_THE_WRITE = """
import os, sys
sys.path.insert(0, {scripts!r})
from ccpr.engine import gitops
gitops.commit_only = lambda *args, **kwargs: os._exit(137)  # the file is written, the commit never happens
from ccpr.cli import main
sys.exit(main({argv!r}))
"""


def _run_killed_before_the_commit(project_root, *argv):
    code = KILLED_AFTER_THE_WRITE.format(scripts=str(project_root / ".ccpr" / "scripts"), argv=list(argv))
    return subprocess.run([sys.executable, "-c", code], cwd=str(project_root), capture_output=True, text=True)


def _started_run(tmp_path):
    project_root = make_project(tmp_path)
    started = run_ccpr(project_root, "runs", "start", "bugfix", "--json")
    assert started.returncode == 0, started.stderr
    return project_root, json.loads(started.stdout)["run"]


def _run_file(run_id):
    return f".ccpr-state/runs/{run_id}.md"


@pytest.mark.parametrize(
    "command",
    [("step", "done", "investigate")],
    ids=["step-done"],
)
def test_a_command_killed_between_the_write_and_the_commit_locks_the_run_with_the_fix_named_and_checkout_unlocks_it(
    tmp_path, command
):
    project_root, run_id = _started_run(tmp_path)

    killed = _run_killed_before_the_commit(project_root, *command)

    assert killed.returncode == 137, killed.stderr
    assert git(project_root, "status", "--porcelain", "--", ".ccpr-state/runs").strip() == f"M {_run_file(run_id)}"
    with pytest.raises(runs.RunTamperedError) as excinfo:
        runs.load_run(project_root, run_id)
    assert f"git checkout -- {_run_file(run_id)}" in str(excinfo.value)
    assert run_ccpr(project_root, "status").returncode != 0

    git(project_root, "checkout", "--", _run_file(run_id))

    assert runs.load_run(project_root, run_id).steps_done == []
    commits_before = git(project_root, "rev-list", "--count", "HEAD")
    retried = run_ccpr(project_root, *command)
    assert retried.returncode == 0, retried.stderr
    assert int(git(project_root, "rev-list", "--count", "HEAD")) == int(commits_before) + 1
    assert runs.load_run(project_root, run_id).steps_done == ["investigate"]


def test_a_start_killed_between_the_write_and_the_commit_leaves_an_uncommitted_run_file_that_is_refused_and_says_so(tmp_path):
    project_root = make_project(tmp_path)

    killed = _run_killed_before_the_commit(project_root, "runs", "start", "bugfix")

    assert killed.returncode == 137, killed.stderr
    [run_file] = (project_root / ".ccpr-state" / "runs").glob("*.md")
    with pytest.raises(runs.RunTamperedError, match="is not committed"):
        runs.load_run(project_root, run_file.stem)


def test_a_run_file_edited_by_hand_and_not_committed_is_refused(tmp_path):
    project_root, run_id = _started_run(tmp_path)
    path = project_root / _run_file(run_id)
    path.write_text(path.read_text().replace("gate_attempts: 0", "gate_attempts: 2"))

    with pytest.raises(runs.RunTamperedError, match="differs from the last commit"):
        runs.load_run(project_root, run_id)


def test_a_run_file_committed_by_hand_loads_with_the_unverified_commit_warning(tmp_path):
    project_root, run_id = _started_run(tmp_path)
    path = project_root / _run_file(run_id)
    path.write_text(path.read_text().replace("gate_attempts: 0", "gate_attempts: 2"))
    git(project_root, "commit", "-q", "-m", "wip", "--", _run_file(run_id))

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        state = runs.load_run(project_root, run_id)

    assert state.gate_attempts == 2
    assert [w.category for w in caught if issubclass(w.category, integrity.UnverifiedRunCommitWarning)]


KILLED_BEFORE_THE_MIRROR = """
import os, sys
sys.path.insert(0, {scripts!r})
from ccpr.engine import runs
runs._mirror_close = lambda *args, **kwargs: os._exit(137)  # the close is committed, the tracker never hears of it
from ccpr.cli import main
sys.exit(main({argv!r}))
"""


def test_a_close_killed_between_its_commit_and_the_tracker_mirror_names_the_item_and_the_mirror_in_git_log(tmp_path):
    project_root = make_project(tmp_path)
    added = run_ccpr(project_root, "item", "add", "--title", "t", "--type", "task", "--priority", "medium", "--json")
    item = json.loads(added.stdout)["fields"]["id"]
    started = run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", item, "--json")
    assert started.returncode == 0, started.stderr
    run_id = json.loads(started.stdout)["run"]
    assert run_ccpr(project_root, "step", "done", "investigate").returncode == 0
    assert run_ccpr(project_root, "outcome", "not_reproducible").returncode == 0
    code = KILLED_BEFORE_THE_MIRROR.format(
        scripts=str(project_root / ".ccpr" / "scripts"), argv=["gate-manual", "--judge", "exit[0]=pass"]
    )

    killed = subprocess.run([sys.executable, "-c", code], cwd=str(project_root), capture_output=True, text=True)

    assert killed.returncode == 137, killed.stderr
    assert runs.load_run(project_root, run_id).status == "closed"
    body = git(project_root, "log", "-1", "--format=%B")
    assert f"work-item: {item}" in body
    assert "mirror: open" in body
    assert git(project_root, "status", "--porcelain", "--", ".ccpr-state/runs") == ""
    shown = json.loads(run_ccpr(project_root, "item", "show", item, "--json").stdout)
    assert shown["fields"]["state"] == "in-progress"  # the lost mirror, readable from the commit above


KILLED_BEFORE_THE_LINK = """
import os, sys
sys.path.insert(0, {scripts!r})
os.link = lambda *args, **kwargs: os._exit(137)  # the run content is on disk in a temp file, the run file never appears
from ccpr.cli import main
sys.exit(main({argv!r}))
"""


def test_a_start_killed_before_its_run_file_exists_leaves_no_run_file_and_a_new_start_works(tmp_path):
    project_root = make_project(tmp_path)
    code = KILLED_BEFORE_THE_LINK.format(
        scripts=str(project_root / ".ccpr" / "scripts"), argv=["runs", "start", "bugfix"]
    )

    killed = subprocess.run([sys.executable, "-c", code], cwd=str(project_root), capture_output=True, text=True)

    assert killed.returncode == 137, killed.stderr
    assert list((project_root / ".ccpr-state" / "runs").glob("*.md")) == []
    assert runs.list_open(project_root).runs == []
    assert run_ccpr(project_root, "runs", "start", "bugfix").returncode == 0


KILLED_BEFORE_THE_START_MIRROR = """
import os, sys
sys.path.insert(0, {scripts!r})
from ccpr.engine import runs
runs._mirror_in_progress = lambda *args, **kwargs: os._exit(137)  # the run is committed, the item never moves
from ccpr.cli import main
sys.exit(main({argv!r}))
"""


def test_status_names_the_lost_tracker_mirror_of_a_start_killed_after_its_commit_and_the_fix(tmp_path):
    project_root = make_project(tmp_path)
    added = run_ccpr(project_root, "item", "add", "--title", "t", "--type", "task", "--priority", "medium", "--json")
    item = json.loads(added.stdout)["fields"]["id"]
    code = KILLED_BEFORE_THE_START_MIRROR.format(
        scripts=str(project_root / ".ccpr" / "scripts"), argv=["runs", "start", "bugfix", "--work-item", item]
    )

    killed = subprocess.run([sys.executable, "-c", code], cwd=str(project_root), capture_output=True, text=True)

    assert killed.returncode == 137, killed.stderr
    status = run_ccpr(project_root, "status")
    assert status.returncode == 0, status.stderr
    assert f"work item {item} is" in status.stdout
    assert "not in-progress" in status.stdout
    assert f"ccpr item set {item} --state in-progress" in status.stdout


def test_status_stays_quiet_when_the_start_mirror_happened(tmp_path):
    project_root = make_project(tmp_path)
    added = run_ccpr(project_root, "item", "add", "--title", "t", "--type", "task", "--priority", "medium", "--json")
    item = json.loads(added.stdout)["fields"]["id"]
    assert run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", item).returncode == 0

    status = run_ccpr(project_root, "status")

    assert status.returncode == 0, status.stderr
    assert "not in-progress" not in status.stdout


def test_status_gives_no_mirror_notice_for_an_item_that_was_moved_on_purpose(tmp_path):
    project_root = make_project(tmp_path)
    added = run_ccpr(project_root, "item", "add", "--title", "t", "--type", "task", "--priority", "medium", "--json")
    item = json.loads(added.stdout)["fields"]["id"]
    assert run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", item).returncode == 0
    assert run_ccpr(project_root, "item", "set", item, "--state", "done").returncode == 0

    status = run_ccpr(project_root, "status")

    assert status.returncode == 0, status.stderr
    assert "interrupted" not in status.stdout


def test_an_unreadable_login_does_not_crash_the_mirror_notice_and_an_item_held_by_someone_else_gets_none():
    from types import SimpleNamespace

    from ccpr.commands import status_cmd
    from ccpr.engine import workitems

    def provider(login):
        def acting_login():
            if isinstance(login, Exception):
                raise login
            return login

        return SimpleNamespace(acting_login=acting_login)

    open_run = SimpleNamespace(status="open")
    item = SimpleNamespace(fields=SimpleNamespace(id="X-1", state="open"), assignee=None)
    held = SimpleNamespace(fields=SimpleNamespace(id="X-1", state="open"), assignee="Bob")

    assert "ccpr item set X-1 --state in-progress" in status_cmd._mirror_notice(
        open_run, item, provider(workitems.WorkItemError("bad credentials file"))
    )
    assert status_cmd._mirror_notice(open_run, held, provider("alice")) is None
    assert status_cmd._mirror_notice(open_run, held, provider("bob")) is not None


def test_the_mirror_notice_also_fires_for_a_ready_item_the_start_did_not_move_on():
    from types import SimpleNamespace

    from ccpr.commands import status_cmd

    provider = SimpleNamespace(acting_login=lambda: None)
    ready = SimpleNamespace(fields=SimpleNamespace(id="X-1", state="ready"), assignee=None)

    notice = status_cmd._mirror_notice(SimpleNamespace(status="open"), ready, provider)

    assert "X-1 is ready, not in-progress" in notice
