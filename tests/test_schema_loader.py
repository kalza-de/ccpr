"""Tests for the generic dict-to-dataclass loader.

Uses small throwaway dataclasses defined in this file so the loader's
mapping rules (unknown/missing fields, type coercion, unions, nested
dataclasses, free-key mappings) are tested in isolation from any real
ccpr file-kind schema.
"""

import datetime
from dataclasses import dataclass, field
from typing import Literal

from ccpr.schema.loader import dump_dataclass, load_dataclass


@dataclass
class Leaf:
    name: str
    count: int
    active: bool = False


@dataclass
class VariantA:
    type: Literal["a"]
    value: str


@dataclass
class VariantB:
    type: Literal["b"]
    amount: int


@dataclass
class Shaped:
    tags: str | list[str]


@dataclass
class Container:
    id: str
    leaf: Leaf
    tags: list[str] = field(default_factory=list)
    note: str | None = None
    items: "list[VariantA | VariantB]" = field(default_factory=list)
    labels: dict[str, str] | None = None


def test_valid_document_loads_without_issues():
    data = {"name": "demo", "count": 3, "active": True}

    instance, issues = load_dataclass(data, Leaf)

    assert issues == []
    assert instance == Leaf(name="demo", count=3, active=True)


def test_missing_required_field_is_reported():
    data = {"count": 3}

    instance, issues = load_dataclass(data, Leaf)

    assert instance is None
    assert len(issues) == 1
    assert issues[0].field_path == "name"
    assert "missing" in issues[0].reason.lower()


def test_unknown_field_is_reported_with_field_path():
    data = {"name": "demo", "count": 1, "bogus": "nope"}

    instance, issues = load_dataclass(data, Leaf)

    assert instance is None
    assert any(i.field_path == "bogus" and "unknown" in i.reason.lower() for i in issues)


def test_bool_is_rejected_where_int_is_expected():
    data = {"name": "demo", "count": True}

    instance, issues = load_dataclass(data, Leaf)

    assert instance is None
    assert any(i.field_path == "count" for i in issues)


def test_wrong_type_for_string_field_is_reported():
    data = {"name": 42, "count": 1}

    instance, issues = load_dataclass(data, Leaf)

    assert instance is None
    assert any(i.field_path == "name" for i in issues)


def test_unquoted_yaml_timestamp_for_a_string_field_is_coerced_to_isoformat():
    # An unquoted ISO 8601-looking scalar (e.g. a frontmatter
    # `timestamp: 2026-09-24T10:00:00+02:00`) is auto-resolved to a
    # datetime.datetime by YAML's default resolver before it ever
    # reaches the loader -- a str-typed field must still accept it
    # rather than reporting a spurious type mismatch.
    value = datetime.datetime(2026, 9, 24, 10, 0, tzinfo=datetime.timezone(datetime.timedelta(hours=2)))
    data = {"name": value, "count": 1}

    instance, issues = load_dataclass(data, Leaf)

    assert issues == []
    assert instance.name == "2026-09-24T10:00:00+02:00"


def test_unquoted_yaml_date_for_a_string_field_is_coerced_to_isoformat():
    data = {"name": datetime.date(2026, 9, 24), "count": 1}

    instance, issues = load_dataclass(data, Leaf)

    assert issues == []
    assert instance.name == "2026-09-24"


def test_default_field_may_be_omitted():
    data = {"name": "demo", "count": 1}

    instance, issues = load_dataclass(data, Leaf)

    assert issues == []
    assert instance.active is False


def test_nested_dataclass_field_path_is_dotted():
    data = {"id": "c1", "leaf": {"name": "x", "count": "not-an-int"}}

    instance, issues = load_dataclass(data, Container)

    assert instance is None
    assert any(i.field_path == "leaf.count" for i in issues)


def test_list_of_strings_field_path_uses_brackets():
    data = {"id": "c1", "leaf": {"name": "x", "count": 1}, "tags": ["a", 5]}

    instance, issues = load_dataclass(data, Container)

    assert instance is None
    assert any(i.field_path == "tags[1]" for i in issues)


def test_optional_field_accepts_none_and_absence():
    data = {"id": "c1", "leaf": {"name": "x", "count": 1}, "note": None}

    instance, issues = load_dataclass(data, Container)

    assert issues == []
    assert instance.note is None


def test_tagged_union_picks_matching_variant_by_type_field():
    data = {
        "id": "c1",
        "leaf": {"name": "x", "count": 1},
        "items": [{"type": "a", "value": "v"}, {"type": "b", "amount": 3}],
    }

    instance, issues = load_dataclass(data, Container)

    assert issues == []
    assert instance.items == [VariantA(type="a", value="v"), VariantB(type="b", amount=3)]


def test_tagged_union_unknown_type_tag_is_reported():
    data = {
        "id": "c1",
        "leaf": {"name": "x", "count": 1},
        "items": [{"type": "c", "value": "v"}],
    }

    instance, issues = load_dataclass(data, Container)

    assert instance is None
    assert any(i.field_path == "items[0]" for i in issues)


def _yaml_alias_bomb(depth):
    """A compact, deeply self-shared list -- what `yaml.safe_load()`
    hands back for a YAML anchor/alias "billion laughs"-style payload
    (parsing itself stays cheap; the danger is naively repr()-ing the
    resulting object, which walks the *unrolled* tree, not the shared
    graph, and is exponential in `depth`).
    """
    bomb = ["x", "x"]
    for _ in range(depth):
        bomb = [bomb, bomb]
    return bomb


def test_literal_field_rejection_does_not_repr_an_unbounded_compound_value():
    bomb = _yaml_alias_bomb(15)  # naive repr() would be tens of KB+ here

    instance, issues = load_dataclass({"type": bomb, "value": "v"}, VariantA)

    assert instance is None
    assert len(issues) == 1
    assert len(issues[0].reason) < 500


def test_tagged_union_unknown_type_tag_does_not_repr_an_unbounded_compound_value():
    bomb = _yaml_alias_bomb(15)
    data = {"id": "c1", "leaf": {"name": "x", "count": 1}, "items": [{"type": bomb}]}

    instance, issues = load_dataclass(data, Container)

    assert instance is None
    assert any(i.field_path == "items[0]" and len(i.reason) < 500 for i in issues)


def test_free_key_mapping_field_path_uses_the_key():
    data = {
        "id": "c1",
        "leaf": {"name": "x", "count": 1},
        "labels": {"env": "prod", "tier": 7},
    }

    instance, issues = load_dataclass(data, Container)

    assert instance is None
    assert any(i.field_path == "labels.tier" for i in issues)


def test_shape_union_reports_the_specific_inner_issue_not_a_generic_one():
    # tags is str | list[str]; the value IS a list (so list[str] is the
    # matching shape), but one of its items is the wrong type. The
    # reported issue should point at that item, not fall back to a
    # generic "does not match any of (str, list)" message.
    data = {"tags": ["a", 5]}

    instance, issues = load_dataclass(data, Shaped)

    assert instance is None
    assert any(i.field_path == "tags[1]" for i in issues)
    assert not any("does not match any of" in i.reason for i in issues)


def test_multiple_errors_across_the_document_are_all_collected():
    data = {"leaf": {"count": "x"}, "bogus": 1}

    instance, issues = load_dataclass(data, Container)

    field_paths = {i.field_path for i in issues}
    assert instance is None
    assert "id" in field_paths
    assert "leaf.name" in field_paths
    assert "leaf.count" in field_paths
    assert "bogus" in field_paths


# -- dump_dataclass: the inverse, one shared serializer ----------------------


@dataclass
class Dumpable:
    name: str
    note: str | None = None
    leaves: list = field(default_factory=list)
    extra: dict = field(default_factory=dict)


def test_dump_dataclass_keeps_none_fields_by_default():
    value = Dumpable(name="x", leaves=[Leaf(name="a", count=1)])

    assert dump_dataclass(value) == {
        "name": "x",
        "note": None,
        "leaves": [{"name": "a", "count": 1, "active": False}],
        "extra": {},
    }


def test_dump_dataclass_can_drop_none_fields_at_every_dataclass_level():
    @dataclass
    class Inner:
        a: int
        b: int | None = None

    @dataclass
    class Outer:
        inner: Inner
        items: list
        gone: str | None = None

    value = Outer(inner=Inner(a=1), items=[Inner(a=2)])

    assert dump_dataclass(value, drop_none=True) == {"inner": {"a": 1}, "items": [{"a": 2}]}


def test_dump_dataclass_recurses_into_dict_values():
    value = Dumpable(name="x", extra={"k": Leaf(name="a", count=1)})

    assert dump_dataclass(value)["extra"] == {"k": {"name": "a", "count": 1, "active": False}}


def test_dump_dataclass_passes_scalars_through():
    assert dump_dataclass("text") == "text"
