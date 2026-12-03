"""`typing.Annotated[...]` markers for JSON Schema constraints that
`ccpr.schema.jsonschema_gen` can't derive from a field's plain type.

Standalone (imports only `dataclasses`) to avoid a cycle: schema
modules import the markers, while `jsonschema_gen` imports every schema
module for `SCHEMA_REGISTRY`. A marker never changes runtime loading:
`load_dataclass()` resolves hints without `include_extras=True`, which
strips `Annotated` metadata.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class MinItems:
    """`typing.Annotated[list[X], MinItems(n)]` -- the generated array
    schema for that field gets `minItems: n`.
    """

    value: int


@dataclass(frozen=True)
class MaxLength:
    """`typing.Annotated[str, MaxLength(n)]` -- the generated string
    schema for that field gets `maxLength: n`.
    """

    value: int


@dataclass(frozen=True)
class Minimum:
    """`typing.Annotated[int, Minimum(n)]` -- the generated integer
    schema for that field gets `minimum: n`. Schema-only: the runtime
    loader does not enforce it, so a check for the same bound lives where
    the document is loaded.
    """

    value: int
