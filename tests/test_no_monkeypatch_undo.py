"""Guard test: no test calls `monkeypatch.undo()`.

The autouse fixtures in conftest.py patch the per-test `monkeypatch`, so
`undo()` reverts their isolation too. A test that needs patches to end midway
scopes them with `with monkeypatch.context() as patched:` instead.

The scan is syntactic (AST): an attribute call `.undo()` on a name
`monkeypatch` or `mp`.
"""

import ast
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent

# Test files (relative to tests/) that may call `monkeypatch.undo()`. Empty on purpose.
ALLOWLIST = frozenset()

MONKEYPATCH_NAMES = frozenset({"monkeypatch", "mp"})


def undo_call_lines(source):
    """Line numbers of every `monkeypatch.undo()` / `mp.undo()` call in `source`."""
    return [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "undo"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id in MONKEYPATCH_NAMES
    ]


def test_scanner_flags_monkeypatch_undo_and_mp_undo():
    assert undo_call_lines("def t(monkeypatch):\n    monkeypatch.undo()\n") == [2]
    assert undo_call_lines("def t(mp):\n    mp.undo()\n") == [2]


def test_scanner_ignores_a_patch_context_and_other_undo_names():
    source = (
        "def t(monkeypatch):\n"
        "    with monkeypatch.context() as patched:\n"
        "        patched.setattr(a, 'b', 1)\n"
        "    failing_undo()\n"
        "    other.undo()\n"
    )
    assert undo_call_lines(source) == []


def test_no_test_calls_monkeypatch_undo():
    hits = []
    for path in sorted(TESTS_DIR.glob("*.py")):
        if path.name in ALLOWLIST:
            continue
        for line in undo_call_lines(path.read_text(encoding="utf-8")):
            hits.append(f"{path.name}:{line}")
    assert not hits, (
        "monkeypatch.undo() also reverts the conftest isolation fixtures; "
        "use `with monkeypatch.context() as m:` instead: " + ", ".join(hits)
    )
