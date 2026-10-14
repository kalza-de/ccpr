"""Guard test: no test runs a process in, or changes into, the repository root.

The repository root is the host project (its `ccpr.config.yml`, `.ccpr-state/`
and `.claude/` are real). A test that starts ccpr there would read them. A test
that needs a working directory builds a throwaway git repo instead; a tool that
only needs to know the repo path gets it as an argument.

The scan is syntactic (AST), per file: it follows simple aliases of the root
(`ROOT = REPO_ROOT`, `ROOT = str(REPO_ROOT)`, `ROOT = REPO_ROOT / "src"`,
`Path(__file__).resolve().parent.parent`) into the `cwd=` keyword of any call
and the first argument of any `chdir(...)` call, and into a `cwd` parameter
default. It does not follow a root through a function call, a container, a
`**kwargs` dict or another module's name.
"""

import ast
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent

# Test files (relative to tests/) that may use the repository root as a working
# directory. Empty on purpose.
ALLOWLIST = frozenset()

ROOT_NAMES = frozenset({"REPO_ROOT"})
PATH_WRAPPERS = frozenset({"str", "Path", "fspath", "resolve", "absolute", "expanduser"})


def _is_path_of_file(node):
    """`Path(__file__)` or `Path(__file__).resolve()`."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in PATH_WRAPPERS:
        return _is_path_of_file(node.func.value)
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "Path"
        and len(node.args) == 1
        and isinstance(node.args[0], ast.Name)
        and node.args[0].id == "__file__"
    )


def _is_root_expression(node, aliases):
    if isinstance(node, ast.Name):
        return node.id in aliases
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return _is_root_expression(node.left, aliases)
    if isinstance(node, ast.BoolOp):
        return any(_is_root_expression(value, aliases) for value in node.values)
    if isinstance(node, ast.IfExp):
        return _is_root_expression(node.body, aliases) or _is_root_expression(node.orelse, aliases)
    if isinstance(node, ast.Call):
        function = node.func
        name = function.id if isinstance(function, ast.Name) else getattr(function, "attr", None)
        if name in PATH_WRAPPERS:
            candidates = list(node.args)
            if isinstance(function, ast.Attribute):
                candidates.append(function.value)
            return any(_is_root_expression(candidate, aliases) for candidate in candidates)
        return False
    if isinstance(node, ast.Attribute):
        parents = 0
        current = node
        while isinstance(current, ast.Attribute) and current.attr in {"parent", "resolve"}:
            parents += current.attr == "parent"
            current = current.value
        return _is_path_of_file(current) and parents >= 2
    return False


def _root_aliases(tree):
    aliases = set(ROOT_NAMES)
    changed = True
    while changed:
        changed = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and _is_root_expression(node.value, aliases):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id not in aliases:
                        aliases.add(target.id)
                        changed = True
    return aliases


def _call_name(call):
    function = call.func
    return function.id if isinstance(function, ast.Name) else getattr(function, "attr", None)


def find_root_as_working_directory(source):
    """`(line, source line)` for each use of the repository root as a working directory."""
    tree = ast.parse(source)
    aliases = _root_aliases(tree)
    lines = source.splitlines()
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            for keyword in node.keywords:
                if keyword.arg == "cwd" and _is_root_expression(keyword.value, aliases):
                    found.add(keyword.value.lineno)
            if _call_name(node) == "chdir" and node.args and _is_root_expression(node.args[0], aliases):
                found.add(node.args[0].lineno)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            arguments = node.args
            positional = arguments.posonlyargs + arguments.args
            pairs = list(zip(positional[len(positional) - len(arguments.defaults) :], arguments.defaults))
            pairs += [(arg, default) for arg, default in zip(arguments.kwonlyargs, arguments.kw_defaults) if default]
            for arg, default in pairs:
                if arg.arg == "cwd" and _is_root_expression(default, aliases):
                    found.add(default.lineno)
    return [(number, lines[number - 1].strip()) for number in sorted(found)]


def test_no_test_uses_the_repository_root_as_a_working_directory():
    offenders = []

    for path in sorted(TESTS_DIR.rglob("*.py")):
        relative = path.relative_to(TESTS_DIR).as_posix()
        if relative in ALLOWLIST or path == Path(__file__).resolve():
            continue
        for number, line in find_root_as_working_directory(path.read_text(encoding="utf-8")):
            offenders.append(f"{relative}:{number}: {line}")

    assert not offenders, "the repository root is used as a working directory:\n" + "\n".join(offenders)


def _detects(snippet):
    return bool(find_root_as_working_directory(snippet))


def test_the_scan_catches_the_root_in_its_common_spellings():
    spellings = [
        "subprocess.run(argv, cwd=REPO_ROOT)",
        "subprocess.run(argv, cwd=str(REPO_ROOT))",
        "subprocess.run(argv, cwd=REPO_ROOT / 'src')",
        "subprocess.run(argv, cwd=str(REPO_ROOT / 'src'))",
        "subprocess.run(argv, cwd=cwd or REPO_ROOT)",
        "ROOT = REPO_ROOT\nsubprocess.run(argv, cwd=ROOT)",
        "ROOT = str(REPO_ROOT)\nOTHER = ROOT\nsubprocess.run(argv, cwd=OTHER)",
        "HERE = Path(__file__).resolve().parent.parent\nsubprocess.run(argv, cwd=HERE)",
        "subprocess.run(argv, cwd=Path(__file__).resolve().parent.parent)",
        "monkeypatch.chdir(REPO_ROOT)",
        "os.chdir(str(REPO_ROOT))",
        "def run(*args, cwd=REPO_ROOT):\n    pass",
        "def run(*args, cwd=None):\n    return subprocess.run(args, cwd=cwd or REPO_ROOT)",
    ]

    missed = [spelling for spelling in spellings if not _detects(spelling)]

    assert not missed, missed


def test_the_scan_leaves_a_root_used_for_other_things_alone():
    harmless = [
        "subprocess.run(argv, cwd=tmp_path)",
        "subprocess.run(argv, cwd=str(project_root), env=ccpr_env(REPO_ROOT / 'src'))",
        "subprocess.run([sys.executable, '-m', 'ruff', 'check', str(REPO_ROOT)], cwd=tmp_path)",
        "monkeypatch.chdir(tmp_path)",
        "data = (REPO_ROOT / 'tests' / 'hooks').glob('*.py')",
        "def run(*args, cwd=None):\n    pass",
    ]

    flagged = [snippet for snippet in harmless if _detects(snippet)]

    assert not flagged, flagged
