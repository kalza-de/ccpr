"""Tests for the recipe schema and its cross-field rules."""

from ccpr.schema.loader import load_dataclass
from ccpr.schema.recipe import PhaseEntry, Recipe

VALID = {
    "id": "bugfix",
    "version": 1,
    "title": "Bugfix",
    "summary": "Fix a reported bug end to end.",
    "work_item": {"mode": "required", "types": ["bug"]},
    "phases": [
        {"use": "p5-implementation"},
        {
            "use": "p6-quality",
            "team": [],
            "outcomes": {"pass": "continue", "fail": "end:regression"},
        },
    ],
}


def test_valid_recipe_loads_without_issues():
    instance, issues = load_dataclass(VALID, Recipe)

    assert issues == []
    assert instance.id == "bugfix"
    assert instance.phases[1].team == []


def test_phase_entry_mcp_tools_is_rejected_as_removed():
    data = {**VALID, "phases": [{"use": "p5-implementation", "mcp_tools": ["mcp__github__*"]}]}

    instance, issues = load_dataclass(data, Recipe)

    assert instance is None
    assert any(i.field_path == "phases[0].mcp_tools" and "removed" in i.reason for i in issues), issues


def test_id_must_be_kebab_case():
    data = {**VALID, "id": "Not_Kebab"}

    instance, issues = load_dataclass(data, Recipe)

    assert instance is None
    assert any("id" in i.reason.lower() for i in issues)


def test_id_regex_rejects_trailing_newline():
    data = {**VALID, "id": "bugfix\n"}

    instance, issues = load_dataclass(data, Recipe)

    assert instance is None
    assert any("id" in i.reason.lower() for i in issues)


def test_version_must_be_at_least_one():
    data = {**VALID, "version": 0}

    instance, issues = load_dataclass(data, Recipe)

    assert instance is None
    assert any("version" in i.reason.lower() for i in issues)


def test_phases_must_not_be_empty():
    data = {**VALID, "phases": []}

    instance, issues = load_dataclass(data, Recipe)

    assert instance is None
    assert any("phases" in i.reason.lower() for i in issues)


def test_based_on_must_look_like_id_at_version():
    data = {**VALID, "based_on": "not-valid"}

    instance, issues = load_dataclass(data, Recipe)

    assert instance is None
    assert any("based_on" in i.reason.lower() for i in issues)


def test_based_on_valid_format_passes():
    data = {**VALID, "based_on": "bugfix@1"}

    instance, issues = load_dataclass(data, Recipe)

    assert issues == []
    assert instance.based_on == "bugfix@1"


def test_outcome_target_must_be_continue_end_or_handoff():
    data = {
        **VALID,
        "phases": [{"use": "p5-implementation", "outcomes": {"weird": "??"}}],
    }

    instance, issues = load_dataclass(data, Recipe)

    assert instance is None
    assert any("outcomes" in i.reason for i in issues)


def test_outcome_target_handoff_with_valid_recipe_id_passes():
    data = {
        **VALID,
        "phases": [{"use": "p5-implementation", "outcomes": {"escalate": "handoff:security-review"}}],
    }

    instance, issues = load_dataclass(data, Recipe)

    assert issues == []


def test_phase_entry_repeat_accepts_per_sprint():
    entry, issues = load_dataclass({"use": "p5-implementation", "repeat": "per-sprint"}, PhaseEntry)

    assert issues == []
    assert entry.repeat == "per-sprint"


def test_work_item_mode_rejects_unknown_value():
    data = {**VALID, "work_item": {"mode": "sometimes"}}

    instance, issues = load_dataclass(data, Recipe)

    assert instance is None
    assert any(i.field_path == "work_item.mode" for i in issues)


def test_work_item_types_rejects_a_value_outside_the_work_item_type_enum():
    data = {**VALID, "work_item": {"mode": "required", "types": ["fix"]}}

    instance, issues = load_dataclass(data, Recipe)

    assert instance is None
    assert any("work_item.types" in i.field_path for i in issues)


def test_milestone_defaults_to_mode_none_when_omitted():
    instance, issues = load_dataclass(VALID, Recipe)

    assert issues == []
    assert instance.milestone.mode == "none"


def test_milestone_mode_accepts_required():
    data = {**VALID, "milestone": {"mode": "required"}}

    instance, issues = load_dataclass(data, Recipe)

    assert issues == []
    assert instance.milestone.mode == "required"


def test_milestone_mode_rejects_unknown_value():
    data = {**VALID, "milestone": {"mode": "sometimes"}}

    instance, issues = load_dataclass(data, Recipe)

    assert instance is None
    assert any(i.field_path == "milestone.mode" for i in issues)


# --- dod workitems criteria vs work_item/milestone policy (IC-17, M4) -------


def test_dod_epic_done_requires_a_work_item_mode_that_is_not_none():
    data = {
        **VALID,
        "work_item": {"mode": "none"},
        "dod": [{"type": "workitems", "check": "epic-done"}],
    }

    instance, issues = load_dataclass(data, Recipe)

    assert instance is None
    assert any("epic-done" in i.reason and "work_item.mode" in i.reason for i in issues)


def test_dod_epic_planned_requires_work_item_types_to_allow_an_epic():
    data = {
        **VALID,
        "work_item": {"mode": "required", "types": ["bug"]},
        "dod": [{"type": "workitems", "check": "epic-planned"}],
    }

    instance, issues = load_dataclass(data, Recipe)

    assert instance is None
    assert any("epic-planned" in i.reason and "epic" in i.reason for i in issues)


def test_dod_milestone_done_requires_a_milestone_mode_that_is_not_none():
    data = {
        **VALID,
        "milestone": {"mode": "none"},
        "dod": [{"type": "workitems", "check": "milestone-done"}],
    }

    instance, issues = load_dataclass(data, Recipe)

    assert instance is None
    assert any("milestone-done" in i.reason and "milestone.mode" in i.reason for i in issues)


def test_dod_milestone_released_requires_a_milestone_mode_that_is_not_none():
    data = {
        **VALID,
        "milestone": {"mode": "none"},
        "dod": [{"type": "workitems", "check": "milestone-released"}],
    }

    instance, issues = load_dataclass(data, Recipe)

    assert instance is None
    assert any("milestone-released" in i.reason and "milestone.mode" in i.reason for i in issues)


def test_dod_milestone_exists_needs_neither_a_work_item_nor_a_milestone():
    data = {
        **VALID,
        "work_item": {"mode": "none"},
        "milestone": {"mode": "none"},
        "dod": [{"type": "workitems", "check": "milestone-exists"}],
    }

    instance, issues = load_dataclass(data, Recipe)

    assert issues == []
    assert instance.dod[0].check == "milestone-exists"


def test_dod_epic_done_with_a_matching_work_item_policy_passes():
    data = {
        **VALID,
        "work_item": {"mode": "required", "types": ["epic"]},
        "dod": [{"type": "workitems", "check": "epic-done"}],
    }

    instance, issues = load_dataclass(data, Recipe)

    assert issues == []
    assert instance.dod[0].check == "epic-done"


def test_dod_epic_bound_requires_a_work_item_mode_that_is_not_none():
    data = {
        **VALID,
        "work_item": {"mode": "none"},
        "dod": [{"type": "workitems", "check": "epic-bound"}],
    }

    instance, issues = load_dataclass(data, Recipe)

    assert instance is None
    assert any("epic-bound" in i.reason and "work_item.mode" in i.reason for i in issues)


def test_dod_epic_bound_is_valid_for_a_later_mode_recipe():
    data = {
        **VALID,
        "work_item": {"mode": "later"},
        "dod": [{"type": "workitems", "check": "epic-bound"}],
    }

    instance, issues = load_dataclass(data, Recipe)

    assert issues == []
    assert instance.dod[0].check == "epic-bound"


def test_a_recipe_cannot_declare_a_step_unattended():
    # Only a step file declares it; a recipe's phase entry or the recipe itself has no such field.
    entry = {"use": "p5-sprint", "unattended": True}
    _instance, issues = load_dataclass(entry, PhaseEntry)
    recipe = {**VALID, "unattended": True}
    _instance, recipe_issues = load_dataclass(recipe, Recipe)

    assert any(i.field_path == "unattended" for i in issues)
    assert any(i.field_path == "unattended" for i in recipe_issues)


def test_requires_defaults_to_none_and_accepts_inbox_empty():
    without, issues_without = load_dataclass(VALID, Recipe)
    with_field, issues_with = load_dataclass({**VALID, "requires": ["inbox-empty"]}, Recipe)

    assert issues_without == [] and issues_with == []
    assert without.requires is None
    assert with_field.requires == ["inbox-empty"]


def test_requires_rejects_an_unknown_value():
    instance, issues = load_dataclass({**VALID, "requires": ["coffee-hot"]}, Recipe)

    assert instance is None
    assert any(i.field_path == "requires[0]" for i in issues), issues


def test_worktree_defaults_to_false_and_accepts_a_boolean():
    without, issues_without = load_dataclass(VALID, Recipe)
    enabled, issues_enabled = load_dataclass({**VALID, "worktree": True}, Recipe)

    assert issues_without == [] and issues_enabled == []
    assert without.worktree is False
    assert enabled.worktree is True


def test_worktree_rejects_a_non_boolean():
    instance, issues = load_dataclass({**VALID, "worktree": "yes"}, Recipe)

    assert instance is None
    assert any(i.field_path == "worktree" for i in issues), issues
