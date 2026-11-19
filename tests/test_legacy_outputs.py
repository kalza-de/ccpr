"""ccpr's own documents under the old `docs/` directories are refused loudly where ccpr
commits or checks step outputs, with the commands that move them; the project's own files
under `docs/` pass.
"""

import json
import re
import subprocess

import pytest
from _cli_engine_test_helpers import commit_all, make_project, run_ccpr

from ccpr.engine.legacy_outputs import find_legacy_outputs, is_legacy_path

OLD_OUTPUTS = [
    "docs/project/concept.md",
    "docs/reviews/{run}-review.md",
    "docs/retros/{run}-retro-1.md",
    "docs/bugfix/{run}-triage.md",
    "docs/releases/{run}-deploy.md",
]

RECIPE_MD = """---
id: docs-recipe
version: 1
title: Docs recipe
summary: fixture
work_item:
  mode: none
phases:
  - use: docs-phase
---
Fixture recipe.
"""

PHASE_MD = """---
id: docs-phase
title: docs-phase
tags: []
team: [debugger]
inputs: []
outputs: ["{output}"]
steps: []
exit:
  - type: artifact
    path: "{output}"
---
Fixture phase.
"""


def _write(project_root, rel, text="x\n"):
    path = project_root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _started_run(tmp_path):
    project_root = make_project(tmp_path)
    run_id = json.loads(run_ccpr(project_root, "runs", "start", "bugfix", "--json").stdout)["run"]
    return project_root, run_id


def _docs_project(tmp_path, output, *, declare=True):
    """A project whose own recipe has one phase that outputs `output`; its run is started."""
    project_root = make_project(tmp_path)
    _write(project_root, ".ccpr-custom/recipes/docs-recipe.md", RECIPE_MD)
    _write(project_root, ".ccpr-custom/phases/docs-phase/manifest.md", PHASE_MD.format(output=output))
    commit_all(project_root, "own recipe")
    run_id = json.loads(run_ccpr(project_root, "runs", "start", "docs-recipe", "--json").stdout)["run"]
    return project_root, run_id


def _run_commands_of(message, cwd):
    for command in re.findall(r"`([^`]+)`", message):
        done = subprocess.run(command, shell=True, cwd=cwd, capture_output=True, text=True)
        assert done.returncode == 0, (command, done.stderr)


@pytest.mark.parametrize("template", OLD_OUTPUTS)
def test_step_done_refuses_a_file_of_the_old_layout_and_the_named_commands_clear_it(tmp_path, template):
    project_root, run_id = _started_run(tmp_path)
    old = template.format(run=run_id)
    _write(project_root, old)

    refused = run_ccpr(project_root, "step", "done", "investigate")

    assert refused.returncode == 1
    assert old in refused.stderr
    assert "Traceback" not in refused.stderr
    assert "step: investigate" not in (project_root / ".ccpr-state" / "runs" / f"{run_id}.md").read_text()
    _run_commands_of(refused.stderr, project_root)
    new = f".ccpr-docs/{old.removeprefix('docs/')}"
    assert (project_root / new).is_file()
    assert not (project_root / old).exists()
    assert run_ccpr(project_root, "step", "done", "investigate").returncode == 0


def test_a_tracked_old_file_is_moved_with_git_mv(tmp_path):
    project_root, run_id = _started_run(tmp_path)
    old = f"docs/reviews/{run_id}-review.md"
    _write(project_root, old)
    commit_all(project_root, "old review")

    refused = run_ccpr(project_root, "step", "done", "investigate")

    assert f"git mv {old} .ccpr-docs/reviews/" in refused.stderr
    _run_commands_of(refused.stderr, project_root)
    status = subprocess.run(["git", "status", "--porcelain"], cwd=project_root, capture_output=True, text=True).stdout
    assert f"R  {old} -> .ccpr-docs/reviews/{run_id}-review.md" in status


def test_the_projects_own_files_under_docs_pass(tmp_path):
    project_root, _ = _started_run(tmp_path)
    _write(project_root, "docs/reviews/notes.md")
    _write(project_root, "docs/reviews/some-other-run-x.md")
    _write(project_root, "docs/project/readme.md")
    _write(project_root, "docs/retros/2024-summary.md")

    result = run_ccpr(project_root, "step", "done", "investigate")

    assert result.returncode == 0, result.stderr


def test_a_run_file_of_a_closed_run_makes_its_documents_ccprs(tmp_path):
    project_root = make_project(tmp_path)
    _write(project_root, ".ccpr-state/runs/bugfix-0001.md", "---\n---\n")
    _write(project_root, "docs/reviews/bugfix-0001-review.md")
    _write(project_root, "docs/reviews/bugfix-00010-review.md")

    assert find_legacy_outputs(project_root) == ["docs/reviews/bugfix-0001-review.md"]


def test_a_file_in_a_new_location_is_not_legacy(tmp_path):
    project_root, run_id = _started_run(tmp_path)
    _write(project_root, f".ccpr-docs/reviews/{run_id}-review.md")
    _write(project_root, "docs/reviews/subdir/x.md")

    assert find_legacy_outputs(project_root) == []


def test_a_gate_pass_refuses_a_file_of_the_old_layout_and_does_not_pass_the_phase(tmp_path):
    project_root, run_id = _started_run(tmp_path)
    assert run_ccpr(project_root, "step", "done", "investigate").returncode == 0
    assert run_ccpr(project_root, "outcome", "bug").returncode == 0
    old = f"docs/bugfix/{run_id}-triage.md"
    _write(project_root, old)

    refused = run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass")

    assert refused.returncode == 1
    assert old in refused.stderr
    status = json.loads(run_ccpr(project_root, "status", "--json").stdout)
    assert status["phase"] == "triage"
    _run_commands_of(refused.stderr, project_root)
    assert run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass").returncode == 0


def test_an_artifact_criterion_fails_naming_the_move_while_an_old_file_exists(tmp_path):
    project_root, run_id = _docs_project(tmp_path, ".ccpr-docs/reviews/{run}-review.md")
    _write(project_root, f".ccpr-docs/reviews/{run_id}-review.md")
    old = f"docs/reviews/{run_id}-old-review.md"
    _write(project_root, old)

    refused = run_ccpr(project_root, "gate", "--json")

    result = json.loads(refused.stdout)["criteria"][0]
    assert result["status"] == "error"
    assert old in result["detail"]
    _run_commands_of(result["detail"], project_root)
    passed = run_ccpr(project_root, "gate", "--json")
    assert json.loads(passed.stdout)["criteria"][0]["status"] == "pass"


def test_a_phase_that_declares_a_path_of_the_old_layout_is_not_checked(tmp_path):
    project_root, run_id = _docs_project(tmp_path, "docs/reviews/{run}-review.md")
    _write(project_root, f"docs/reviews/{run_id}-review.md")

    result = run_ccpr(project_root, "gate", "--json")

    assert json.loads(result.stdout)["criteria"][0]["status"] == "pass"


TWO_PHASE_RECIPE_MD = RECIPE_MD.replace("  - use: docs-phase\n", "  - use: docs-phase\n  - use: other-phase\n")
STEP_MD = "---\nid: write\nagent: debugger\n---\nWrite the document.\n"


def _two_phase_project(tmp_path, other_output):
    """A recipe whose first phase outputs a new-layout path and whose other phase outputs `other_output`."""
    project_root = make_project(tmp_path)
    first = PHASE_MD.format(output=".ccpr-docs/reviews/{run}-review.md").replace("steps: []", "steps: [write]")
    other = PHASE_MD.format(output=other_output).replace("id: docs-phase", "id: other-phase")
    _write(project_root, ".ccpr-custom/recipes/docs-recipe.md", TWO_PHASE_RECIPE_MD)
    _write(project_root, ".ccpr-custom/phases/docs-phase/manifest.md", first)
    _write(project_root, ".ccpr-custom/phases/docs-phase/write.md", STEP_MD)
    _write(project_root, ".ccpr-custom/phases/other-phase/manifest.md", other)
    commit_all(project_root, "own recipe")
    run_id = json.loads(run_ccpr(project_root, "runs", "start", "docs-recipe", "--json").stdout)["run"]
    return project_root, run_id


def test_an_old_path_declared_by_another_phase_of_the_recipe_lets_step_done_and_the_gate_pass(tmp_path):
    project_root, run_id = _two_phase_project(tmp_path, "docs/reviews/{run}-review.md")
    _write(project_root, f".ccpr-docs/reviews/{run_id}-review.md")
    _write(project_root, f"docs/reviews/{run_id}-review.md")

    step = run_ccpr(project_root, "step", "done", "write")
    gate = run_ccpr(project_root, "gate", "--json")

    assert step.returncode == 0, step.stderr
    assert json.loads(gate.stdout)["criteria"][0]["status"] == "pass"


def test_a_recipe_that_declares_no_old_path_in_any_phase_refuses_step_done(tmp_path):
    project_root, run_id = _two_phase_project(tmp_path, ".ccpr-docs/retros/{run}-retro.md")
    _write(project_root, f".ccpr-docs/reviews/{run_id}-review.md")
    old = f"docs/reviews/{run_id}-review.md"
    _write(project_root, old)

    step = run_ccpr(project_root, "step", "done", "write")

    assert step.returncode == 1
    assert old in step.stderr


def test_a_recipe_that_declares_no_old_path_in_any_phase_fails_the_gate_while_an_old_file_exists(tmp_path):
    project_root, run_id = _two_phase_project(tmp_path, ".ccpr-docs/retros/{run}-retro.md")
    _write(project_root, f".ccpr-docs/reviews/{run_id}-review.md")
    assert run_ccpr(project_root, "step", "done", "write").returncode == 0
    old = f"docs/reviews/{run_id}-review.md"
    _write(project_root, old)

    gate = run_ccpr(project_root, "gate", "--json")

    criterion = json.loads(gate.stdout)["criteria"][0]
    assert criterion["status"] == "error"
    assert old in criterion["detail"]


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("docs/project/concept.md", True),
        ("docs/reviews/x.md", True),
        ("docs/releases/x.md", True),
        (".ccpr-docs/reviews/x.md", False),
        ("docs/adr/0001.md", False),
        ("docs/reviewsx/a.md", False),
    ],
)
def test_is_legacy_path(path, expected):
    assert is_legacy_path(path) is expected


def test_a_document_under_ccpr_docs_is_committed_at_the_gate_pass(tmp_path):
    project_root, run_id = _docs_project(tmp_path, ".ccpr-docs/reviews/{run}-review.md")
    report = f".ccpr-docs/reviews/{run_id}-review.md"
    _write(project_root, report)

    passed = run_ccpr(project_root, "gate", "--json")

    assert passed.returncode == 0, passed.stderr
    tracked = subprocess.run(["git", "ls-files", report], cwd=project_root, capture_output=True, text=True).stdout
    assert tracked.strip() == report


def test_init_leaves_ccpr_docs_unignored_and_writes_no_ignore_for_it(tmp_path):
    from ccpr.engine import gitops
    from ccpr.install.run import EXIT_OK, run_init
    from ccpr.paths import data_root

    project_root = make_project(tmp_path)
    assert run_init(data_root=data_root(), project=project_root, non_interactive=True).exit_code == EXIT_OK

    assert not gitops.is_ignored(project_root, ".ccpr-docs/reviews/x-review.md")
    assert not gitops.is_ignored(project_root, ".ccpr-docs/project/concept.md")
    gitignore = project_root / ".gitignore"
    assert ".ccpr-docs" not in (gitignore.read_text(encoding="utf-8") if gitignore.exists() else "")
