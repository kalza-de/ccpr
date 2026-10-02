"""`hooks.bound_phase.load_bound_phase()`: the team and MCP guards' shared
"find the phase of the run bound to this session" step, failing closed with a
reason on every inconsistency.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _engine_test_helpers import init_repo  # noqa: E402

import pytest  # noqa: E402

from ccpr.engine import runs, session  # noqa: E402
from ccpr.hooks.bound_phase import BoundPhaseBlock, load_bound_phase  # noqa: E402
from ccpr.resolver import resolve  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
SESSION = "sess-bound-phase"

RECIPE_MD = """---
id: local-recipe
version: 1
title: Local Recipe
summary: fixture
work_item:
  mode: none
phases:
{phases}
---
Fixture recipe.
"""

PHASE_MD = """---
id: {phase}
title: {phase}
tags: []
team: [debugger]
inputs: []
outputs: []
steps: []
exit:
  - type: manual
    check: done
---
Fixture phase.
"""


def _write_recipe(project, phases):
    local = project / ".ccpr-local"
    (local / "recipes").mkdir(parents=True, exist_ok=True)
    for phase in ("p1", "p2"):
        (local / "phases" / phase).mkdir(parents=True, exist_ok=True)
        (local / "phases" / phase / "manifest.md").write_text(PHASE_MD.format(phase=phase), encoding="utf-8")
    body = "\n".join(f"  - use: {phase}" for phase in phases)
    (local / "recipes" / "local-recipe.md").write_text(RECIPE_MD.format(phases=body), encoding="utf-8")


def _project_with_a_bound_run(tmp_path):
    project = init_repo(tmp_path / "project")
    _write_recipe(project, ["p1", "p2"])
    resolution = resolve(REPO_ROOT, project_root=project, config=None)
    run_state = runs.start(resolution, "local-recipe", project, REPO_ROOT)
    session.bind(project, SESSION, run_state.run)
    return project, run_state


def _payload(project, session_id=SESSION):
    return {"session_id": session_id, "cwd": str(project)}


def test_returns_the_bound_runs_state_recipe_and_phase_entry(tmp_path):
    project, run_state = _project_with_a_bound_run(tmp_path)

    bound = load_bound_phase(_payload(project), ccpr_root=REPO_ROOT, env={})

    assert bound.run_state.run == run_state.run
    assert bound.resolved.recipe.id == "local-recipe"
    assert bound.entry.use == "p1"


def test_no_bound_run_is_none_not_a_block(tmp_path):
    project = init_repo(tmp_path / "project")

    assert load_bound_phase(_payload(project), ccpr_root=REPO_ROOT, env={}) is None


def test_a_phase_the_recipe_no_longer_has_blocks_naming_phase_and_recipe(tmp_path):
    project, _ = _project_with_a_bound_run(tmp_path)
    _write_recipe(project, ["p2"])

    with pytest.raises(BoundPhaseBlock, match=r"phase 'p1' is not part of recipe 'local-recipe'"):
        load_bound_phase(_payload(project), ccpr_root=REPO_ROOT, env={})


@pytest.mark.parametrize(
    ("payload", "env", "message"),
    [
        ({"session_id": "../evil", "cwd": "."}, {}, "unsafe session_id"),
        ({"session_id": "s"}, {}, "could not determine the project root"),
    ],
)
def test_unusable_input_blocks_with_a_reason(payload, env, message):
    with pytest.raises(BoundPhaseBlock, match=message):
        load_bound_phase(payload, ccpr_root=REPO_ROOT, env=env)


def test_a_project_root_that_is_not_a_git_repository_blocks(tmp_path):
    with pytest.raises(BoundPhaseBlock, match="not a git repository"):
        load_bound_phase(_payload(tmp_path), ccpr_root=REPO_ROOT, env={})


def test_a_binding_whose_run_file_is_gone_blocks(tmp_path):
    project, run_state = _project_with_a_bound_run(tmp_path)
    (project / ".ccpr-state" / "runs" / f"{run_state.run}.md").unlink()

    with pytest.raises(BoundPhaseBlock, match="missing or invalid"):
        load_bound_phase(_payload(project), ccpr_root=REPO_ROOT, env={})
