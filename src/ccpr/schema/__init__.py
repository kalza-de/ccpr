"""Dataclass schemas and validator for every ccpr file kind.

Recipes, phase manifests, step files, agent definitions, run files,
inbox entries and the project config are all YAML (frontmatter or
plain) mapped onto plain dataclasses in this package. See
`ccpr.schema.loader` for the generic dict-to-dataclass mapper and
`ccpr.schema.document` for the per-file loading pipeline that ties
frontmatter extraction, the invisible-character guard and the loader
together.
"""
