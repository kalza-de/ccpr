"""Guard test: nothing outside the work-item providers branches on which
tracker is configured. `src/ccpr/engine/workitems/` holds the providers;
everything else reaches what differs by tracker through the
`WorkItemProvider` interface or the class-level methods of the provider class
(`ccpr.engine.workitems.provider_class`).

Two things are refused outside `src/ccpr/engine/workitems/`: a comparison with
a provider name (`provider == "youtrack"`, `provider in ("files", "youtrack")`)
and an import of a provider module, a provider class or `YouTrackConfig`.
`src/ccpr/schema/` is exempt: the config format itself says a `youtrack` block
is set exactly when the provider is `youtrack`, and it cannot call the engine.
"""

import ast
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SOURCE_ROOT = REPO_ROOT / "src" / "ccpr"
EXEMPT_DIRS = (SOURCE_ROOT / "engine" / "workitems", SOURCE_ROOT / "schema")

PROVIDER_NAMES = {"files", "youtrack"}
PROVIDER_MODULES = {"ccpr.engine.workitems.files", "ccpr.engine.workitems.youtrack"}
PROVIDER_SYMBOLS = {"FilesWorkItemProvider", "YouTrackWorkItemProvider", "YouTrackConfig"}
PROVIDER_SUBMODULES = {"files", "youtrack"}


def _constants(node):
    if isinstance(node, ast.Constant):
        yield node.value
    elif isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        for element in node.elts:
            yield from _constants(element)


def _absolute_module(module, level, importing_module):
    """The dotted module an `ImportFrom` names, resolved against the importing module."""
    if level == 0:
        return module or ""
    package = importing_module.split(".")[:-level]
    return ".".join([*package, *([module] if module else [])])


def provider_name_uses(source, importing_module):
    """`(line, what)` for every comparison with a provider name and every import
    of a provider module or symbol in `source`, a module named `importing_module`.
    """
    uses = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Compare):
            for operand in (node.left, *node.comparators):
                for value in _constants(operand):
                    if isinstance(value, str) and value in PROVIDER_NAMES:
                        uses.append((node.lineno, f"comparison with {value!r}"))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in PROVIDER_MODULES:
                    uses.append((node.lineno, f"import of {alias.name}"))
        elif isinstance(node, ast.ImportFrom):
            module = _absolute_module(node.module, node.level, importing_module)
            if module in PROVIDER_MODULES:
                uses.append((node.lineno, f"import from {module}"))
            for alias in node.names:
                if alias.name in PROVIDER_SYMBOLS:
                    uses.append((node.lineno, f"import of {alias.name}"))
                if module == "ccpr.engine.workitems" and alias.name in PROVIDER_SUBMODULES:
                    uses.append((node.lineno, f"import of ccpr.engine.workitems.{alias.name}"))
    return uses


def _module_name(path):
    relative = path.relative_to(SOURCE_ROOT.parent).with_suffix("")
    return ".".join(relative.parts)


def test_no_module_outside_the_providers_names_a_provider():
    offenders = []
    for path in sorted(SOURCE_ROOT.rglob("*.py")):
        if any(directory in path.parents for directory in EXEMPT_DIRS):
            continue
        for line, what in provider_name_uses(path.read_text(encoding="utf-8"), _module_name(path)):
            offenders.append(f"{path.relative_to(REPO_ROOT)}:{line}: {what}")

    assert offenders == []


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('x = provider == "youtrack"', "comparison with 'youtrack'"),
        ('x = "files" != provider', "comparison with 'files'"),
        ('x = provider in ("files", "other")', "comparison with 'files'"),
        ('x = provider in {"youtrack"}', "comparison with 'youtrack'"),
        ("import ccpr.engine.workitems.youtrack", "import of ccpr.engine.workitems.youtrack"),
        ("from ccpr.engine.workitems.files import helper", "import from ccpr.engine.workitems.files"),
        ("from ..engine.workitems.youtrack import helper", "import from ccpr.engine.workitems.youtrack"),
        ("from ..engine.workitems import files", "import of ccpr.engine.workitems.files"),
        ("from ..engine.workitems import FilesWorkItemProvider", "import of FilesWorkItemProvider"),
        ("from ..schema.config import YouTrackConfig", "import of YouTrackConfig"),
    ],
)
def test_the_detector_finds_each_way_of_naming_a_provider(source, expected):
    uses = provider_name_uses(source, "ccpr.commands.example")

    assert [what for _, what in uses] == [expected]


@pytest.mark.parametrize(
    "source",
    [
        'x = mode == "engine"',
        "from ..engine.workitems import provider_class, WorkItemError",
        "from ..engine.workitems.provider import WorkItemProvider",
        'print("files")',
    ],
)
def test_the_detector_leaves_other_code_alone(source):
    assert provider_name_uses(source, "ccpr.commands.example") == []


def _normalised(text):
    return " ".join(text.split())


def test_the_provider_module_docstring_says_what_keeps_the_code_above_it_free_of_tracker_branches():
    from ccpr.engine.workitems import provider

    doc = _normalised(provider.__doc__)

    assert "Nothing above it branches on which tracker is configured" in doc
    assert "what differs by tracker is reached through this interface or the class-level methods" in doc
    assert "of the provider class (`ccpr.engine.workitems.provider_class`)" in doc
    assert "`tests/test_no_provider_names_outside_providers.py` fails on a provider name or provider import" in doc


def test_the_adr_consequence_names_the_guard_and_the_one_exception():
    adr = (REPO_ROOT / "docs" / "adr" / "0002-work-items-and-conditional-gate-passes.md").read_text(encoding="utf-8")
    start = adr.index("- The provider seam keeps engine and CLI free of tracker branches")
    sentence = _normalised(adr[start : adr.index("\n\n", start)])

    assert "`tests/test_no_provider_names_outside_providers.py` fails on a provider name comparison" in sentence
    assert "or a provider import outside `src/ccpr/engine/workitems/`" in sentence
    assert "the one exception is the config format (`src/ccpr/schema/config.py`)" in sentence
    assert "a `youtrack` block is set exactly when the provider is `youtrack`" in sentence
    assert "at the cost of a lowest-common-denominator item model" in sentence
