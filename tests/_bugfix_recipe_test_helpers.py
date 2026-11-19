"""Shared helpers for the tests that walk the shipped `bugfix` recipe through
the real CLI (not collected by pytest itself -- imported explicitly, hence the
leading underscore).
"""

import json
import subprocess

from _cli_engine_test_helpers import SHIPPED_DATA_ROOT, make_project, run_ccpr, run_step_done

TESTS_PASS = "python3 -c 'import sys; sys.exit(0)'"


def config(tests_command=TESTS_PASS):
    return f"""\
version: 1
work_items:
  provider: files
companion_level: step
commands:
  tests: "{tests_command}"
"""


def make_real_project(tmp_path, *, tests_command=TESTS_PASS):
    return make_project(tmp_path, config=config(tests_command), source_root=SHIPPED_DATA_ROOT)


def write_sections(project_root, rel_path, sections):
    """A minimal Markdown artifact with one ATX heading per `sections`
    entry -- enough to satisfy an `artifact` exit criterion's `sections`
    check (`ccpr.engine.gate._extract_headings` only cares about the
    heading text, casefolded, not its level or body).
    """
    path = project_root / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "\n\n".join(f"## {section}\n\ncontent." for section in sections)
    path.write_text(f"# doc\n\n{body}\n", encoding="utf-8")


def judge(project_root, *criterion_ids):
    judgements = [arg for criterion_id in criterion_ids for arg in ("--judge", f"{criterion_id}=pass")]
    return run_ccpr(project_root, "gate", *judgements, "--non-interactive", "--json")


def current_phase(project_root):
    status = run_ccpr(project_root, "status", "--json")
    assert status.returncode == 0
    return json.loads(status.stdout)["phase"]


def reach_fix_phase(project_root, run_id):
    """Walk the `triage` phase to a `bug` outcome, landing on `fix`."""
    write_sections(
        project_root, f".ccpr-docs/bugfix/{run_id}-triage.md", ["Reproduction", "Root Cause", "Classification"]
    )
    assert run_step_done(project_root, "reproduce").returncode == 0
    assert run_ccpr(project_root, "outcome", "bug").returncode == 0

    gate = judge(project_root, "exit[1]")
    assert gate.returncode == 0, gate.stdout
    assert json.loads(gate.stdout)["verdict"] == "passed"
    assert current_phase(project_root) == "fix"


def do_test_env_steps(project_root, run_id, record="present\n"):
    """Run the two shared `test-env` steps that open the `fix` phase: `ensure` leaves its record file in
    the main checkout, `configure` has nothing to write.
    """
    record_file = project_root / f".ccpr-docs/test-env/{run_id}-test-env.md"
    record_file.parent.mkdir(parents=True, exist_ok=True)
    record_file.write_text(record, encoding="utf-8")
    assert run_step_done(project_root, "test-env/ensure").returncode == 0
    assert run_step_done(project_root, "test-env/configure").returncode == 0


def reach_retro_phase(project_root, run_id):
    """Walk `fix` through `review` to the start of `retro`. Assumes
    `run_id` is already on `fix` (i.e. `reach_fix_phase()` already ran).
    """
    # -- fix: exit[0] (command: tests) is machine-checked against the
    # configured command; exit[1] (a review by debugger) needs a
    # judgement. --
    do_test_env_steps(project_root, run_id)
    assert run_step_done(project_root, "implement").returncode == 0

    gate = judge(project_root, "exit[1]")
    assert gate.returncode == 0, gate.stdout
    assert json.loads(gate.stdout)["verdict"] == "passed"
    assert current_phase(project_root) == "review"

    # -- review: both steps run, the report artifact (exit[0]) is
    # written with all four required sections, and the fresh
    # code-reviewer re-check (exit[1]) and the constitution check (exit[2])
    # are judged. --
    write_sections(
        project_root, f".ccpr-docs/reviews/{run_id}-review.md", ["Critical", "Important", "Notes", "Verdict"]
    )
    assert run_step_done(project_root, "review").returncode == 0
    assert run_step_done(project_root, "address-findings").returncode == 0

    gate = judge(project_root, "exit[1]", "exit[2]")
    assert gate.returncode == 0, gate.stdout
    assert json.loads(gate.stdout)["verdict"] == "passed"
    assert current_phase(project_root) == "retro"


def finish_retro_phase(project_root, run_id, instinct_commit=None):
    """Walk `retro` (the run is on it, see `reach_retro_phase()`) to the start of `landing`.
    `instinct_commit` is the path of a file committed in the main checkout during the retro.
    """
    # -- retro: the shipped library phase, one machine-checked report. --
    status = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    assert status["phase"] == "retro"
    write_sections(
        project_root,
        f".ccpr-docs/retros/{run_id}-retro-{status['iteration']}.md",
        ["What happened", "Went well", "Went wrong", "Instincts", "Proposals"],
    )
    if instinct_commit is not None:
        instinct = project_root / instinct_commit
        instinct.parent.mkdir(parents=True, exist_ok=True)
        instinct.write_text("- an instinct\n", encoding="utf-8")
        subprocess.run(["git", "add", "--", instinct_commit], cwd=project_root, check=True)
        subprocess.run(
            ["git", "commit", "-q", "-m", "docs: an instinct", "--", instinct_commit], cwd=project_root, check=True
        )
    assert run_step_done(project_root, "reflect").returncode == 0

    gate = run_ccpr(project_root, "gate", "--non-interactive", "--json")
    assert gate.returncode == 0, gate.stdout
    assert json.loads(gate.stdout)["verdict"] == "passed"
    assert current_phase(project_root) == "landing"


def finish_landing_phase(project_root):
    """Walk `landing` to the recipe's definition of done becoming due: the integration branch is merged into
    the run branch and one review judges the merge.
    """
    assert run_ccpr(project_root, "runs", "land").returncode == 0
    assert run_step_done(project_root, "land").returncode == 0
    gate = judge(project_root, "exit[1]")
    assert gate.returncode == 0, gate.stdout
    assert json.loads(gate.stdout)["verdict"] == "passed"

    status = run_ccpr(project_root, "status", "--json")
    assert json.loads(status.stdout)["next_action"]["type"] == "dod_due"


def reach_dod_due(project_root, run_id, instinct_commit=None):
    """Walk `retro` and `landing` to the recipe's definition of done becoming due."""
    reach_retro_phase(project_root, run_id)
    finish_retro_phase(project_root, run_id, instinct_commit)
    finish_landing_phase(project_root)
