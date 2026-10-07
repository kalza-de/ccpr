"""Tests for `ccpr gate` (evaluate/record-verdict on the current phase's
exit criteria or the recipe's definition of done).
"""

import json
import sys

from ccpr.commands import context, gate_cmd, runs_cmd, steps_cmd
from ccpr.engine import gitops, runs as runs_mod

from _cli_engine_test_helpers import git, make_project, run_ccpr


def _start_and_reach_triage_gate(project_root):
    run_ccpr(project_root, "runs", "start", "bugfix")
    run_ccpr(project_root, "step", "done", "investigate")
    run_ccpr(project_root, "outcome", "bug")


def test_gate_while_steps_are_open_is_rejected(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")

    result = run_ccpr(project_root, "gate")

    assert result.returncode == 1


def test_gate_bare_reports_a_pending_manual_criterion(tmp_path):
    project_root = make_project(tmp_path)
    _start_and_reach_triage_gate(project_root)

    result = run_ccpr(project_root, "gate", "--json")

    assert result.returncode == 0
    report = json.loads(result.stdout)
    assert report["verdict"] is None
    assert report["scope"] == "phase"
    assert report["phase"] == "triage"
    [criterion] = [c for c in report["criteria"] if c["id"] != "unchanged"]
    assert criterion["status"] == "pending"
    assert criterion["type"] == "manual"


def test_gate_judge_pass_records_the_verdict_and_advances_the_phase(tmp_path):
    project_root = make_project(tmp_path)
    _start_and_reach_triage_gate(project_root)

    result = run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass", "--json")

    assert result.returncode == 0
    report = json.loads(result.stdout)
    assert report["verdict"] == "passed"

    status = run_ccpr(project_root, "status", "--json")
    assert json.loads(status.stdout)["phase"] == "fix"


def test_gate_judge_fail_records_the_verdict_and_stays_on_the_phase(tmp_path):
    project_root = make_project(tmp_path)
    _start_and_reach_triage_gate(project_root)

    result = run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=fail:not ready yet", "--json")

    assert result.returncode == 1
    report = json.loads(result.stdout)
    assert report["verdict"] == "failed"

    status = run_ccpr(project_root, "status", "--json")
    assert json.loads(status.stdout)["phase"] == "triage"


def test_gate_judge_with_malformed_syntax_is_a_usage_error(tmp_path):
    project_root = make_project(tmp_path)
    _start_and_reach_triage_gate(project_root)

    result = run_ccpr(project_root, "gate-manual", "--judge", "exit[0]-pass")

    assert result.returncode == 2


def test_gate_with_an_unknown_run_id_is_a_clean_engine_error(tmp_path):
    # ccpr.engine.gate._scope() starts with runs.load_run(), which
    # raises RunNotFoundError for a bad id -- must surface as a clean
    # exit 1 + message, never an uncaught traceback.
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")

    result = run_ccpr(project_root, "gate", "--run", "does-not-exist")

    assert result.returncode == 1
    assert "Traceback" not in result.stderr
    assert "does-not-exist" in result.stderr


def test_gate_judge_pass_on_an_end_outcome_closes_the_run_and_reports_it(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")
    run_ccpr(project_root, "step", "done", "investigate")
    run_ccpr(project_root, "outcome", "not_reproducible")

    result = run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass", "--json")

    assert result.returncode == 0
    report = json.loads(result.stdout)
    assert report["verdict"] == "passed"
    assert report["closed"] is True
    assert report["result"] == "rejected"
    assert report["handoff"] is None

    runs_list = run_ccpr(project_root, "runs", "--json")
    assert json.loads(runs_list.stdout)["open"] == []


def test_gate_judge_pass_on_an_end_outcome_prints_the_closed_result_as_text(tmp_path):
    project_root = make_project(tmp_path)
    run_ccpr(project_root, "runs", "start", "bugfix")
    run_ccpr(project_root, "step", "done", "investigate")
    run_ccpr(project_root, "outcome", "not_reproducible")

    result = run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass")

    assert result.returncode == 0
    assert "closed" in result.stdout
    assert "rejected" in result.stdout


def test_gate_prints_a_warning_when_the_close_mirror_is_conservatively_skipped(tmp_path):
    """Regression (IC-17 fix pass #2, item 3): `ccpr gate` must surface
    (never fail on) the conservative work-item mirror skip a corrupt
    sibling run file forces -- see runs._mirror_close()'s docstring.
    """
    project_root = make_project(tmp_path)
    item_result = run_ccpr(
        project_root, "item", "add", "--title", "shared", "--type", "task", "--priority", "medium", "--json"
    )
    item_id = json.loads(item_result.stdout)["fields"]["id"]
    run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", item_id)
    second = run_ccpr(project_root, "runs", "start", "bugfix", "--work-item", item_id, "--json")
    second_run_id = json.loads(second.stdout)["run"]
    (project_root / ".ccpr-state" / "runs" / f"{second_run_id}.md").write_text(
        "not a valid run file at all", encoding="utf-8"
    )
    run_ccpr(project_root, "step", "done", "investigate")
    run_ccpr(project_root, "outcome", "not_reproducible")

    result = run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass")

    assert result.returncode == 0
    assert item_id in result.stderr
    assert f"{second_run_id}.md" in result.stderr


def test_gate_judge_pass_with_a_continuing_outcome_reports_not_closed(tmp_path):
    project_root = make_project(tmp_path)
    _start_and_reach_triage_gate(project_root)

    result = run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass", "--json")

    assert result.returncode == 0
    report = json.loads(result.stdout)
    assert report["closed"] is False
    assert report["result"] is None
    assert report["handoff"] is None


def test_gate_judge_repeatable_flag_covers_multiple_criteria(tmp_path):
    project_root = make_project(tmp_path)
    _start_and_reach_triage_gate(project_root)
    run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass")  # -> fix
    run_ccpr(project_root, "step", "done", "implement")
    run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass")  # -> review
    run_ccpr(project_root, "step", "done", "code-review")

    result = run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass", "--json")

    assert result.returncode == 0
    status = run_ccpr(project_root, "status", "--json")
    assert json.loads(status.stdout)["phase"] == "retro"


# --- interactive TTY prompt path (--non-interactive is the only other way in) ---
#
# Every test above drives `ccpr gate` as a subprocess with no TTY attached
# to stdin, so `interactive = sys.stdin.isatty() and not args.non_interactive`
# is always False there. Driven in-process instead (like
# test_cli_engine_state_write_guard.py) so `sys.stdin.isatty` and `input()`
# can be monkeypatched -- faking a real TTY is not worth the cost here.


def test_gate_reports_a_clean_error_when_the_workitems_provider_is_unavailable(tmp_path, monkeypatch, capsys):
    # gate_cmd.py must map WorkItemsUnavailableError to a clean exit 1
    # + message, the same way it already does for the other engine
    # errors evaluate() can raise -- exercised via a monkeypatched
    # evaluate() rather than a real fixture recipe, since no shipped
    # or fixture recipe declares a workitems criterion yet (IC-17's
    # S2 slice only wires the criterion type into the engine).
    project_root = make_project(tmp_path)
    ccpr_root = project_root / ".ccpr"
    run_ccpr(project_root, "runs", "start", "bugfix")

    def _boom(*args, **kwargs):
        raise gate_cmd.gate_mod.WorkItemsUnavailableError("work-item provider is not reachable/usable: boom")

    monkeypatch.setattr(gate_cmd.gate_mod, "evaluate", _boom)
    capsys.readouterr()

    exit_code = gate_cmd.run([], ccpr_root)

    assert exit_code == context.EXIT_ENGINE_ERROR
    assert "not reachable" in capsys.readouterr().err


def test_gate_reports_a_clean_error_when_closing_the_run_hits_a_git_error(tmp_path, monkeypatch, capsys):
    """A git failure (hook rejection, full disk) while the gate closes the run
    must surface as a clean engine error, not a traceback.
    """
    project_root = make_project(tmp_path)
    ccpr_root = project_root / ".ccpr"
    monkeypatch.setenv("CCPR_SESSION_ID", "close-git-error-session")
    assert runs_cmd.run(["start", "bugfix"], ccpr_root) == 0
    assert steps_cmd.run_step(["done", "investigate"], ccpr_root) == 0
    assert steps_cmd.run_outcome(["not_reproducible"], ccpr_root) == 0

    real_commit_only = gitops.commit_only

    def _boom(repo_root, path, message):
        if " close" in message.splitlines()[0]:
            raise gitops.GitError("simulated git-hook rejection")
        return real_commit_only(repo_root, path, message)

    monkeypatch.setattr(runs_mod.gitops, "commit_only", _boom)
    capsys.readouterr()

    exit_code = gate_cmd.run_manual(["--judge", "exit[0]=pass"], ccpr_root)

    assert exit_code == context.EXIT_ENGINE_ERROR
    err = capsys.readouterr().err
    assert "Traceback" not in err
    assert "simulated git-hook rejection" in err


def test_gate_prompts_interactively_for_a_pending_manual_criterion(tmp_path, monkeypatch, capsys):
    project_root = make_project(tmp_path)
    ccpr_root = project_root / ".ccpr"
    monkeypatch.setenv("CCPR_SESSION_ID", "interactive-test-session")
    assert runs_cmd.run(["start", "bugfix"], ccpr_root) == 0
    assert steps_cmd.run_step(["done", "investigate"], ccpr_root) == 0
    assert steps_cmd.run_outcome(["bug"], ccpr_root) == 0

    monkeypatch.setattr(gate_cmd.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt: "y")
    capsys.readouterr()

    exit_code = gate_cmd.run(["--json"], ccpr_root)

    assert exit_code == 0
    report = json.loads(capsys.readouterr().out)
    assert report["verdict"] == "passed"


def test_gate_non_interactive_flag_skips_the_prompt_even_with_a_tty(tmp_path, monkeypatch, capsys):
    project_root = make_project(tmp_path)
    ccpr_root = project_root / ".ccpr"
    monkeypatch.setenv("CCPR_SESSION_ID", "interactive-test-session")
    assert runs_cmd.run(["start", "bugfix"], ccpr_root) == 0
    assert steps_cmd.run_step(["done", "investigate"], ccpr_root) == 0
    assert steps_cmd.run_outcome(["bug"], ccpr_root) == 0

    monkeypatch.setattr(gate_cmd.sys.stdin, "isatty", lambda: True)

    def _unexpected_input(prompt):
        raise AssertionError("input() must not be called with --non-interactive")

    monkeypatch.setattr("builtins.input", _unexpected_input)
    capsys.readouterr()

    exit_code = gate_cmd.run(["--non-interactive", "--json"], ccpr_root)

    assert exit_code == 0
    report = json.loads(capsys.readouterr().out)
    assert report["verdict"] is None
    [criterion] = [c for c in report["criteria"] if c["id"] != "unchanged"]
    assert criterion["status"] == "pending"


def test_a_command_criterion_runs_exactly_once_per_gate_invocation(tmp_path):
    counter = tmp_path / "counter.txt"
    script = tmp_path / "count.py"
    script.write_text(
        f"with open({str(counter)!r}, 'a') as f:\n    f.write('run\\n')\n", encoding="utf-8"
    )
    config = (
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: step\n"
        f"commands:\n  counted: \"{sys.executable} {script}\"\n"
    )
    project_root = make_project(tmp_path, config=config)
    manifest = project_root / ".ccpr" / "phases" / "triage" / "manifest.md"
    manifest.write_text(
        manifest.read_text(encoding="utf-8").replace(
            "  - type: manual\n    check: \"the outcome is clear\"", "  - type: command\n    run: counted"
        ),
        encoding="utf-8",
    )
    git(project_root / ".ccpr", "add", "-A")
    git(project_root / ".ccpr", "commit", "-q", "-m", "triage gate runs a counted command")
    _start_and_reach_triage_gate(project_root)

    result = run_ccpr(project_root, "gate", "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["verdict"] == "passed"
    assert counter.read_text(encoding="utf-8").splitlines() == ["run"]


def _add_pathless_artifact_criterion_to_triage(project_root):
    manifest = project_root / ".ccpr" / "phases" / "triage" / "manifest.md"
    text = manifest.read_text(encoding="utf-8")
    manifest.write_text(
        text.replace(
            '    check: "the outcome is clear"\n',
            '    check: "the outcome is clear"\n  - type: artifact\n    check: "a note exists"\n',
        ),
        encoding="utf-8",
    )
    git(project_root / ".ccpr", "commit", "-qam", "mixed triage gate")


def test_gate_judge_refuses_a_manual_criterion_and_names_gate_manual(tmp_path):
    project_root = make_project(tmp_path)
    _start_and_reach_triage_gate(project_root)

    result = run_ccpr(project_root, "gate", "--judge", "exit[0]=pass", "--non-interactive")

    assert result.returncode == 2
    assert "exit[0]" in result.stderr
    assert "ccpr gate-manual" in result.stderr
    assert json.loads(run_ccpr(project_root, "status", "--json").stdout)["phase"] == "triage"


def test_gate_manual_records_manual_and_other_verdicts_in_one_call(tmp_path):
    project_root = make_project(tmp_path)
    _add_pathless_artifact_criterion_to_triage(project_root)
    _start_and_reach_triage_gate(project_root)

    result = run_ccpr(
        project_root, "gate-manual", "--judge", "exit[0]=pass", "--judge", "exit[1]=pass", "--non-interactive", "--json"
    )

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["verdict"] == "passed"
    assert json.loads(run_ccpr(project_root, "status", "--json").stdout)["phase"] == "fix"


def test_gate_manual_error_messages_start_with_the_gate_manual_prog(tmp_path):
    project_root = make_project(tmp_path)
    _start_and_reach_triage_gate(project_root)

    result = run_ccpr(project_root, "gate-manual", "--judge", "no-equals-sign", "--non-interactive")

    assert result.returncode == 2
    assert result.stderr.startswith("ccpr gate-manual:")
