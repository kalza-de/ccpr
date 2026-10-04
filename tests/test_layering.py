"""Import layering: `engine/` is the bottom layer, `commands/` and `hooks/` sit on
top of it and never import each other; both may use the neutral top-level modules
(errors, sessionid, atomic, saferead, ...). Checked on the AST so lazy
(in-function) imports count too. Static imports only: `importlib` and `__import__`
are not seen.
"""

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parent.parent / "scripts" / "ccpr"

# package -> the sibling packages it must not import from
FORBIDDEN = {
    "engine": {"hooks", "commands"},
    "schema": {"engine", "hooks", "commands"},
    "commands": {"hooks"},
    "hooks": {"commands"},
}


def _imported_top_level_packages(path, root=PACKAGE):
    """The first path component below `ccpr` of every import in `path`, a file under `root`."""
    depth = len(path.relative_to(root).parts) - 1  # 0 for a top-level module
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
                if len(parts) > 1:
                    targets.add(parts[1])
                else:  # `from ccpr import hooks`: the imported names are the packages
                    targets.update(alias.name for alias in node.names)

        elif isinstance(node, ast.Import):
            for alias in node.names:
                parts = alias.name.split(".")
                if parts[0] == "ccpr" and len(parts) > 1:
                    targets.add(parts[1])
    return targets


def test_layers_do_not_import_the_layers_they_must_not_know():
    offenders = []
    for package, forbidden in FORBIDDEN.items():
        assert (PACKAGE / package).is_dir(), f"{package}/ is gone: update FORBIDDEN, do not let the test pass vacuously"
        for path in sorted((PACKAGE / package).rglob("*.py")):
            bad = _imported_top_level_packages(path) & forbidden
            if bad:
                offenders.append(f"{path.relative_to(PACKAGE)} imports {sorted(bad)}")

    assert offenders == []


@pytest.mark.parametrize(
    "snippet",
    [
        "from ccpr import hooks",
        "from ccpr import commands as c",
        "from .. import hooks",
        "from ..hooks.payload import x",
        "def f():\n    from ..hooks import payload\n",
        "import ccpr.hooks.payload",
    ],
)
def test_the_checker_sees_every_static_form_of_a_forbidden_import(tmp_path, snippet):
    (tmp_path / "engine").mkdir()
    module = tmp_path / "engine" / "x.py"
    module.write_text(snippet + "\n", encoding="utf-8")

    assert _imported_top_level_packages(module, root=tmp_path) & {"hooks", "commands"}


def test_the_checker_ignores_imports_that_stay_inside_the_package_or_use_neutral_modules(tmp_path):
    (tmp_path / "engine").mkdir()
    module = tmp_path / "engine" / "x.py"
    module.write_text("from . import gitops\nfrom ..errors import EngineError\nfrom ccpr import atomic\n", encoding="utf-8")

    assert _imported_top_level_packages(module, root=tmp_path) & {"hooks", "commands"} == set()


# Top-level modules every layer may use: they must stay at the bottom, importing none of the layers.
NEUTRAL_MODULES = (
    "errors",
    "teamdisplay",
    "sessionid",
    "atomic",
    "saferead",
    "paths",
    "text_safety",
    "gitrun",
    "credentials",
    "resolver",
)


def test_neutral_top_level_modules_import_none_of_the_layers():
    offenders = []
    for name in NEUTRAL_MODULES:
        path = PACKAGE / f"{name}.py"
        assert path.is_file(), f"{name}.py is gone: update NEUTRAL_MODULES, do not let the test pass vacuously"
        bad = _imported_top_level_packages(path) & {"engine", "hooks", "commands"}
        if bad:
            offenders.append(f"{name}.py imports {sorted(bad)}")

    assert offenders == []
