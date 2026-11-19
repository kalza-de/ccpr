"""A phase manifest may reuse a step of another phase as `<phase-id>/<step-id>`;
the resolver checks the reference and hands out the other phase's step file
under the qualified id."""

import shutil
from pathlib import Path

import pytest

from ccpr.resolver import resolve

FIXTURE = Path(__file__).parent / "fixtures" / "resolver" / "step_reference"


def _copy(tmp_path):
    root = tmp_path / "src"
    shutil.copytree(FIXTURE, root)
    return root


def _set_build_steps(root, steps_yaml):
    manifest = root / "phases" / "build" / "manifest.md"
    text = manifest.read_text(encoding="utf-8")
    start = text.index("steps:\n")
    end = text.index("exit:\n")
    manifest.write_text(text[:start] + "steps:\n" + steps_yaml + text[end:], encoding="utf-8")


def _reasons(resolution):
    return [f"{i.field}: {i.reason}" for i in resolution.errors]


def test_a_qualified_step_resolves_to_the_other_phases_step_file():
    resolution = resolve(FIXTURE)

    assert resolution.errors == []
    entry = resolution.recipe("sample").phases[0]
    assert [s.id for s in entry.steps] == ["implement", "audit/check", "audit/second"]
    assert entry.step_groups == [["implement"], ["audit/check", "audit/second"]]
    assert entry.step_paths["audit/check"] == FIXTURE / "phases" / "audit" / "check.md"
    assert [s.agent for s in entry.steps] == ["dev", "reviewer", "reviewer"]


def test_the_referenced_phases_own_steps_stay_unchanged():
    entry = resolve(FIXTURE).recipe("sample").phases[1]

    assert [s.id for s in entry.steps] == ["check", "second"]


def test_a_qualified_step_is_found_in_a_later_source(tmp_path):
    root = _copy(tmp_path)
    local = tmp_path / ".ccpr-custom"
    (local / "phases").mkdir(parents=True)
    shutil.move(str(root / "phases" / "audit"), str(local / "phases" / "audit"))
    # the recipe still lists the audit phase, which now lives in the local source
    resolution = resolve(root, project_root=tmp_path)

    assert resolution.errors == [], resolution.errors
    entry = resolution.recipe("sample").phases[0]
    assert entry.step_paths["audit/check"] == local / "phases" / "audit" / "check.md"


def test_an_unknown_referenced_phase_is_an_error_naming_the_reference(tmp_path):
    root = _copy(tmp_path)
    _set_build_steps(root, "  - implement\n  - nowhere/check\n")

    assert any("'nowhere/check'" in r and "phase 'nowhere' not found" in r for r in _reasons(resolve(root)))


def test_an_unknown_referenced_step_is_an_error_naming_the_reference(tmp_path):
    root = _copy(tmp_path)
    _set_build_steps(root, "  - implement\n  - audit/missing\n")

    assert any("'audit/missing'" in r and "no step file 'missing.md'" in r for r in _reasons(resolve(root)))


def test_a_phase_referencing_its_own_step_in_qualified_form_is_an_error(tmp_path):
    root = _copy(tmp_path)
    _set_build_steps(root, "  - implement\n  - build/implement\n")

    assert any("'build/implement'" in r and "its own steps" in r for r in _reasons(resolve(root)))


def test_a_duplicate_qualified_step_is_an_error(tmp_path):
    root = _copy(tmp_path)
    _set_build_steps(root, "  - implement\n  - audit/check\n  - audit/check\n")

    assert any("duplicate step id 'audit/check'" in r for r in _reasons(resolve(root)))


@pytest.mark.parametrize(
    "ref",
    [
        "../audit/check",
        "audit/../check",
        "/audit/check",
        "audit//check",
        "audit/",
        "/check",
        "a/b/c",
        "audit/check/",
        "Audit/check",
        "audit/Check",
        "audit/check.md",
    ],
)
def test_traversal_shaped_references_are_rejected(tmp_path, ref):
    root = _copy(tmp_path)
    _set_build_steps(root, f'  - implement\n  - "{ref}"\n')

    resolution = resolve(root)

    assert any("invalid step reference" in i.reason and repr(ref) in i.reason for i in resolution.errors), (
        resolution.errors
    )


def test_a_referenced_step_with_an_unknown_agent_is_an_error(tmp_path):
    root = _copy(tmp_path)
    (root / "phases" / "audit" / "check.md").write_text("---\nid: check\nagent: ghost\n---\nCheck.\n", encoding="utf-8")

    assert any("unknown agent 'ghost'" in r for r in _reasons(resolve(root)))


def test_a_referenced_step_may_use_the_orchestrator_sentinel(tmp_path):
    root = _copy(tmp_path)
    (root / "phases" / "audit" / "check.md").write_text(
        "---\nid: check\nagent: orchestrator\n---\nCheck.\n", encoding="utf-8"
    )

    assert resolve(root).errors == []


def test_the_referenced_phases_manifest_is_not_pulled_in():
    entry = resolve(FIXTURE).recipe("sample").phases[0]

    assert entry.team == ["dev", "reviewer"]
    assert entry.manifest.exit[0].check == "build phase is done"


def _set_build_team(root, members):
    manifest = root / "phases" / "build" / "manifest.md"
    text = manifest.read_text(encoding="utf-8")
    start = text.index("team:\n")
    end = text.index("gate_by:")
    manifest.write_text(
        text[:start] + "team:\n" + "".join(f"  - {m}\n" for m in members) + text[end:], encoding="utf-8"
    )


def _set_recipe_team(root, members):
    recipe = root / "recipes" / "sample.md"
    text = recipe.read_text(encoding="utf-8")
    team = "".join(f"      - {m}\n" for m in members)
    recipe.write_text(text.replace("  - use: build\n", f"  - use: build\n    team:\n{team}"), encoding="utf-8")


def test_a_local_step_agent_outside_the_team_is_an_error_naming_phase_step_and_agent(tmp_path):
    root = _copy(tmp_path)
    _set_build_team(root, ["reviewer"])

    reasons = _reasons(resolve(root))

    assert any("phase 'build'" in r and "step 'implement'" in r and "agent 'dev'" in r for r in reasons), reasons


def test_a_referenced_step_agent_outside_the_team_is_an_error(tmp_path):
    root = _copy(tmp_path)
    _set_build_team(root, ["dev"])

    reasons = _reasons(resolve(root))

    assert any("phase 'build'" in r and "step 'audit/check'" in r and "agent 'reviewer'" in r for r in reasons), reasons


def test_a_recipe_team_override_that_adds_the_agent_makes_the_phase_valid(tmp_path):
    root = _copy(tmp_path)
    _set_build_team(root, ["dev"])
    _set_recipe_team(root, ["dev", "reviewer"])

    assert resolve(root).errors == []


def test_a_recipe_team_override_that_drops_the_agent_is_an_error(tmp_path):
    root = _copy(tmp_path)
    _set_recipe_team(root, ["dev"])

    reasons = _reasons(resolve(root))

    assert any("step 'audit/check'" in r and "agent 'reviewer'" in r and "team" in r for r in reasons), reasons


def test_the_orchestrator_agent_needs_no_team_membership(tmp_path):
    root = _copy(tmp_path)
    (root / "phases" / "build" / "implement.md").write_text(
        "---\nid: implement\nagent: orchestrator\n---\nDo it.\n", encoding="utf-8"
    )
    _set_build_team(root, ["reviewer"])

    assert resolve(root).errors == []


def test_a_phase_no_recipe_uses_is_checked_against_its_manifest_team(tmp_path):
    root = _copy(tmp_path)
    (root / "recipes" / "sample.md").write_text(
        (root / "recipes" / "sample.md").read_text(encoding="utf-8").replace("  - use: build\n", ""),
        encoding="utf-8",
    )
    _set_build_team(root, ["dev"])

    assert any("phase 'build'" in r and "agent 'reviewer'" in r for r in _reasons(resolve(root)))


def test_a_referenced_step_file_that_fails_to_load_is_reported_as_not_found_or_invalid(tmp_path):
    root = _copy(tmp_path)
    (root / "phases" / "audit" / "check.md").write_text("---\nid: check\n---\nCheck.\n", encoding="utf-8")

    assert any("'audit/check'" in r and "not found or invalid" in r for r in _reasons(resolve(root)))


def test_a_local_step_whose_id_differs_from_its_file_stem_is_an_error(tmp_path):
    root = _copy(tmp_path)
    (root / "phases" / "build" / "implement.md").write_text(
        "---\nid: other\nagent: dev\n---\nImplement.\n", encoding="utf-8"
    )

    assert any("filename stem 'implement'" in r for r in _reasons(resolve(root)))


def test_a_referenced_step_whose_id_differs_from_its_file_stem_is_an_error(tmp_path):
    root = _copy(tmp_path)
    (root / "phases" / "audit" / "check.md").write_text(
        "---\nid: other\nagent: reviewer\n---\nCheck.\n", encoding="utf-8"
    )

    reasons = _reasons(resolve(root))
    assert any("filename stem 'check'" in r for r in reasons), reasons


def test_a_core_agent_that_may_be_spawned_still_needs_team_membership_to_own_a_step(tmp_path):
    """The static rule is stricter than the runtime guard on purpose: agents
    like `wingman` may be spawned at run time but may not own a step unless
    they are in the phase's effective team."""
    root = _copy(tmp_path)
    (root / "agents" / "wingman.md").write_text(
        "---\nname: wingman\ndescription: Fixture wingman agent.\n---\nFixture agent.\n", encoding="utf-8"
    )
    (root / "phases" / "build" / "implement.md").write_text(
        "---\nid: implement\nagent: wingman\n---\nImplement.\n", encoding="utf-8"
    )

    reasons = _reasons(resolve(root))

    assert any("step 'implement'" in r and "agent 'wingman'" in r and "team" in r for r in reasons), reasons


def test_the_same_phase_id_in_two_sources_is_a_duplicate_id_error(tmp_path):
    root = _copy(tmp_path)
    local = tmp_path / ".ccpr-custom"
    shutil.copytree(root / "phases" / "audit", local / "phases" / "audit")

    resolution = resolve(root, project_root=tmp_path)

    assert any("audit" in i.reason and "duplicate" in i.reason.lower() for i in resolution.errors), resolution.errors


@pytest.mark.parametrize(
    "ref",
    ["аudit/check", ".audit/check", "audit/check "],
    ids=["cyrillic-look-alike", "leading-dot", "trailing-whitespace"],
)
def test_look_alike_and_padded_references_are_rejected(tmp_path, ref):
    root = _copy(tmp_path)
    _set_build_steps(root, f'  - implement\n  - "{ref}"\n')

    resolution = resolve(root)

    assert any("invalid step reference" in i.reason for i in resolution.errors), resolution.errors


def test_an_invalid_reference_inside_a_parallel_group_is_rejected(tmp_path):
    root = _copy(tmp_path)
    _set_build_steps(root, '  - implement\n  - parallel:\n      - audit/check\n      - "../audit/second"\n')

    resolution = resolve(root)

    assert any("invalid step reference" in i.reason and "../audit/second" in i.reason for i in resolution.errors), (
        resolution.errors
    )


def test_a_local_step_and_a_referenced_step_of_the_same_name_coexist(tmp_path):
    root = _copy(tmp_path)
    (root / "phases" / "build" / "check.md").write_text(
        "---\nid: check\nagent: dev\n---\nLocal check.\n", encoding="utf-8"
    )
    _set_build_steps(root, "  - implement\n  - check\n  - audit/check\n")

    resolution = resolve(root)

    assert resolution.errors == [], resolution.errors
    entry = resolution.recipe("sample").phases[0]
    assert [s.id for s in entry.steps] == ["implement", "check", "audit/check"]
    assert [s.agent for s in entry.steps] == ["dev", "dev", "reviewer"]
