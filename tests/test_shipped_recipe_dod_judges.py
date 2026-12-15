"""The shipped recipes' definitions of done must be judgeable: the DoD runs
while the run is in its last phase, so a free-form criterion needs a judge
the team guard allows at that point.
"""

import json

from _bugfix_recipe_test_helpers import make_real_project, reach_dod_due, reach_fix_phase
from _cli_engine_test_helpers import run_ccpr

from ccpr.engine.gate import phase_criteria
from ccpr.hooks.team import allowed_agents
from ccpr.paths import data_root
from ccpr.resolver import resolve


def _shipped_recipes():
    resolution = resolve(data_root())
    assert not resolution.errors
    return resolution.recipes


def _allowed(resolved, entry, *, dod_due):
    return allowed_agents(resolved, entry, dod_due=dod_due, criteria=phase_criteria(None, entry, None))


def test_bugfix_dod_judge_for_the_regression_test_is_allowed_only_while_the_dod_is_due():
    resolved = _shipped_recipes()["bugfix"]
    retro = resolved.entry("retro")

    assert "debugger" in _allowed(resolved, retro, dod_due=True)
    assert "debugger" not in _allowed(resolved, retro, dod_due=False)


def test_bugfix_dod_gate_names_debugger_as_judge_of_the_regression_test_criterion(tmp_path):
    project_root = make_real_project(tmp_path)
    run_id = json.loads(run_ccpr(project_root, "runs", "start", "bugfix", "--json").stdout)["run"]
    reach_fix_phase(project_root, run_id)
    reach_dod_due(project_root, run_id)

    gate = run_ccpr(project_root, "gate", "--non-interactive", "--json")

    criteria = {c["id"]: c for c in json.loads(gate.stdout)["criteria"]}
    assert criteria["dod[0]"]["status"] == "pending"
    assert criteria["dod[0]"]["judge"] == "debugger"


def test_every_shipped_recipe_artifact_dod_criterion_names_a_path():
    # A `manual` criterion is free-form too, but the human judges it via
    # `gate-manual` on purpose; a `review` criterion names its judge in `by`,
    # which the team guard allows while the DoD is due. So only a path-less
    # `artifact` can be left without a judge.
    for recipe_id, resolved in _shipped_recipes().items():
        for index, criterion in enumerate(resolved.recipe.dod or []):
            if criterion.type == "artifact":
                assert criterion.path is not None, f"recipe {recipe_id!r} dod[{index}] is an artifact without a path"
