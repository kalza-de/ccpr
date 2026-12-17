"""`ccpr runs start` refuses a `regulatory` name of `ccpr.config.yml` that the gate could not resolve (unknown,
invalid pack file, clash with a shipped pack), before it writes any run state: no run file, no `runs/` directory,
no commit, branch, worktree or session binding. A resolvable shipped or project pack starts as before.
"""

import pytest

from _cli_engine_test_helpers import ccpr_data_dir, commit_all, git, run_ccpr
from _run_worktree_test_helpers import branches, project, run_files, start

PACK = "---\nid: {id}\ntitle: Pack\ncriteria:\n  - tags: [triage]\n    criterion:\n      type: manual\n      check: audit\n---\n# Pack\n"
BAD_PACK = "---\nid: badpack\ntitle: Pack\n---\n# Pack\n"
RECIPES = ["in-worktree", "plain"]


def _write_project_pack(root, name, text):
    path = root / ".ccpr-custom" / "regulatory" / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _write_shipped_pack(root, name):
    path = ccpr_data_dir(root) / "regulatory" / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(PACK.format(id=name), encoding="utf-8")
    return path


def _name_in_config(root, *names):
    config = root / "ccpr.config.yml"
    text = config.read_text(encoding="utf-8").split("regulatory:")[0]
    config.write_text(text + "regulatory:\n" + "".join(f"  - {name}\n" for name in names), encoding="utf-8")
    commit_all(root, "name regulatory packs")


def _snapshot(root):
    return {
        "log": git(root, "log", "--format=%H"),
        "branches": branches(root),
        "worktrees": git(root, "worktree", "list", "--porcelain"),
        "runs_dir": (root / ".ccpr-state" / "runs").exists(),
        "run_files": run_files(root),
        "status": git(root, "status", "--porcelain"),
    }


def _assert_refused(root, result, before, *needles):
    assert result.returncode == 1, result.stderr
    assert result.stdout == ""
    assert len(result.stderr.strip().splitlines()) == 1, result.stderr
    for needle in needles:
        assert needle in result.stderr
    assert "ccpr.config.yml" in result.stderr
    assert _snapshot(root) == before
    assert before["runs_dir"] is False


@pytest.mark.parametrize("recipe", RECIPES)
def test_start_refuses_an_unknown_pack_and_writes_nothing(tmp_path, recipe):
    root = project(tmp_path)
    _name_in_config(root, "nosuchpack")
    before = _snapshot(root)

    result = run_ccpr(root, "runs", "start", recipe)

    _assert_refused(root, result, before, "nosuchpack", "unknown regulatory pack")


def test_start_refuses_an_invalid_project_pack_with_its_file(tmp_path):
    root = project(tmp_path)
    pack = _write_project_pack(root, "badpack", BAD_PACK)
    _name_in_config(root, "badpack")
    before = _snapshot(root)

    result = run_ccpr(root, "runs", "start", "in-worktree")

    _assert_refused(root, result, before, "badpack", str(pack))


def test_start_refuses_a_project_pack_that_clashes_with_a_shipped_one(tmp_path):
    root = project(tmp_path)
    shipped = _write_shipped_pack(root, "gdpr")
    clash = _write_project_pack(root, "gdpr", PACK.format(id="gdpr"))
    _name_in_config(root, "gdpr")
    before = _snapshot(root)

    result = run_ccpr(root, "runs", "start", "in-worktree")

    _assert_refused(root, result, before, str(clash), str(shipped))


def test_start_names_every_bad_pack_in_one_message(tmp_path):
    root = project(tmp_path)
    _write_shipped_pack(root, "gdpr")
    _name_in_config(root, "gdpr", "nosuchpack", "otherpack")
    before = _snapshot(root)

    result = run_ccpr(root, "runs", "start", "in-worktree")

    _assert_refused(root, result, before, "nosuchpack", "otherpack")
    assert "'gdpr'" not in result.stderr


def test_start_at_a_phase_is_refused_too(tmp_path):
    root = project(tmp_path)
    _name_in_config(root, "nosuchpack")
    before = _snapshot(root)

    result = run_ccpr(root, "runs", "start", "plain", "--at-phase", "retro", "--reason", "mid-flow")

    _assert_refused(root, result, before, "nosuchpack")


def test_the_way_out_of_the_message_works(tmp_path):
    root = project(tmp_path)
    _write_shipped_pack(root, "gdpr")
    _name_in_config(root, "gdpr", "nosuchpack")
    refused = run_ccpr(root, "runs", "start", "in-worktree")
    assert "repair the pack file or the `regulatory` list in ccpr.config.yml, then start again" in refused.stderr

    _name_in_config(root, "gdpr")
    started = start(root)

    assert started["run"] in branches(root) or f"run/{started['run']}" in branches(root)


def test_start_accepts_a_shipped_and_a_project_pack(tmp_path):
    root = project(tmp_path)
    _write_shipped_pack(root, "gdpr")
    _write_project_pack(root, "mine", PACK.format(id="mine"))
    _name_in_config(root, "gdpr", "mine")

    started = start(root)

    assert started["run"]
    assert run_files(root)


def test_a_project_without_a_config_still_starts(tmp_path):
    root = project(tmp_path)
    (root / "ccpr.config.yml").unlink()
    commit_all(root, "no config")

    assert run_ccpr(root, "runs", "start", "plain").returncode == 0
