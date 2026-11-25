"""Phase and recipe texts state behaviour, not the internal modules that do it."""

from __future__ import annotations

import re
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "src/ccpr/data"
TEXT_ROOTS = (DATA / "phases", DATA / "recipes")
BANNED = re.compile(
    r"ccpr\.engine\.|ccpr\.commands\.|ccpr\.resolver"
    r"|(engine|commands)/[a-z_]+\.py|resolver\.py"
)


def test_phase_and_recipe_texts_name_no_internal_module() -> None:
    hits = [
        f"{path.relative_to(DATA.parent.parent.parent)}:{number}: {line.strip()}"
        for root in TEXT_ROOTS
        for path in sorted(root.rglob("*.md"))
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if BANNED.search(line)
    ]
    assert not hits, "internal module named in a text:\n" + "\n".join(hits)
