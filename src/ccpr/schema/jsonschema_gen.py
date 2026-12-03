"""Generates JSON Schema (draft 2020-12) documents from the dataclass
schemas, so editors get autocompletion/validation for `ccpr.config.yml`
without hand-maintaining a second schema definition.

Dev entry point: `python -m ccpr.schema --write` (see `__main__.py`).
A test regenerates every schema in memory and fails if the committed
`schemas/*.schema.json` files differ (test_schema_drift.py).

Generated descriptions come from source text: a dataclass's class
docstring becomes the object's `description` and the trailing `# ...`
comment on a field's declaration line becomes that property's
`description`. Editing either changes the generated schemas.

A constraint with no Python type equivalent (e.g. a non-empty array)
is attached with `typing.Annotated[list[X], MinItems(n)]`,
`typing.Annotated[str, MaxLength(n)]` or `typing.Annotated[int, Minimum(n)]`
(markers in `ccpr.schema.jsonschema_annotations`). `_dataclass_schema()` resolves
hints with `include_extras=True`; the runtime loader does not, so the
metadata affects only the generated schema, never loading.
"""

import ast
import dataclasses
import inspect
import textwrap
import types
import typing

from .agent import Agent
from .config import ProjectConfig
from .inbox import InboxEntry
from .jsonschema_annotations import MaxLength, MinItems, Minimum
from .phase import PhaseManifest
from .recipe import Recipe
from .regulatory import RegulatoryPack
from .run import RunState
from .step import Step
from .workitem import MilestonesFile, SprintsFile, WorkItem

NoneType = type(None)

DRAFT = "https://json-schema.org/draft/2020-12/schema"

# File-kind slug (the generated filename) -> dataclass.
SCHEMA_REGISTRY = {
    "recipe": Recipe,
    "phase-manifest": PhaseManifest,
    "step": Step,
    "agent": Agent,
    "run": RunState,
    "inbox-entry": InboxEntry,
    "config": ProjectConfig,
    "regulatory-pack": RegulatoryPack,
    "work-item": WorkItem,
    "milestones": MilestonesFile,
    "sprints": SprintsFile,
}

_SCALAR_SCHEMAS = {
    str: {"type": "string"},
    bool: {"type": "boolean"},
    int: {"type": "integer"},
    float: {"type": "number"},
}


def generate_schema(cls):
    """Return a draft-2020-12 JSON Schema document for dataclass `cls`."""
    definitions = {}
    root = _dataclass_schema(cls, definitions)
    schema = {"$schema": DRAFT, **root}
    if definitions:
        schema["$defs"] = definitions
    return schema


def write_schemas(output_dir):
    """Regenerate every registered schema as `<output_dir>/<slug>.schema.json`."""
    import json
    from pathlib import Path

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    for slug, cls in SCHEMA_REGISTRY.items():
        schema = generate_schema(cls)
        path = output_dir / f"{slug}.schema.json"
        path.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")


def _dataclass_schema(cls, definitions):
    # include_extras=True keeps Annotated metadata (see module docstring).
    hints = typing.get_type_hints(cls, include_extras=True)
    properties = {}
    required = []

    for f in dataclasses.fields(cls):
        prop_schema = dict(_json_type_for(hints[f.name], definitions))
        comment = _field_comment(cls, f.name)
        if comment:
            prop_schema["description"] = comment
        properties[f.name] = prop_schema

        has_default = f.default is not dataclasses.MISSING or f.default_factory is not dataclasses.MISSING
        if not has_default:
            required.append(f.name)

    schema = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        schema["required"] = required
    if cls.__doc__:
        schema["description"] = inspect.cleandoc(cls.__doc__)
    return schema


def _json_type_for(tp, definitions):
    if hasattr(tp, "__metadata__"):
        # Annotated[...]: recurse into the underlying type, then layer
        # any recognised constraint from __metadata__ on top.
        schema = dict(_json_type_for(tp.__origin__, definitions))
        for meta in tp.__metadata__:
            if isinstance(meta, MinItems):
                schema["minItems"] = meta.value
            elif isinstance(meta, MaxLength):
                schema["maxLength"] = meta.value
            elif isinstance(meta, Minimum):
                schema["minimum"] = meta.value
        return schema

    origin = typing.get_origin(tp)

    if origin is typing.Union or origin is types.UnionType:
        return _union_schema(tp, definitions)

    if origin is typing.Literal:
        values = typing.get_args(tp)
        return {**_SCALAR_SCHEMAS[type(values[0])], "enum": list(values)}

    if origin is list:
        (item_type,) = typing.get_args(tp)
        return {"type": "array", "items": _json_type_for(item_type, definitions)}

    if origin is dict:
        _key_type, item_type = typing.get_args(tp)
        return {"type": "object", "additionalProperties": _json_type_for(item_type, definitions)}

    if dataclasses.is_dataclass(tp):
        name = tp.__name__
        if name not in definitions:
            definitions[name] = {}  # placeholder, guards against infinite recursion
            definitions[name] = _dataclass_schema(tp, definitions)
        return {"$ref": f"#/$defs/{name}"}

    if tp in _SCALAR_SCHEMAS:
        return dict(_SCALAR_SCHEMAS[tp])

    raise TypeError(f"unsupported schema type hint for JSON Schema generation: {tp!r}")


def _union_schema(tp, definitions):
    members = typing.get_args(tp)
    non_none = [m for m in members if m is not NoneType]
    nullable = len(non_none) != len(members)

    if len(non_none) == 1:
        schema = _json_type_for(non_none[0], definitions)
    else:
        schema = {"anyOf": [_json_type_for(m, definitions) for m in non_none]}

    if nullable:
        member_schemas = schema["anyOf"] if "anyOf" in schema else [schema]
        schema = {"anyOf": [*member_schemas, {"type": "null"}]}

    return schema


def _field_comment(cls, field_name):
    """Return the trailing `# ...` comment on a field's declaration line."""
    try:
        source = inspect.getsource(cls)
    except (OSError, TypeError):
        return None

    tree = ast.parse(textwrap.dedent(source))
    class_node = tree.body[0]
    lines = textwrap.dedent(source).splitlines()

    for node in class_node.body:
        target = getattr(node, "target", None)
        if isinstance(node, ast.AnnAssign) and getattr(target, "id", None) == field_name:
            line = lines[node.lineno - 1]
            if "#" in line:
                return _strip_lint_directive(line.split("#", 1)[1].strip())
    return None


def _strip_lint_directive(comment):
    """Drop a leading `noqa[: CODE[,CODE...]]` lint-suppression prefix so
    it doesn't leak into the generated description. Handles
    `# noqa: E501 -- description` and a bare `# noqa -- description`.
    """
    if not comment.lower().startswith("noqa"):
        return comment
    remainder = comment[len("noqa") :].lstrip()
    if remainder.startswith(":"):
        remainder = remainder[1:].lstrip()
        # Skip past the comma-separated error codes, e.g. "E501".
        while remainder and (remainder[0].isalnum() or remainder[0] == ","):
            remainder = remainder[1:]
        remainder = remainder.lstrip()
    remainder = remainder.lstrip("-").strip()
    return remainder or comment
