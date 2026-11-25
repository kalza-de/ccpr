"""The review manifest must describe the loop after a failed gate."""

from __future__ import annotations

from pathlib import Path

import yaml

MANIFEST = Path(__file__).resolve().parent.parent / "src/ccpr/data/phases/review/manifest.md"


def test_manifest_declares_the_review_report_as_an_output() -> None:
    """`ccpr gate` commits the `### Human decisions` entry in the review report, which rests on it being a declared output."""
    front_matter = MANIFEST.read_text(encoding="utf-8").split("\n---\n", 1)[0].removeprefix("---\n")
    outputs = yaml.safe_load(front_matter)["outputs"]
    assert ".ccpr-docs/reviews/{run}-review.md" in outputs
