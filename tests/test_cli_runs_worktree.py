"""A recipe with `worktree: true` through the real CLI: `ccpr runs start`, `ccpr runs`,
`ccpr status` and the refusal of a main checkout on a `run/*` branch.
"""

import json
from pathlib import Path

from ccpr import cli
from ccpr.engine import runs as runs_mod

from _cli_engine_test_helpers import git, run_ccpr, use_copy_data
from _run_worktree_test_helpers import SETUP_FAILS, branches as _branches, project as _project, run_files as _run_files
from _run_worktree_test_helpers import start as _start, worktree_of as _wt


def test_runs_start_builds_the_worktree_runs_the_setup_and_reports_its_path_as_json(tmp_path):
    root = _project(tmp_path)

    started = _start(root)

    run_id = started["run"]
    assert Path(started["worktree"]).resolve() == _wt(root, run_id).resolve()
    assert git(_wt(root, run_id), "branch", "--show-current").strip() == f"run/{run_id}"
    assert (_wt(root, run_id) / "setup-ran").read_text(encoding="utf-8") == "ok"
    assert "worktree: true" in (root / ".ccpr-state" / "runs" / f"{run_id}.md").read_text(encoding="utf-8")


def test_runs_start_names_the_worktree_in_its_plain_output(tmp_path):
    root = _project(tmp_path)

    result = run_ccpr(root, "runs", "start", "in-worktree")

    assert result.returncode == 0, result.stderr
    run_id = result.stdout.split()[1]
    assert f"worktree: {_wt(root, run_id).resolve()}" in result.stdout


def test_a_recipe_without_the_field_starts_as_before_without_a_worktree_or_a_worktree_key(tmp_path):
    root = _project(tmp_path)

    started = _start(root, "plain")

    assert "worktree" not in started
    assert not (root.parent / "project.worktrees").exists()
    assert not [b for b in _branches(root) if b.startswith("run/")]
    assert "worktree" not in (root / ".ccpr-state" / "runs" / f"{started['run']}.md").read_text(encoding="utf-8")
    plain = run_ccpr(root, "runs", "start", "plain")
    assert "worktree" not in plain.stdout


def test_runs_lists_the_worktree_path_of_a_run_in_a_worktree_and_leaves_the_key_out_otherwise(tmp_path):
    root = _project(tmp_path)
    in_worktree = _start(root)["run"]
    plain = _start(root, "plain")["run"]

    listed = {r["run"]: r for r in json.loads(run_ccpr(root, "runs", "--json").stdout)["open"]}

    assert Path(listed[in_worktree]["worktree"]).resolve() == _wt(root, in_worktree).resolve()
    assert "worktree" not in listed[plain]


def test_status_names_the_worktree_of_a_run_in_a_worktree(tmp_path):
    root = _project(tmp_path)
    run_id = _start(root)["run"]

    as_json = json.loads(run_ccpr(root, "status", "--json").stdout)
    plain = run_ccpr(root, "status")

    assert Path(as_json["worktree"]).resolve() == _wt(root, run_id).resolve()
    assert f"worktree: {_wt(root, run_id).resolve()}" in plain.stdout.splitlines()


def test_status_prints_the_worktree_line_right_after_the_run_base_line(tmp_path):
    root = _project(tmp_path)
    _start(root)

    lines = run_ccpr(root, "status").stdout.splitlines()

    index = next(i for i, line in enumerate(lines) if line.startswith("run base:"))
    assert lines[index + 1].startswith("worktree: ")


def test_status_of_a_run_without_the_record_has_no_worktree_field_or_line(tmp_path):
    root = _project(tmp_path)
    _start(root, "plain")

    as_json = json.loads(run_ccpr(root, "status", "--json").stdout)
    plain = run_ccpr(root, "status")

    assert plain.returncode == 0
    assert "worktree" not in as_json
    assert "worktree" not in plain.stdout


def test_a_failing_setup_exits_one_naming_the_cause_and_leaves_nothing(tmp_path):
    root = _project(tmp_path, setup=SETUP_FAILS)
    head, branches = git(root, "rev-parse", "HEAD"), _branches(root)

    result = run_ccpr(root, "runs", "start", "in-worktree")

    assert result.returncode == 1
    assert "exit status 4" in result.stderr and "setup-says-no" in result.stderr
    assert "the worktree and branch were removed" in result.stderr
    assert git(root, "rev-parse", "HEAD") == head
    assert _branches(root) == branches
    assert _run_files(root) == []
    assert list((root.parent / "project.worktrees").iterdir()) == []
    assert git(root, "worktree", "list", "--porcelain").count("worktree ") == 1


def test_a_refused_run_id_exits_one_leaves_what_was_there_and_starting_again_works(tmp_path, monkeypatch, capsys):
    root = _project(tmp_path)
    use_copy_data(monkeypatch, root)
    real_token_hex = runs_mod.secrets.token_hex
    monkeypatch.setattr(runs_mod.secrets, "token_hex", lambda n: "aaaa")
    git(root, "branch", "run/in-worktree-aaaa")
    head = git(root, "rev-parse", "HEAD")

    code = cli.main(["runs", "start", "in-worktree", "--project", str(root)])

    err = capsys.readouterr().err
    assert code == 1
    assert "branch run/in-worktree-aaaa already exists" in err
    assert "start the run again, which picks another run id" in err
    assert git(root, "rev-parse", "HEAD") == head
    assert "run/in-worktree-aaaa" in _branches(root)
    assert _run_files(root) == []

    monkeypatch.setattr(runs_mod.secrets, "token_hex", real_token_hex)
    again = run_ccpr(root, "runs", "start", "in-worktree", "--json")  # the way out, run through the CLI
    assert again.returncode == 0, again.stderr
    assert json.loads(again.stdout)["run"] != "in-worktree-aaaa"


def test_a_path_that_is_taken_is_refused_through_the_cli(tmp_path, monkeypatch, capsys):
    root = _project(tmp_path)
    use_copy_data(monkeypatch, root)
    monkeypatch.setattr(runs_mod.secrets, "token_hex", lambda n: "aaaa")
    occupant = _wt(root, "in-worktree-aaaa")
    occupant.mkdir(parents=True)
    (occupant / "mine.txt").write_text("keep\n", encoding="utf-8")

    code = cli.main(["runs", "start", "in-worktree", "--project", str(root)])

    assert code == 1
    assert f"{occupant}" in capsys.readouterr().err.replace(str(occupant.resolve()), str(occupant))
    assert (occupant / "mine.txt").read_text(encoding="utf-8") == "keep\n"
    assert _run_files(root) == []


def _rewrite_config(root, text):
    (root / "ccpr.config.yml").write_text(text, encoding="utf-8")


def test_a_worktree_recipe_without_commands_setup_makes_the_worktree_and_runs_nothing(tmp_path):
    root = _project(tmp_path, setup=None)

    run_id = _start(root)["run"]

    assert _wt(root, run_id).is_dir()
    assert not (_wt(root, run_id) / "setup-ran").exists()


def test_a_worktree_recipe_in_a_config_without_a_commands_block_makes_the_worktree_and_runs_nothing(tmp_path):
    root = _project(tmp_path)
    _rewrite_config(root, "version: 1\nwork_items:\n  provider: files\ncompanion_level: step\n")

    run_id = _start(root)["run"]

    assert _wt(root, run_id).is_dir()
    assert not (_wt(root, run_id) / "setup-ran").exists()


def test_a_worktree_recipe_in_a_project_without_a_config_file_makes_the_worktree(tmp_path):
    root = _project(tmp_path)
    (root / "ccpr.config.yml").unlink()

    result = run_ccpr(root, "runs", "start", "in-worktree", "--json")

    assert result.returncode == 0, result.stderr
    assert _wt(root, json.loads(result.stdout)["run"]).is_dir()


WORKTREE_BASE_KEYS = ("worktree_iteration_content_base", "worktree_run_content_base")


def _run_file_keys(root, run_id):
    text = (root / ".ccpr-state" / "runs" / f"{run_id}.md").read_text(encoding="utf-8")
    return [key for key in WORKTREE_BASE_KEYS if f"{key}:" in text]


def test_runs_start_and_runs_print_no_worktree_base_keys_though_the_run_file_holds_them(tmp_path):
    root = _project(tmp_path)

    started = _start(root)

    assert _run_file_keys(root, started["run"]) == list(WORKTREE_BASE_KEYS)
    assert not [key for key in WORKTREE_BASE_KEYS if key in started]
    listed = json.loads(run_ccpr(root, "runs", "--json").stdout)["open"]
    assert not [key for run in listed for key in WORKTREE_BASE_KEYS if key in run]


def test_status_prints_no_worktree_base_keys_or_lines(tmp_path):
    root = _project(tmp_path)
    _start(root)

    as_json = run_ccpr(root, "status", "--json")
    plain = run_ccpr(root, "status")

    assert not [key for key in WORKTREE_BASE_KEYS if key in as_json.stdout or key in plain.stdout]
    assert "content_base" not in plain.stdout


def test_runs_land_help_names_the_run_branch_and_the_sprint_branch_of_a_sprint_in_its_worktree(tmp_path):
    root = _project(tmp_path)

    helped = run_ccpr(root, "runs", "land", "--help")

    assert helped.returncode == 0, helped.stderr
    assert (
        "merge the integration branch into the run branch (`run/<run id>`, or `sprint/<name>` of a sprint in its "
        "worktree) in the run's worktree when it moved in code"
    ) in " ".join(helped.stdout.split())
