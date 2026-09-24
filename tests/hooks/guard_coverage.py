"""Guard-coverage diffing logic backing the "a guard without tests
fails" meta-test (tests/test_hook_guard_coverage.py).

Not named `coverage.py` on purpose: that name shadows the well-known
`coverage` PyPI package if it's ever installed alongside pytest.

Registration convention: a guard's test module
(tests/hooks/test_<guard>.py) declares a module-level `GUARD_COVERAGE`
dict:

    GUARD_COVERAGE = {
        "entry_script": "<guard-file>.py",  # filename under hooks/
        "cases": {"allowed", "forbidden", "broken_input"},
    }

`load_declared_coverage()` loads every `tests/hooks/test_*.py` module
directly via `importlib` (not relying on pytest's own collection
order, so the result is the same whether the whole suite or just this
file runs) and merges their declarations.
"""

import importlib.util

MANDATORY_CASES = frozenset({"allowed", "forbidden", "broken_input"})


def discover_guard_entry_scripts(hooks_dir):
    """Filenames of every guard entry script under `hooks_dir`."""
    if not hooks_dir.is_dir():
        return []
    return sorted(p.name for p in hooks_dir.glob("*.py"))


def _load_module(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_declared_coverage(tests_hooks_dir):
    """`{entry_script: {case, ...}}`, merged across every
    `test_*.py` module under `tests_hooks_dir` that declares a
    `GUARD_COVERAGE` marker. Modules without the marker are ignored.
    """
    coverage = {}
    if not tests_hooks_dir.is_dir():
        return coverage

    for path in sorted(tests_hooks_dir.glob("test_*.py")):
        module = _load_module(path)
        declared = getattr(module, "GUARD_COVERAGE", None)
        if declared is None:
            continue
        entry_script = declared["entry_script"]
        cases = set(declared["cases"])
        coverage.setdefault(entry_script, set()).update(cases)

    return coverage


def find_coverage_gaps(guards, coverage):
    """`{guard: {missing_case, ...}}` for every guard in `guards`
    that is missing at least one of `MANDATORY_CASES`. A guard with
    full coverage is omitted entirely.
    """
    gaps = {}
    for guard in guards:
        missing = MANDATORY_CASES - coverage.get(guard, set())
        if missing:
            gaps[guard] = missing
    return gaps


def find_stale_registrations(guards, coverage):
    """Entry-script names present in `coverage` but not in `guards`
    (e.g. a guard that was renamed or removed but whose test module
    still declares `GUARD_COVERAGE` for the old filename).
    """
    return set(coverage) - set(guards)
