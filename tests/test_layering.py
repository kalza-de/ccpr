"""Import layering: `engine/` is the bottom layer, `commands/` and `hooks/` sit on
top of it and never import each other; both may use the neutral top-level modules
(errors, sessionid, atomic, saferead, ...). Checked on the AST so lazy
(in-function) imports count too.
"""

import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent / "scripts" / "ccpr"

# package -> the sibling packages it must not import from
FORBIDDEN = {
    "engine": {"hooks", "commands"},
    "schema": {"engine", "hooks", "commands"},
    "commands": {"hooks"},
    "hooks": {"commands"},
}


def _imported_top_level_packages(path):
    """The first path component below `ccpr` of every import in `path`."""
    depth = len(path.relative_to(PACKAGE).parts) - 1  # 0 for a top-level module
    targets = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom):
            if node.level:  # relative: only an import that climbs out of the file's own package counts
                if node.level - 1 == depth:
                    if node.module:
                        targets.add(node.module.split(".")[0])
                    else:
                        targets.update(alias.name for alias in node.names)
            elif node.module and node.module.split(".")[0] == "ccpr":
                parts = node.module.split(".")
                targets.add(parts[1] if len(parts) > 1 else "")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                if parts[0] == "ccpr" and len(parts) > 1:
                    targets.add(parts[1])
    return targets


def test_layers_do_not_import_the_layers_they_must_not_know():
    offenders = []
    for package, forbidden in FORBIDDEN.items():
        for path in sorted((PACKAGE / package).rglob("*.py")):
            bad = _imported_top_level_packages(path) & forbidden
            if bad:
                offenders.append(f"{path.relative_to(PACKAGE)} imports {sorted(bad)}")

    assert offenders == []
