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
    from ccpr.schema.recipe import Recipe

    schema = generate_schema(Recipe)

    assert schema["properties"]["work_item"]["$ref"] == "#/$defs/WorkItemPolicy"
    assert "WorkItemPolicy" in schema["$defs"]


def test_list_of_dataclass_items_is_array_of_ref():
    from ccpr.schema.recipe import Recipe

    schema = generate_schema(Recipe)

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
        "#/$defs/InboxCriterion",
        "#/$defs/SprintBranchCriterion",
        "#/$defs/UnchangedCriterion",
        "#/$defs/LandedCriterion",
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


def test_class_docstring_description_is_the_same_whether_or_not_python_kept_its_indentation():
    @dataclass
    class Documented:
        mode: str

    # Python 3.13+ strips docstring indentation at compile time; up to 3.12 it is kept.
    indented = "First line.\n\n    Second line\n    third line.\n    "
    dedented = "First line.\n\nSecond line\nthird line.\n"
    descriptions = set()
    for doc in (indented, dedented):
        Documented.__doc__ = doc
        descriptions.add(generate_schema(Documented)["description"])

    assert descriptions == {"First line.\n\nSecond line\nthird line."}


def test_annotated_list_gets_min_items():
    # NIT (round 3): the generator had no way at all to express a JSON
    # Schema constraint beyond what a plain type hint already carries
    # -- typing.Annotated[list[X], MinItems(n)] is the minimal way to
    # add one without touching the runtime YAML loader at all (it
    # calls typing.get_type_hints() without include_extras=True, which
    # strips Annotated metadata transparently -- see jsonschema_gen's
    # own module docstring on why this is safe).
    from typing import Annotated

    from ccpr.schema.jsonschema_gen import MinItems

    @dataclass
    class WithMinItems:
        values: Annotated[list[str], MinItems(1)]

    schema = generate_schema(WithMinItems)

    values_schema = schema["properties"]["values"]
    assert values_schema["type"] == "array"
    assert values_schema["items"] == {"type": "string"}
    assert values_schema["minItems"] == 1


def test_annotated_string_gets_max_length():
    from typing import Annotated

    from ccpr.schema.jsonschema_gen import MaxLength

    @dataclass
    class WithMaxLength:
        text: Annotated[str, MaxLength(5)]

    schema = generate_schema(WithMaxLength)

    assert schema["properties"]["text"] == {"type": "string", "maxLength": 5}


def test_annotated_int_gets_minimum():
    from typing import Annotated

    from ccpr.schema.jsonschema_gen import Minimum

    @dataclass
    class WithMinimum:
        count: Annotated[int, Minimum(5)]

    schema = generate_schema(WithMinimum)

    assert schema["properties"]["count"] == {"type": "integer", "minimum": 5}


def test_agent_schema_documents_the_auto_compact_window_minimum():
    from ccpr.schema.agent import Agent

    schema = generate_schema(Agent)

    assert {"type": "integer", "minimum": 100000} in schema["properties"]["autoCompactWindow"]["anyOf"]


def test_inbox_summary_documents_the_filing_limit():
    from ccpr.schema.inbox import SUMMARY_MAX_LENGTH, InboxEntry

    schema = generate_schema(InboxEntry)

    assert schema["properties"]["summary"]["maxLength"] == SUMMARY_MAX_LENGTH


def test_youtrack_map_fields_require_a_non_empty_list():
    from ccpr.schema.config import YouTrackConfig

    schema = generate_schema(YouTrackConfig)

    for field_name in ("type_map", "state_map", "priority_map"):
        array_branch = next(
            member
            for member in schema["properties"][field_name]["anyOf"][0]["additionalProperties"]["anyOf"]
            if member.get("type") == "array"
        )
        assert array_branch["minItems"] == 1


def test_registry_covers_all_ten_file_kinds():
    assert set(SCHEMA_REGISTRY) == {
        "recipe",
        "phase-manifest",
        "step",
        "agent",
        "run",
        "inbox-entry",
        "config",
        "regulatory-pack",
        "work-item",
        "milestones",
        "sprints",
    }
