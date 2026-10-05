"""Tests for the recipe resolver: multi-source loading plus the
cross-file reference checks the per-file schema pipeline can't do on
its own (unknown phase/agent/handoff references, duplicate ids,
orphan/missing step files, based_on staleness, ...).
"""

from pathlib import Path

from ccpr.resolver import resolve
from ccpr.schema.config import ProjectConfig, WorkItemsConfig

FIXTURES = Path(__file__).parent / "fixtures" / "resolver"
REPO_ROOT = Path(__file__).resolve().parent.parent


def _config(**overrides):
    fields = {
        "version": 1,
        "work_items": WorkItemsConfig(provider="files"),
        "companion_level": "phase",
    }
    fields.update(overrides)
    return ProjectConfig(**fields)


def test_happy_path_resolves_with_no_errors_and_correct_effective_team():
    resolution = resolve(FIXTURES / "happy")

    assert resolution.errors == []
    assert resolution.warnings == []

    recipe = resolution.recipe("sample")
    assert recipe is not None
    assert len(recipe.phases) == 1

    entry = recipe.phases[0]
    assert entry.use == "build"
    # Recipe-level team override replaces the phase manifest's default team.
    assert entry.team == ["dev", "reviewer"]
    # Steps are resolved in declared order, with the parallel group flattened.
    assert [step.id for step in entry.steps] == ["implement", "review-a", "review-b"]


def test_resolved_phase_entry_exposes_parallel_group_boundaries():
    resolution = resolve(FIXTURES / "happy")

    entry = resolution.recipe("sample").phases[0]

    # `steps` flattens groups for callers that only need step order; a
    # step-runner deciding what may run concurrently needs the group
    # boundaries back, which `step_groups` restores.
    assert entry.step_groups == [["implement"], ["review-a", "review-b"]]


def test_resolved_phase_entry_exposes_each_steps_document_path():
    resolution = resolve(FIXTURES / "happy")

    entry = resolution.recipe("sample").phases[0]

    assert set(entry.step_paths) == {"implement", "review-a", "review-b"}
    assert entry.step_paths["implement"] == FIXTURES / "happy" / "phases" / "build" / "implement.md"


def test_resolved_phase_entry_exposes_the_manifests_mcp_tools_when_not_overridden():
    resolution = resolve(FIXTURES / "mcp_tools")

    assert resolution.errors == [], resolution.errors

    entry = resolution.recipe("sample").phases[0]
    assert entry.use == "declared"
    assert entry.mcp_tools == ["mcp__github__*"]


def test_resolved_phase_entry_mcp_tools_defaults_to_none_when_the_manifest_never_declares_it():
    resolution = resolve(FIXTURES / "mcp_tools")

    entry = resolution.recipe("sample").phases[1]
    assert entry.use == "unset"
    assert entry.mcp_tools is None


def test_recipe_phase_entry_mcp_tools_override_replaces_the_manifests_value():
    resolution = resolve(FIXTURES / "mcp_tools")

    entry = resolution.recipe("sample").phases[2]
    assert entry.use == "overridden"
    assert entry.mcp_tools == ["mcp__slack__*"]


def test_source_order_is_ccpr_root_only_when_no_other_sources_are_configured():
    resolution = resolve(FIXTURES / "happy")

    assert [s.kind for s in resolution.sources] == ["ccpr"]
    assert resolution.sources[0].root == FIXTURES / "happy"


def test_source_order_is_ccpr_root_then_recipe_sources_then_local():
    root = FIXTURES / "multi_source"
    config = _config(recipe_sources=["shared"])

    resolution = resolve(root, project_root=root, config=config)

    assert [s.kind for s in resolution.sources] == ["ccpr", "shared", "local"]
    assert resolution.sources[1].root == root / "shared"
    assert resolution.sources[2].root == root / ".ccpr-local"


def test_recipes_from_every_source_are_loaded_and_resolve_cleanly():
    root = FIXTURES / "multi_source"
    config = _config(recipe_sources=["shared"])

    resolution = resolve(root, project_root=root, config=config)

    assert resolution.errors == []
    assert resolution.recipe("from-ccpr") is not None
    assert resolution.recipe("from-shared") is not None
    assert resolution.recipe("from-local") is not None


def test_duplicate_recipe_id_across_sources_is_an_error_naming_both_paths():
    root = FIXTURES / "duplicate_recipe"

    resolution = resolve(root)

    duplicate_errors = [e for e in resolution.errors if "duplicate recipe id" in e.reason]
    assert len(duplicate_errors) == 1

    error = duplicate_errors[0]
    ccpr_copy = str(root / "recipes" / "foo.md")
    local_copy = str(root / ".ccpr-local" / "recipes" / "foo.md")
    # One location is the error's own file, the other is named in the reason.
    assert {error.file} <= {ccpr_copy, local_copy}
    assert ccpr_copy in error.reason or local_copy in error.reason


def test_duplicate_phase_id_across_sources_is_an_error_naming_both_paths():
    root = FIXTURES / "duplicate_phase"

    resolution = resolve(root)

    duplicate_errors = [e for e in resolution.errors if "duplicate phase id" in e.reason]
    assert len(duplicate_errors) == 1


def test_unknown_phase_in_use_is_an_error():
    resolution = resolve(FIXTURES / "unknown_phase_use")

    assert any(
        e.field == "phases[0].use" and "missing-phase" in e.reason for e in resolution.errors
    )


def test_duplicate_phase_use_within_one_recipe_is_an_error():
    """A recipe referencing the same phase id twice in its `phases`
    list would make `flow.next_action()`'s phase lookup ambiguous --
    `entry()`/`_next_entry()` both resolve the *first* matching
    entry, so a run actually on the second occurrence would silently
    use the first one's outcomes/steps and gate_passed() would advance
    to whatever follows the *first* occurrence, a real phase skip/repeat.
    Reject it here instead, at resolve time.
    """
    resolution = resolve(FIXTURES / "duplicate_phase_use_in_recipe")

    assert any(
        e.field == "phases[1].use" and "p1" in e.reason and "already used" in e.reason
        for e in resolution.errors
    )


def test_missing_step_file_is_an_error():
    resolution = resolve(FIXTURES / "missing_step_file")

    assert any("ghost" in e.reason for e in resolution.errors)


def test_orphan_step_file_is_an_error():
    resolution = resolve(FIXTURES / "orphan_step_file")

    orphan_path = str(FIXTURES / "orphan_step_file" / "phases" / "p1" / "b.md")
    assert any(e.file == orphan_path for e in resolution.errors)


def test_unknown_agent_in_team_is_an_error():
    resolution = resolve(FIXTURES / "unknown_agent_team")

    assert any("ghost-agent" in e.reason for e in resolution.errors)


def test_unknown_agent_in_gate_by_is_an_error():
    resolution = resolve(FIXTURES / "unknown_agent_gate_by")

    assert any("ghost-agent" in e.reason for e in resolution.errors)


def test_unknown_agent_in_review_criterion_by_is_an_error():
    resolution = resolve(FIXTURES / "unknown_agent_review")

    assert any("ghost-agent" in e.reason for e in resolution.errors)


def test_unknown_agent_in_step_file_is_an_error():
    resolution = resolve(FIXTURES / "unknown_agent_step")

    assert any("ghost-agent" in e.reason for e in resolution.errors)


def test_orchestrator_reserved_step_agent_resolves_with_no_agent_file():
    # "orchestrator" is a reserved step `agent` value for a step the
    # main Claude Code session performs itself (no subagent launch, so
    # no `agents/orchestrator.md` file exists or should ever be
    # required) -- see the `tutor` recipe's `explain` step. This
    # fixture has no `agents/` directory at all, so any non-reserved
    # `agent` value would fail here exactly like `unknown_agent_step`
    # above.
    resolution = resolve(FIXTURES / "orchestrator_step_agent")

    assert resolution.errors == []


def test_agents_directory_may_not_define_a_real_orchestrator_agent():
    # The reserved step value "orchestrator" (ORCHESTRATOR_AGENT) only
    # stays safe as a sentinel for "no subagent, the orchestrator
    # itself" as long as no real `agents/orchestrator.md` can ever
    # shadow it -- otherwise a step's `agent: orchestrator` would
    # become ambiguous between the sentinel and a real, launchable
    # agent. Reject the file outright instead of silently accepting it.
    resolution = resolve(FIXTURES / "orchestrator_agent_file_reserved")

    assert any(
        "orchestrator" in e.reason and "reserved" in e.reason for e in resolution.errors
    )


def test_recipe_team_override_reintroducing_gate_by_is_an_error():
    resolution = resolve(FIXTURES / "team_override_gate_by_conflict")

    assert any("gate_by" in e.reason and "qa" in e.reason for e in resolution.errors)


def test_review_judge_in_team_without_fresh_is_an_error():
    resolution = resolve(FIXTURES / "review_judge_in_team")

    p1_path = str(FIXTURES / "review_judge_in_team" / "phases" / "p1" / "manifest.md")
    assert any(e.file == p1_path and "qa" in e.reason and "fresh" in e.reason for e in resolution.errors)


def test_review_judge_in_team_with_fresh_is_not_an_error():
    resolution = resolve(FIXTURES / "review_judge_in_team")

    p2_path = str(FIXTURES / "review_judge_in_team" / "phases" / "p2" / "manifest.md")
    assert not any(e.file == p2_path for e in resolution.errors)


def test_unknown_handoff_target_is_an_error():
    resolution = resolve(FIXTURES / "unknown_handoff")

    assert any("missing-recipe" in e.reason for e in resolution.errors)


def test_exit_workitems_criterion_needing_an_epic_against_a_none_work_item_mode_is_an_error():
    """Regression (IC-17 fix pass, M4): a phase manifest's `exit`
    criterion is checked against *each recipe that actually uses it*
    (a manifest can be shared across recipes with different
    policies), unlike `ccpr.schema.recipe.Recipe.validate()`, which
    only ever sees its own `dod`. Without this check, an `epic-done`/
    `epic-planned`/`milestone-done` exit criterion could sit on a phase
    a recipe resolves to `work_item.mode: none` (or a `milestone.
    mode: none`) -- that phase's gate could then never pass.
    """
    resolution = resolve(FIXTURES / "exit_workitems_criterion_policy_mismatch")

    assert any("epic-done" in e.reason and "work_item.mode" in e.reason for e in resolution.errors)


def test_based_on_older_version_is_a_warning_not_an_error():
    resolution = resolve(FIXTURES / "based_on")

    stale_path = str(FIXTURES / "based_on" / "recipes" / "copy-stale.md")
    assert any(w.file == stale_path for w in resolution.warnings)
    assert not any(e.file == stale_path for e in resolution.errors)


def test_based_on_current_or_newer_version_has_no_warning():
    resolution = resolve(FIXTURES / "based_on")

    current_path = str(FIXTURES / "based_on" / "recipes" / "copy-current.md")
    newer_path = str(FIXTURES / "based_on" / "recipes" / "copy-newer.md")
    assert not any(w.file in (current_path, newer_path) for w in resolution.warnings)
    assert not any(e.file in (current_path, newer_path) for e in resolution.errors)


def test_command_criterion_naming_a_command_the_config_lacks_is_not_a_resolver_error():
    # `commands` is empty until the planning phase writes it; the gate reports
    # a missing command when the criterion runs, the resolver does not.
    resolution = resolve(FIXTURES / "command_criterion", config=_config(commands={"tests": "pytest"}))

    assert not any("unknown-cmd" in e.reason for e in resolution.errors)


def test_command_criterion_without_any_commands_configured_is_not_a_resolver_error():
    resolution = resolve(FIXTURES / "command_criterion", config=_config())

    assert resolution.errors == []


def test_command_criterion_without_config_has_no_warning():
    resolution = resolve(FIXTURES / "command_criterion", config=None)

    assert resolution.errors == []
    assert resolution.warnings == []


def test_nonexistent_recipe_sources_path_is_an_error():
    root = FIXTURES / "missing_recipe_sources_path"
    config = _config(recipe_sources=["does-not-exist"])

    resolution = resolve(root, project_root=root, config=config)

    assert any("does-not-exist" in e.reason for e in resolution.errors)
    assert [s.kind for s in resolution.sources] == ["ccpr"]


def test_missing_ccpr_local_directory_is_not_an_error():
    resolution = resolve(FIXTURES / "happy")

    assert resolution.errors == []


def test_two_step_files_declaring_the_same_id_are_an_error_not_a_silent_overwrite():
    """A step id must equal its file stem, so two files can never share an id
    without one of them being rejected for the mismatch."""
    root = FIXTURES / "duplicate_step_id_in_phase"

    resolution = resolve(root)

    a_path = str(root / "phases" / "p1" / "a.md")
    b_path = str(root / "phases" / "p1" / "b.md")
    stem_errors = [e for e in resolution.errors if "filename stem" in e.reason]

    assert {e.file for e in stem_errors} == {a_path, b_path}


# ---------------------------------------------------------------------------
# ccpr's own shipped library phases (holistic-review, retro), resolved
# through a project recipe that uses both -- IC-26
# ---------------------------------------------------------------------------


def test_resolver_resolves_a_fixture_recipe_using_both_library_phases(tmp_path):
    project_root = tmp_path / "project"
    local_recipes = project_root / ".ccpr-local" / "recipes"
    local_recipes.mkdir(parents=True)
    (local_recipes / "release-check.md").write_text(
        """---
id: release-check
version: 1
title: Release Check
summary: Fixture recipe exercising both of ccpr's shipped library phases end to end.
work_item:
  mode: none
phases:
  - use: holistic-review
  - use: retro
dod:
  - type: manual
    check: "the release shipped"
---
# Release check

Fixture recipe used by the resolver test suite (IC-26).
"""
    )

    resolution = resolve(REPO_ROOT, project_root=project_root)

    assert resolution.errors == []
    recipe = resolution.recipe("release-check")
    assert recipe is not None
    assert [entry.use for entry in recipe.phases] == ["holistic-review", "retro"]


def test_resolver_resolves_the_real_bugfix_recipe_from_the_repo_root():
    # Unlike the fixture-based tests above, this resolves ccpr's own
    # shipped `bugfix` recipe (IC-28) -- a regression in the actual
    # shipped files, not just in resolver behaviour, fails this test.
    resolution = resolve(REPO_ROOT)

    assert resolution.errors == []
    recipe = resolution.recipe("bugfix")
    assert recipe is not None
    assert [entry.use for entry in recipe.phases] == ["triage", "fix", "review", "retro"]


OLD_LOCAL_DIR = ".ccpr-local/playbooks"


def _old_layout_errors(resolution):
    return [e for e in resolution.errors if e.field == OLD_LOCAL_DIR]


def test_old_playbooks_directory_in_ccpr_local_is_an_error_naming_the_path(tmp_path):
    old_dir = tmp_path / ".ccpr-local" / "playbooks"
    old_dir.mkdir(parents=True)
    (old_dir / "custom.md").write_text("---\nid: custom\n---\n")

    resolution = resolve(FIXTURES / "happy", project_root=tmp_path)

    errors = _old_layout_errors(resolution)
    assert [e.file for e in errors] == [str(old_dir)]
    assert "recipes/" in errors[0].reason


def test_old_playbooks_directory_is_refused_even_next_to_a_recipes_directory(tmp_path):
    (tmp_path / ".ccpr-local" / "playbooks").mkdir(parents=True)
    (tmp_path / ".ccpr-local" / "recipes").mkdir()

    resolution = resolve(FIXTURES / "happy", project_root=tmp_path)

    assert len(_old_layout_errors(resolution)) == 1


def test_playbooks_directory_in_a_recipe_source_is_not_an_error(tmp_path):
    (tmp_path / "infra" / "playbooks").mkdir(parents=True)

    resolution = resolve(FIXTURES / "happy", project_root=tmp_path, config=_config(recipe_sources=["infra", "."]))

    assert not any("playbooks" in e.file for e in resolution.errors)


def test_no_old_layout_error_without_a_playbooks_directory(tmp_path):
    (tmp_path / ".ccpr-local" / "recipes").mkdir(parents=True)

    resolution = resolve(FIXTURES / "happy", project_root=tmp_path)

    assert _old_layout_errors(resolution) == []


def test_resolved_recipe_entry_finds_a_phase_by_id_and_is_none_for_an_unknown_one():
    resolved = resolve(FIXTURES / "happy").recipe("sample")
    phase_id = resolved.phases[0].use

    assert resolved.entry(phase_id) is resolved.phases[0]
    assert resolved.entry("no-such-phase") is None
