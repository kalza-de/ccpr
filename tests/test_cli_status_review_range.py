"""The review range of a run through the real CLI (`ccpr status`): the commits that are the run's own.
A run without a worktree keeps `run_base..HEAD`; a run in a worktree reviews `<integration>..run/<run id>`,
so what other runs land on the integration branch, or a pull brings in, is not in it (ADR 0013, cases 1 and 2).
"""

import json
from types import SimpleNamespace

import pytest

from ccpr.commands import status_cmd
from ccpr.engine import worktrees

from _cli_engine_test_helpers import git, run_ccpr
from _run_worktree_test_helpers import project as _project, start as _start, worktree_of as _wt


WAY_OUT_SUFFIX = " (for example `git switch main` in the main checkout)"


def _commit_in(tree, name):
    (tree / name).write_text(f"{name}\n", encoding="utf-8")
    git(tree, "add", name)
    git(tree, "commit", "-q", "-m", f"add {name}")


def _range(root, run_id):
    result = run_ccpr(root, "status", "--run", run_id, "--json")
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["review_range"]


def _subjects(root, review_range):
    out = git(root, "log", "--format=%s", f"{review_range['base']}..{review_range['head']}")
    return out.splitlines()


def test_a_run_without_a_worktree_keeps_run_base_to_head(tmp_path):
    root = _project(tmp_path)
    started = _start(root, "plain")
    _commit_in(root, "own.txt")

    review_range = _range(root, started["run"])

    assert review_range == {"base": started["run_base"], "head": "HEAD"}
    assert _subjects(root, review_range) == ["add own.txt", f"chore(ccpr): {started['run']} start"]


def test_a_run_in_a_worktree_reviews_its_own_branch_against_the_integration_branch(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root)["run"]
    _commit_in(_wt(root, run_id), "own.txt")

    review_range = _range(root, run_id)

    assert review_range == {"base": "refs/heads/main", "head": f"refs/heads/run/{run_id}"}
    assert _subjects(root, review_range) == ["add own.txt"]


def test_another_run_landing_on_the_integration_branch_in_between_is_not_in_the_range(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root)["run"]
    _commit_in(_wt(root, run_id), "own.txt")
    other = _start(root, "plain")["run"]
    _commit_in(root, "other-runs-code.txt")
    git(root, "commit", "--allow-empty", "-q", "-m", f"chore(ccpr): {other} close")

    review_range = _range(root, run_id)

    assert _subjects(root, review_range) == ["add own.txt"]
    diff = git(root, "diff", "--name-only", f"{review_range['base']}...{review_range['head']}").split()
    assert diff == ["own.txt"]


def test_a_pull_of_the_integration_branch_during_the_run_is_not_in_the_range(tmp_path):
    root = _project(tmp_path)
    origin = tmp_path / "origin.git"
    git(tmp_path, "clone", "-q", "--bare", str(root), str(origin))
    git(root, "remote", "add", "origin", str(origin))
    run_id = _start(root)["run"]
    _commit_in(_wt(root, run_id), "own.txt")
    git(root, "push", "-q", "origin", "main")
    other_clone = tmp_path / "other-clone"
    git(tmp_path, "clone", "-q", str(origin), str(other_clone))
    git(other_clone, "config", "user.email", "o@example.com")
    git(other_clone, "config", "user.name", "O")
    _commit_in(other_clone, "pulled.txt")
    git(other_clone, "push", "-q", "origin", "HEAD:main")
    git(root, "pull", "-q", "--ff-only", "origin", "main")

    review_range = _range(root, run_id)

    assert (root / "pulled.txt").exists()
    assert _subjects(root, review_range) == ["add own.txt"]


def test_status_prints_the_range_in_plain_output_right_after_the_worktree_line(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root)["run"]

    lines = run_ccpr(root, "status", "--run", run_id).stdout.splitlines()

    index = next(i for i, line in enumerate(lines) if line.startswith("worktree:"))
    assert lines[index + 1] == f"review range: refs/heads/main..refs/heads/run/{run_id}"


def test_status_prints_the_range_of_a_run_without_a_worktree_as_run_base_to_head(tmp_path):
    root = _project(tmp_path)
    started = _start(root, "plain")

    lines = run_ccpr(root, "status", "--run", started["run"]).stdout.splitlines()

    index = next(i for i, line in enumerate(lines) if line.startswith("run base:"))
    assert lines[index + 1] == f"review range: {started['run_base']}..HEAD"


def _run_without_run_base(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root, "plain")["run"]
    state_file = root / ".ccpr-state" / "runs" / f"{run_id}.md"
    state_file.write_text(
        "\n".join(line for line in state_file.read_text(encoding="utf-8").splitlines() if "run_base" not in line)
        + "\n",
        encoding="utf-8",
    )
    return root, run_id


def test_status_prints_none_for_the_range_base_of_a_run_without_a_run_base(tmp_path):
    root, run_id = _run_without_run_base(tmp_path)

    lines = run_ccpr(root, "status", "--run", run_id).stdout.splitlines()

    assert "run base: (none)" in lines
    assert "review range: (none)..HEAD" in lines


def test_status_json_has_a_null_range_base_for_a_run_without_a_run_base(tmp_path):
    root, run_id = _run_without_run_base(tmp_path)

    assert _range(root, run_id) == {"base": None, "head": "HEAD"}


def _undeterminable(root, run_id):
    """`status --json` and plain `status` of a run whose range cannot be determined: both exit 0."""
    as_json = run_ccpr(root, "status", "--run", run_id, "--json")
    plain = run_ccpr(root, "status", "--run", run_id)
    assert as_json.returncode == 0, as_json.stderr
    assert plain.returncode == 0, plain.stderr
    return json.loads(as_json.stdout), plain.stdout


def _way_out_command(message, placeholder, replacement):
    """The first backticked command of `message`, with its placeholder filled in."""
    command = message.split("`")[1]
    assert placeholder in command
    return command.replace(placeholder, replacement)


def _break_the_main_checkout(root, how):
    if how == "detached":
        git(root, "checkout", "-q", "--detach")
    else:
        git(root, "checkout", "-q", "-b", how)


@pytest.mark.parametrize(
    ("how", "reason"),
    [
        ("detached", "detached HEAD"),
        ("run/other", "branch run/other checked out"),
        ("item/IC-1", "branch item/IC-1 checked out"),
    ],
)
def test_status_of_a_worktree_run_shows_everything_else_when_the_main_checkout_is_not_on_the_integration_branch(
    tmp_path, how, reason
):
    root = _project(tmp_path)
    run_id = _start(root)["run"]
    _break_the_main_checkout(root, how)

    payload, plain = _undeterminable(root, run_id)

    assert payload["review_range"] is None
    assert reason in payload["review_range_error"]
    assert payload["run"] == run_id and payload["worktree"] == str(_wt(root, run_id))
    assert f"review range: cannot be determined -- {payload['review_range_error']}" in plain.splitlines()
    assert f"run: {run_id}" in plain and "status: open" in plain


@pytest.mark.parametrize("how", ["detached", "run/other", "item/IC-1"])
def test_the_way_out_named_for_the_main_checkout_makes_the_range_determinable_again(tmp_path, how):
    root = _project(tmp_path)
    run_id = _start(root)["run"]
    _break_the_main_checkout(root, how)
    message = _undeterminable(root, run_id)[0]["review_range_error"]

    assert message.endswith(WAY_OUT_SUFFIX)
    assert "<integration branch>" not in message
    command = message.split("`")[1]
    assert command == "git switch main"
    git(root, *command.split()[1:])

    assert _range(root, run_id) == {"base": "refs/heads/main", "head": f"refs/heads/run/{run_id}"}


def test_status_of_a_worktree_run_shows_everything_else_when_the_run_branch_is_gone(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root)["run"]
    git(root, "worktree", "remove", "--force", str(_wt(root, run_id)))
    git(root, "branch", "-D", f"run/{run_id}")

    payload, plain = _undeterminable(root, run_id)

    assert payload["review_range"] is None
    assert f"run/{run_id}" in payload["review_range_error"] and "does not exist" in payload["review_range_error"]
    assert "git switch" not in payload["review_range_error"]
    assert f"review range: cannot be determined -- {payload['review_range_error']}" in plain.splitlines()
    assert payload["run"] == run_id


def test_the_way_out_named_for_a_missing_run_branch_restores_the_range(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root)["run"]
    _commit_in(_wt(root, run_id), "own.txt")
    tip = git(root, "rev-parse", f"run/{run_id}").strip()
    git(root, "worktree", "remove", "--force", str(_wt(root, run_id)))
    git(root, "branch", "-D", f"run/{run_id}")
    message = _undeterminable(root, run_id)[0]["review_range_error"]

    command = _way_out_command(message, "<last commit of the run>", tip)
    git(root, *command.split()[1:])

    assert _subjects(root, _range(root, run_id)) == ["add own.txt"]


def test_a_determinable_range_has_no_error_field_and_a_run_without_a_worktree_is_unaffected_by_the_checkout(tmp_path):
    root = _project(tmp_path)
    worktree_run = _start(root)["run"]
    assert "review_range_error" not in json.loads(run_ccpr(root, "status", "--run", worktree_run, "--json").stdout)
    plain_run = _start(root, "plain")["run"]
    git(root, "checkout", "-q", "--detach")

    payload, text = _undeterminable(root, plain_run)

    assert payload["review_range"]["head"] == "HEAD" and "review_range_error" not in payload
    assert "cannot be determined" not in text


def test_status_of_a_worktree_run_names_the_integration_branch_whatever_it_is_called(tmp_path):
    root = _project(tmp_path)
    git(root, "checkout", "-q", "-b", "develop")
    run_id = _start(root)["run"]

    assert _range(root, run_id)["base"] == "refs/heads/develop"


def _on_a_branch_without_the_runs_start(root, run_id):
    """Switch the main checkout to an ordinary branch of other history (the files stay, so the run file is
    still there) that does not contain the run's start commit."""
    run_base = git(root, "rev-parse", f"run/{run_id}").strip()
    git(root, "checkout", "-q", "--orphan", "older")
    git(root, "commit", "-q", "-m", "squashed")
    return run_base


def _warning_text(root, run_base):
    return (
        f"the main checkout is on branch older, which does not contain the run's start commit {run_base} -- "
        "the review range then also holds commits that are not this run's; switch back to the branch the run "
        "started from (for example `git switch main` in the main checkout) or confirm this range"
    )


def test_status_warns_when_the_integration_branch_does_not_contain_the_runs_start(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root)["run"]
    run_base = _on_a_branch_without_the_runs_start(root, run_id)

    as_json = run_ccpr(root, "status", "--run", run_id, "--json")
    plain = run_ccpr(root, "status", "--run", run_id)

    assert as_json.returncode == 0 and plain.returncode == 0
    payload = json.loads(as_json.stdout)
    assert payload["review_range_warning"] == _warning_text(root, run_base)
    assert payload["review_range"] == {"base": "refs/heads/older", "head": f"refs/heads/run/{run_id}"}
    lines = plain.stdout.splitlines()
    index = lines.index(f"review range: refs/heads/older..refs/heads/run/{run_id}")
    assert lines[index + 1] == f"review range warning: {_warning_text(root, run_base)}"


def test_the_way_out_named_by_the_warning_makes_it_disappear(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root)["run"]
    _on_a_branch_without_the_runs_start(root, run_id)
    message = json.loads(run_ccpr(root, "status", "--run", run_id, "--json").stdout)["review_range_warning"]

    command = message.split("`")[1]
    assert command == "git switch main"
    git(root, *command.split()[1:])

    payload = json.loads(run_ccpr(root, "status", "--run", run_id, "--json").stdout)
    assert "review_range_warning" not in payload
    assert not any(
        line.startswith("review range warning")
        for line in run_ccpr(root, "status", "--run", run_id).stdout.splitlines()
    )


def test_a_worktree_run_on_its_own_integration_branch_has_no_warning_even_after_another_commit_landed(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root)["run"]
    _commit_in(root, "landed.txt")

    payload = json.loads(run_ccpr(root, "status", "--run", run_id, "--json").stdout)
    plain = run_ccpr(root, "status", "--run", run_id).stdout

    assert "review_range_warning" not in payload
    assert "review range warning" not in plain


def test_a_run_without_a_worktree_has_no_warning_when_the_checkout_is_off_its_start(tmp_path):
    root = _project(tmp_path)
    started = _start(root, "plain")
    run_id, run_base = started["run"], started["run_base"]
    git(root, "checkout", "-q", "--orphan", "older")
    git(root, "commit", "-q", "-m", "squashed")

    payload = json.loads(run_ccpr(root, "status", "--run", run_id, "--json").stdout)
    plain = run_ccpr(root, "status", "--run", run_id).stdout

    assert payload["run_base"] == run_base
    assert "review_range_warning" not in payload and "review range warning" not in plain


def test_an_undeterminable_range_has_no_warning(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root)["run"]
    _on_a_branch_without_the_runs_start(root, run_id)
    git(root, "checkout", "-q", "--detach")

    payload, plain = _undeterminable(root, run_id)

    assert payload["review_range"] is None and "review_range_warning" not in payload
    assert "review range warning" not in plain


def test_status_prints_the_warning_without_terminal_control_characters(tmp_path, monkeypatch, capsys):
    root = _project(tmp_path)
    run_id = _start(root)["run"]
    monkeypatch.setattr(worktrees, "review_range_warning", lambda *args: "warn\x1b[31m red\x07")

    exit_code = status_cmd.run(["--project", str(root), "--run", run_id])

    out = capsys.readouterr().out
    assert exit_code == 0
    assert "review range warning: warn" in out
    assert "\x1b" not in out and "\x07" not in out


def _clone_with_only_the_remote_run_branch(tmp_path, run_id, root):
    """A bare `origin` holding `main` and `run/<run id>` of `root`, and a clone of it that has the remote-tracking
    branch `origin/run/<run id>` but no local `run/<run id>` branch."""
    origin = tmp_path / "origin.git"
    git(tmp_path, "clone", "-q", "--bare", str(root), str(origin))
    git(root, "remote", "add", "origin", str(origin))
    git(root, "push", "-q", "origin", "main", f"run/{run_id}")
    clone = tmp_path / "receiving-clone"
    git(tmp_path, "clone", "-q", str(origin), str(clone))
    assert "run/" not in git(clone, "branch", "--list", "run/*")
    return clone


def test_missing_local_run_branch_with_remote_tracking_names_take_over(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root)["run"]
    clone = _clone_with_only_the_remote_run_branch(tmp_path, run_id, root)

    payload, plain = _undeterminable(clone, run_id)

    assert payload["review_range"] is None
    assert f"`ccpr runs take-over {run_id}`" in payload["review_range_error"]
    assert f"origin/run/{run_id}" in payload["review_range_error"]
    assert "git reflog" not in payload["review_range_error"]
    assert f"review range: cannot be determined -- {payload['review_range_error']}" in plain.splitlines()


def test_missing_run_branch_without_remote_keeps_reflog_way_out(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root)["run"]
    origin = tmp_path / "origin.git"
    git(tmp_path, "clone", "-q", "--bare", str(root), str(origin))
    git(root, "remote", "add", "origin", str(origin))
    git(root, "worktree", "remove", "--force", str(_wt(root, run_id)))
    git(root, "branch", "-D", f"run/{run_id}")

    message = _undeterminable(root, run_id)[0]["review_range_error"]

    assert "`git reflog` lists the commit" in message
    assert "take-over" not in message


def test_sprint_branch_missing_never_names_take_over(tmp_path):
    root = _project(tmp_path)
    origin = tmp_path / "origin.git"
    git(tmp_path, "clone", "-q", "--bare", str(root), str(origin))
    git(root, "remote", "add", "origin", str(origin))
    git(root, "branch", "sprint/alpha")
    git(root, "push", "-q", "origin", "sprint/alpha")
    git(root, "fetch", "-q", "origin")
    git(root, "branch", "-D", "sprint/alpha")
    state = SimpleNamespace(run="change-0001", run_base=None, worktree=False, sprint_worktree=True, sprint="alpha")

    with pytest.raises(worktrees.RunBranchMissingError) as raised:
        worktrees.review_range(root, state)

    assert "git reflog" in str(raised.value)
    assert "take-over" not in str(raised.value)
