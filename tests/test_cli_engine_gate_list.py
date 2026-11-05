"""`ccpr gate` decides which criteria exist without running them: the refusal of a
`manual` judgement and `--list` both use the static criterion list, never `evaluate`.

Driven in-process (like `test_cli_engine_gate.py`) so `gate_mod.evaluate` can be spied on.
"""

import json

import pytest

from ccpr.commands import context, gate_cmd, runs_cmd, steps_cmd
from ccpr.engine import gitops

from _cli_engine_test_helpers import ccpr_data_dir, make_project, use_copy_data

MANUAL_REFUSAL = (
    "--judge for exit[1]: a manual criterion is the human's to judge; "
    "use `ccpr gate-manual` with the full --judge set; nothing recorded"
)
LIST_WITH_JUDGE_REFUSAL = "--list cannot be combined with --judge; nothing recorded"


@pytest.fixture
def evaluate_calls(monkeypatch):
    calls = []
    real_evaluate = gate_cmd.gate_mod.evaluate

    def _spy(*args, **kwargs):
        calls.append(args)
        return real_evaluate(*args, **kwargs)

    monkeypatch.setattr(gate_cmd.gate_mod, "evaluate", _spy)
    return calls


@pytest.fixture
def triage_gate(tmp_path, monkeypatch):
    """A project at the due `triage` gate: a `command` criterion ahead of the `manual` one."""
    project_root = make_project(tmp_path)
    manifest = ccpr_data_dir(project_root) / "phases" / "triage" / "manifest.md"
    manifest.write_text(
        manifest.read_text(encoding="utf-8").replace(
            "  - type: manual\n    check: \"the outcome is clear\"",
            "  - type: command\n    run: tests\n  - type: manual\n    check: \"the outcome is clear\"",
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(project_root)
    use_copy_data(monkeypatch, project_root)
    monkeypatch.setenv("CCPR_SESSION_ID", "gate-list-session")
    assert runs_cmd.run(["start", "bugfix"]) == 0
    assert steps_cmd.run_step(["done", "investigate"]) == 0
    assert steps_cmd.run_outcome(["bug"]) == 0
    return project_root


def test_gate_refuses_a_judgement_for_a_manual_criterion_before_evaluating_anything(
    triage_gate, evaluate_calls, capsys
):
    capsys.readouterr()

    exit_code = gate_cmd.run(["--judge", "exit[1]=pass", "--non-interactive"])

    assert exit_code == context.EXIT_USAGE_ERROR
    assert MANUAL_REFUSAL in capsys.readouterr().err
    assert evaluate_calls == []


@pytest.fixture
def dod_gate(tmp_path, monkeypatch):
    """A project at the due definition-of-done gate of a one-phase recipe whose
    DoD has a `command` criterion ahead of a `manual` one.
    """
    project_root = make_project(tmp_path)
    recipe = ccpr_data_dir(project_root) / "recipes" / "bugfix.md"
    recipe.write_text(
        recipe.read_text(encoding="utf-8")
        .replace("  - use: fix\n  - use: review\n  - use: retro\n", "")
        .replace(
            "  - type: command\n    run: tests\n",
            "  - type: command\n    run: tests\n  - type: manual\n    check: \"ship it\"\n",
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(project_root)
    use_copy_data(monkeypatch, project_root)
    monkeypatch.setenv("CCPR_SESSION_ID", "gate-list-session")
    assert runs_cmd.run(["start", "bugfix"]) == 0
    assert steps_cmd.run_step(["done", "investigate"]) == 0
    assert steps_cmd.run_outcome(["bug"]) == 0
    assert gate_cmd.run_manual(["--judge", "exit[0]=pass", "--non-interactive"]) == 0
    return project_root


def test_gate_refuses_a_judgement_for_a_manual_dod_criterion_before_evaluating_anything(
    dod_gate, evaluate_calls, capsys
):
    assert gate_cmd.run(["--list"]) == context.EXIT_OK
    assert capsys.readouterr().out.splitlines() == ["dod[0] command", "dod[1] manual"]
    evaluate_calls.clear()
    head_before = gitops.run(dod_gate, ["rev-parse", "HEAD"])

    exit_code = gate_cmd.run(["--judge", "dod[1]=pass", "--non-interactive"])

    assert exit_code == context.EXIT_USAGE_ERROR
    assert MANUAL_REFUSAL.replace("exit[1]", "dod[1]") in capsys.readouterr().err
    assert evaluate_calls == []
    assert gitops.run(dod_gate, ["rev-parse", "HEAD"]) == head_before


def test_gate_list_prints_one_line_per_criterion_without_evaluating(triage_gate, evaluate_calls, capsys):
    capsys.readouterr()

    exit_code = gate_cmd.run(["--list"])

    assert exit_code == context.EXIT_OK
    assert capsys.readouterr().out.splitlines() == ["exit[0] command", "exit[1] manual", "unchanged unchanged"]
    assert evaluate_calls == []


def test_gate_list_json_is_a_list_of_id_and_type_without_evaluating(triage_gate, evaluate_calls, capsys):
    capsys.readouterr()

    exit_code = gate_cmd.run(["--list", "--json"])

    assert exit_code == context.EXIT_OK
    assert json.loads(capsys.readouterr().out) == [
        {"id": "exit[0]", "type": "command"},
        {"id": "exit[1]", "type": "manual"},
        {"id": "unchanged", "type": "unchanged"},
    ]
    assert evaluate_calls == []


def test_gate_list_together_with_judge_is_a_usage_error_and_records_nothing(
    triage_gate, evaluate_calls, capsys
):
    head_before = gitops.run(triage_gate, ["rev-parse", "HEAD"])
    capsys.readouterr()

    exit_code = gate_cmd.run(["--list", "--judge", "exit[0]=pass"])

    captured = capsys.readouterr()
    assert exit_code == context.EXIT_USAGE_ERROR
    assert LIST_WITH_JUDGE_REFUSAL in captured.err
    assert captured.out == ""
    assert evaluate_calls == []
    assert gitops.run(triage_gate, ["rev-parse", "HEAD"]) == head_before
