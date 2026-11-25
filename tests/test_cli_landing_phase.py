"""The shipped `landing` phase through the real CLI: its steps, its exit criteria and the default `unchanged`
check, which a protected-path change that the landing merge brings in must not fail."""

import json

from _cli_engine_test_helpers import run_ccpr
from _run_worktree_test_helpers import commit_file, land, landing_project, reach_landing, worktree_of as _wt


def _landing(tmp_path):
    root = landing_project(tmp_path)
    return root, reach_landing(root)


def _gate(root, *judge):
    args = [a for j in judge for a in ("--judge", j)]
    return run_ccpr(root, "gate", "--json", *args)


def _criteria(result):
    return {c["id"]: c for c in json.loads(result.stdout)["criteria"]}


def test_the_landing_phase_without_a_conflict_passes_its_gate_with_a_review_verdict(tmp_path):
    root, run_id = _landing(tmp_path)
    commit_file(_wt(root, run_id), "feature.txt", "feature\n")
    commit_file(root, "other.txt", "other\n")
    assert land(root).returncode == 0
    assert run_ccpr(root, "step", "done", "land").returncode == 0

    result = _gate(root, "exit[1]=pass")

    assert result.returncode == 0, result.stdout + result.stderr
    criteria = _criteria(result)
    assert [(c["id"], c["status"]) for c in criteria.values()] == [
        ("exit[0]", "pass"),
        ("exit[1]", "pass"),
        ("unchanged", "pass"),
    ]
    assert criteria["exit[0]"]["type"] == "landed" and criteria["exit[1]"]["judge"] == "code-reviewer"


def test_the_landing_gate_fails_landed_when_the_integration_branch_moved_since_the_landing(tmp_path):
    root, _run_id = _landing(tmp_path)
    assert land(root).returncode == 0
    assert run_ccpr(root, "step", "done", "land").returncode == 0
    commit_file(root, "other.txt", "other\n")

    result = _gate(root, "exit[1]=pass")

    assert result.returncode == 1
    assert _criteria(result)["exit[0]"]["status"] == "fail"
    assert "run `ccpr runs land`, then the gate again" in _criteria(result)["exit[0]"]["detail"]


def _human_commit_on_main(root, path):
    text = (root / path).read_text(encoding="utf-8") + "# decided by a human\n" if path.endswith(".yml") else "x\n"
    commit_file(root, path, text, f"human edits {path}")


def test_a_protected_path_change_a_human_committed_on_main_does_not_fail_unchanged_once_the_landing_merged_it_in(
    tmp_path,
):
    root = landing_project(tmp_path)

    def humans_commit_while_preparing(_run_id):
        for path in (".ccpr-custom/phases/x.md", ".claude/rules/new-rule.md", "ccpr.config.yml"):
            _human_commit_on_main(root, path)

    run_id = reach_landing(root, humans_commit_while_preparing)
    commit_file(_wt(root, run_id), "feature.txt", "feature\n")
    assert land(root).returncode == 0
    assert (_wt(root, run_id) / ".ccpr-custom" / "phases" / "x.md").is_file()
    assert run_ccpr(root, "step", "done", "land").returncode == 0

    result = _gate(root, "exit[1]=pass")

    assert result.returncode == 0, result.stdout
    assert _criteria(result)["unchanged"]["status"] == "pass"


def test_a_protected_path_edit_in_the_main_checkout_during_the_landing_phase_still_fails_the_gate(tmp_path):
    root, _run_id = _landing(tmp_path)
    assert land(root).returncode == 0
    assert run_ccpr(root, "step", "done", "land").returncode == 0
    (root / ".ccpr-custom").mkdir()
    (root / ".ccpr-custom" / "sneaked.md").write_text("by an agent\n", encoding="utf-8")

    result = _gate(root, "exit[1]=pass")

    assert result.returncode == 1
    unchanged = _criteria(result)["unchanged"]
    assert unchanged["status"] == "fail"
    assert unchanged["detail"] == "main checkout: changed since the phase began: .ccpr-custom/sneaked.md"


def test_a_protected_path_edit_in_the_worktree_during_the_landing_phase_still_fails_the_gate(tmp_path):
    root = landing_project(tmp_path)
    run_id = reach_landing(root, lambda _run_id: _human_commit_on_main(root, ".ccpr-custom/phases/x.md"))
    assert land(root).returncode == 0
    assert run_ccpr(root, "step", "done", "land").returncode == 0
    (_wt(root, run_id) / ".ccpr-custom" / "phases" / "x.md").write_text("changed by the resolver\n", encoding="utf-8")
    (_wt(root, run_id) / "ccpr.config.yml").write_text("version: 1\nextra: 1\n", encoding="utf-8")

    result = _gate(root, "exit[1]=pass")

    unchanged = _criteria(result)["unchanged"]
    assert unchanged["status"] == "fail"
    assert unchanged["detail"] == "worktree: changed since the phase began: .ccpr-custom/phases/x.md, ccpr.config.yml"


def test_a_protected_path_change_of_the_run_itself_still_fails_the_landing_gate_by_landed(tmp_path):
    root, run_id = _landing(tmp_path)
    sha = commit_file(_wt(root, run_id), ".claude/settings.json", "by the run\n", "the run edits the settings")
    assert run_ccpr(root, "step", "done", "land").returncode == 0

    result = _gate(root, "exit[1]=pass")

    assert result.returncode == 1
    assert f"{sha[:7]} .claude/settings.json" in _criteria(result)["exit[0]"]["detail"]
    assert _criteria(result)["exit[0]"]["status"] == "fail"


def test_landing_again_after_the_integration_branch_moved_lets_the_gate_pass(tmp_path):
    root, _run_id = _landing(tmp_path)
    assert land(root).returncode == 0
    assert run_ccpr(root, "step", "done", "land").returncode == 0
    commit_file(root, "other.txt", "other\n")
    assert _gate(root, "exit[1]=pass").returncode == 1

    assert land(root).returncode == 0
    result = _gate(root, "exit[1]=pass")

    assert result.returncode == 0, result.stdout
    assert _criteria(result)["exit[0]"]["status"] == "pass"
