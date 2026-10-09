"""Generic dict-to-dataclass loader used by every ccpr file schema.

Maps a parsed YAML mapping onto a dataclass by reading its type hints:
unknown fields, missing required fields and type mismatches are all
collected as `FieldIssue`s (rather than raising on the first one)
using a field path notation like `phases[2].outcomes.bug`. After a
dataclass loads cleanly, its optional `validate()` method (if present)
is called for cross-field rules and any strings it returns become
issues rooted at the dataclass itself.

Supported shapes: `str`, `int`, `bool`, `float`, `Literal[...]`,
`list[X]`, `dict[str, X]`, `X | None`, nested dataclasses, unions of
dataclasses discriminated by a `type: Literal[...]` field (tagged
unions, e.g. criteria), and "shape" unions of a primitive and a
dataclass (e.g. a step entry that is either a step id string or a
`{parallel: [...]}` mapping).

A dataclass may define an optional `_removed_fields` class attribute
(`{field_name: reason}`) to give a field that used to exist a specific
rejection message instead of the generic "unknown field" -- e.g.
`YouTrackConfig` uses this to point a leftover `token_env`/`token_file`
at `ccpr config` instead of saying the key is unrecognised.
"""

import dataclasses
import datetime
import types
import typing

NoneType = type(None)


class FieldIssue:
    """One validation problem found while loading a single document."""

    def __init__(self, field_path, reason):
        self.field_path = field_path
        self.reason = reason

    def __repr__(self):
        return f"FieldIssue({self.field_path!r}, {self.reason!r})"

    def __eq__(self, other):
        if not isinstance(other, FieldIssue):
            return NotImplemented
        return self.field_path == other.field_path and self.reason == other.reason


def dump_dataclass(value, *, drop_none=False):
    """Dataclass -> plain dict/list/scalar tree, the inverse of `load_dataclass()`
    (ready for `yaml.safe_dump()`).

    `drop_none` omits dataclass fields that are `None`, so a human-edited file
    (work items, `ccpr.config.yml`) only shows what is set; run state and inbox
    entries keep every field.
    """
    if dataclasses.is_dataclass(value):
        fields = ((f.name, getattr(value, f.name)) for f in dataclasses.fields(value))
        return {
            name: dump_dataclass(field_value, drop_none=drop_none)
            for name, field_value in fields
            if not (drop_none and field_value is None)
        }
    if isinstance(value, list):
        return [dump_dataclass(item, drop_none=drop_none) for item in value]
    if isinstance(value, dict):
        return {key: dump_dataclass(item, drop_none=drop_none) for key, item in value.items()}
    return value


def load_dataclass(data, cls, *, path=""):
    """Load `data` (expected to be a dict) into an instance of `cls`.

    Returns `(instance, issues)`. `instance` is `None` whenever
    `issues` is non-empty -- an invalid document never yields a
    partially-populated object.
    """
    if not isinstance(data, dict):
        return None, [FieldIssue(path or "<root>", f"expected a mapping, got {_type_name(data)}")]

    field_defs = {f.name: f for f in dataclasses.fields(cls)}
    hints = typing.get_type_hints(cls)

    removed_fields = getattr(cls, "_removed_fields", {})

    issues = []
    for key in data:
        if not isinstance(key, str):
            issues.append(FieldIssue(_join(path, str(key)), "mapping key must be a string"))
        elif key not in field_defs:
            reason = removed_fields.get(key, "unknown field")
            issues.append(FieldIssue(_join(path, key), reason))

    kwargs = {}
    for name, f in field_defs.items():
        field_path = _join(path, name)
        has_default = f.default is not dataclasses.MISSING or f.default_factory is not dataclasses.MISSING

        if name not in data:
            if not has_default:
                issues.append(FieldIssue(field_path, "missing required field"))
            continue

        value, value_issues = _load_value(data[name], hints[name], field_path)
        issues.extend(value_issues)
        if not value_issues:
            kwargs[name] = value

    if issues:
        return None, issues

    instance = cls(**kwargs)
    validate = getattr(instance, "validate", None)
    if callable(validate):
        cross_field_issues = [FieldIssue(path or "<root>", reason) for reason in validate()]
        if cross_field_issues:
            return None, cross_field_issues

    return instance, []


def _load_value(value, expected_type, field_path):
    origin = typing.get_origin(expected_type)

    if origin is typing.Union or origin is types.UnionType:
        return _load_union(value, typing.get_args(expected_type), field_path)

    if origin is typing.Literal:
        return _load_literal(value, typing.get_args(expected_type), field_path)

    if origin is list:
        return _load_list(value, typing.get_args(expected_type)[0], field_path)

    if origin is dict:
        key_type, item_type = typing.get_args(expected_type)
        return _load_mapping(value, key_type, item_type, field_path)

    if dataclasses.is_dataclass(expected_type):
        return load_dataclass(value, expected_type, path=field_path)

    if expected_type is str:
        if isinstance(value, str):
            return value, []
        if isinstance(value, (datetime.datetime, datetime.date)):
            # YAML auto-detects an unquoted ISO-8601 scalar as a datetime;
            # a str field accepts it, rendered back via isoformat().
            return value.isoformat(), []
        return None, [FieldIssue(field_path, f"expected a string, got {_type_name(value)}")]

    if expected_type is bool:
        if isinstance(value, bool):
            return value, []
        return None, [FieldIssue(field_path, f"expected a boolean, got {_type_name(value)}")]

    if expected_type is int:
        if isinstance(value, bool) or not isinstance(value, int):
            return None, [FieldIssue(field_path, f"expected an integer, got {_type_name(value)}")]
        return value, []

    if expected_type is float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None, [FieldIssue(field_path, f"expected a number, got {_type_name(value)}")]
        return float(value), []

    raise TypeError(f"unsupported schema type hint: {expected_type!r} at {field_path}")


def _load_literal(value, allowed, field_path):
    for candidate in allowed:
        if type(value) is type(candidate) and value == candidate:
            return value, []
    return None, [FieldIssue(field_path, f"expected one of {allowed!r}, got {_describe_value(value)}")]


def _load_list(value, item_type, field_path):
    if not isinstance(value, list):
        return None, [FieldIssue(field_path, f"expected a list, got {_type_name(value)}")]

    items = []
    issues = []
    for i, item in enumerate(value):
        item_value, item_issues = _load_value(item, item_type, f"{field_path}[{i}]")
        issues.extend(item_issues)
        if not item_issues:
            items.append(item_value)

    if issues:
        return None, issues
    return items, []


def _load_mapping(value, key_type, item_type, field_path):
    if not isinstance(value, dict):
        return None, [FieldIssue(field_path, f"expected a mapping, got {_type_name(value)}")]

    result = {}
    issues = []
    for key, item in value.items():
        if not isinstance(key, key_type):
            issues.append(FieldIssue(_join(field_path, str(key)), "mapping key must be a string"))
            continue
        item_value, item_issues = _load_value(item, item_type, _join(field_path, key))
        issues.extend(item_issues)
        if not item_issues:
            result[key] = item_value

    if issues:
        return None, issues
    return result, []


def _load_union(value, members, field_path):
    non_none = [m for m in members if m is not NoneType]
    nullable = len(non_none) != len(members)

    if value is None:
        if nullable:
            return None, []
        return None, [FieldIssue(field_path, "must not be null")]

    if len(non_none) == 1:
        return _load_value(value, non_none[0], field_path)

    dataclass_members = [m for m in non_none if dataclasses.is_dataclass(m)]

    if isinstance(value, dict) and dataclass_members:
        if len(dataclass_members) == 1:
            return _load_value(value, dataclass_members[0], field_path)
        return _load_tagged_union(value, dataclass_members, field_path)

    non_dataclass_members = [m for m in non_none if m not in dataclass_members]
    shape_match = None
    for member in non_dataclass_members:
        result, issues = _load_value(value, member, field_path)
        if not issues:
            return result, issues
        # A member whose outer shape matches but whose contents don't is
        # almost certainly the intended one: prefer its specific issues
        # over the generic "matches nothing" message.
        if shape_match is None and _shape_matches(value, member):
            shape_match = (result, issues)

    if shape_match is not None:
        return shape_match

    type_names = ", ".join(_type_repr(m) for m in non_none)
    return None, [FieldIssue(field_path, f"does not match any of ({type_names}); got {_type_name(value)}")]


def _shape_matches(value, expected_type):
    """Whether `value`'s outer Python shape is plausibly `expected_type`;
    used to pick the most relevant union member for error reporting.
    """
    origin = typing.get_origin(expected_type)
    if origin is list:
        return isinstance(value, list)
    if origin is dict:
        return isinstance(value, dict)
    if dataclasses.is_dataclass(expected_type):
        return isinstance(value, dict)
    if expected_type is bool:
        return isinstance(value, bool)
    if expected_type is str:
        return isinstance(value, str)
    if expected_type in (int, float):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return False


def _load_tagged_union(value, dataclass_members, field_path):
    tag = value.get("type") if isinstance(value, dict) else None

    for member in dataclass_members:
        member_hints = typing.get_type_hints(member)
        type_hint = member_hints.get("type")
        if type_hint is None or typing.get_origin(type_hint) is not typing.Literal:
            continue
        if tag in typing.get_args(type_hint):
            return _load_value(value, member, field_path)

    valid_tags = sorted(
        tag_value
        for member in dataclass_members
        for tag_value in typing.get_args(typing.get_type_hints(member).get("type", None) or typing.Literal[()])
    )
    return None, [FieldIssue(field_path, f"unknown 'type' {_describe_value(tag)}, expected one of {valid_tags}")]


def _type_repr(tp):
    return getattr(tp, "__name__", repr(tp))


def _type_name(value):
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "list"
    if isinstance(value, dict):
        return "mapping"
    if value is None:
        return "null"
    return type(value).__name__


_DESCRIBE_MAX_LENGTH = 200


def _describe_value(value):
    """A bounded, safe-to-format description of a YAML-parsed `value`.

    Never `repr()`s a compound value: a YAML anchor/alias bomb parses
    cheaply into shared references, but `repr()` walks the fully unrolled
    tree, exponential in the nesting depth. Only scalars are formatted,
    truncated.
    """
    if isinstance(value, (str, int, float, bool)) or value is None:
        text = repr(value)
        if len(text) > _DESCRIBE_MAX_LENGTH:
            text = text[:_DESCRIBE_MAX_LENGTH] + "...<truncated>"
        return text
    return f"<{_type_name(value)}>"


def _join(path, key):
    return f"{path}.{key}" if path else key
