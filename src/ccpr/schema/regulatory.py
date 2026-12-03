"""Regulatory pack schema: a named, shareable set of extra exit/dod
criteria applied to phases by tag match, activated per-project via
`ccpr.config.yml`'s `regulatory` list.

Shipped in the data root as `src/ccpr/data/regulatory/<name>.md`, or the
project's own as `.ccpr-custom/regulatory/<name>.md` (same shape, `id` equal to
the file name); the gate
engine (`ccpr.engine.gate`) is what actually loads and applies a pack --
this module only defines its shape.
"""

from dataclasses import dataclass

from .criteria import Criterion


@dataclass
class RegulatoryCriterionEntry:
    """One pack criterion, plus the tags that decide which phases it
    applies to (any match is enough -- see the gate engine).
    """

    tags: list[str]  # a phase whose manifest.tags intersects this list gets `criterion` applied
    criterion: Criterion  # the criterion to evaluate for a matching phase


@dataclass
class RegulatoryPack:
    """A named collection of tag-scoped criteria, e.g. a GDPR pack."""

    id: str  # pack id, referenced by ccpr.config.yml's `regulatory` list
    title: str  # short human-readable name
    criteria: list[RegulatoryCriterionEntry]  # this pack's criteria
