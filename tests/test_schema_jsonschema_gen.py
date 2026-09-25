"""Tests for JSON Schema generation from the dataclass schemas."""

from dataclasses import dataclass
from typing import Literal

from ccpr.schema.jsonschema_gen import SCHEMA_REGISTRY, generate_schema
from ccpr.schema.step import Step


def test_generated_schema_uses_draft_2020_12():
    schema = generate_schema(Step)

    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"


def test_generated_schema_forbids_additional_properties():
    schema = generate_schema(Step)

    assert schema["additionalProperties"] is False


def test_required_fields_have_no_default():
    schema = generate_schema(Step)

    assert set(schema["required"]) == {"id", "agent"}


def test_optional_field_is_not_required():
    schema = generate_schema(Step)

    assert "model" not in schema["required"]


def test_field_comment_becomes_description():
    schema = generate_schema(Step)

    assert "delegated" in schema["properties"]["agent"]["description"]


def test_literal_field_becomes_string_enum():
    @dataclass
    class WithLiteral:
        mode: Literal["a", "b", "c"]  # which mode to use

    schema = generate_schema(WithLiteral)

    assert schema["properties"]["mode"]["type"] == "string"
    assert schema["properties"]["mode"]["enum"] == ["a", "b", "c"]


def test_nested_dataclass_becomes_a_ref_in_defs():
    from ccpr.schema.playbook import Playbook

    schema = generate_schema(Playbook)

    assert schema["properties"]["work_item"]["$ref"] == "#/$defs/WorkItemPolicy"
    assert "WorkItemPolicy" in schema["$defs"]


def test_list_of_dataclass_items_is_array_of_ref():
    from ccpr.schema.playbook import Playbook

    schema = generate_schema(Playbook)

    assert schema["properties"]["phases"]["type"] == "array"
    assert schema["properties"]["phases"]["items"]["$ref"] == "#/$defs/PhaseEntry"


def test_tagged_union_becomes_anyof_of_refs():
    from ccpr.schema.phase import PhaseManifest

    schema = generate_schema(PhaseManifest)

    exit_items = schema["properties"]["exit"]["items"]
    assert "anyOf" in exit_items
    refs = {member["$ref"] for member in exit_items["anyOf"]}
    assert refs == {
        "#/$defs/ArtifactCriterion",
        "#/$defs/CommandCriterion",
        "#/$defs/ReviewCriterion",
        "#/$defs/ManualCriterion",
        "#/$defs/WorkItemsCriterion",
    }


def test_optional_field_is_nullable():
    schema = generate_schema(Step)

    model_schema = schema["properties"]["model"]
    assert {"type": "null"} in model_schema["anyOf"]


def test_free_key_mapping_uses_additional_properties_schema():
    from ccpr.schema.config import ProjectConfig

    schema = generate_schema(ProjectConfig)

    commands_schema = schema["properties"]["commands"]["anyOf"][0]
    assert commands_schema["type"] == "object"
    assert commands_schema["additionalProperties"] == {"type": "string"}


def test_field_comment_strips_a_leading_noqa_lint_directive():
    @dataclass
    class WithNoqaComment:
        # A long Literal line needing a lint suppression shouldn't leak
        # the suppression itself into the generated description.
        mode: str  # noqa: E501 -- which mode to use

    schema = generate_schema(WithNoqaComment)

    assert schema["properties"]["mode"]["description"] == "which mode to use"
    assert "noqa" not in schema["properties"]["mode"]["description"]


def test_registry_covers_all_ten_file_kinds():
    assert set(SCHEMA_REGISTRY) == {
        "playbook",
        "phase-manifest",
        "step",
        "agent",
        "run",
        "inbox-entry",
        "config",
        "regulatory-pack",
        "work-item",
        "milestones",
    }
