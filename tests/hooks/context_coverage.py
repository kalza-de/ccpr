"""Context-hook coverage diffing logic backing the "a context hook
without tests fails" meta-test (tests/test_hook_context_coverage.py).

Mirrors tests/hooks/guard_coverage.py's registration convention, one
directory level and one case vocabulary over: a context hook's test
module (tests/hooks/test_<hook>.py) declares a module-level
`CONTEXT_COVERAGE` dict:

    CONTEXT_COVERAGE = {
        "entry_script": "<hook-file>.py",  # filename under hooks/context/
        "cases": {"normal", "degrades_gracefully"},
    }

Context hooks are never blocking (see scripts/ccpr/hooks/context_harness.py),
so their mandatory cases differ from a guard's allow/forbidden/
broken_input split: "normal" is a well-formed payload producing the
expected context text, "degrades_gracefully" is any internal failure
(broken stdin, an exception, ...) still exiting 0 with a short warning
line instead of blocking or crashing.

`discover_context_hook_entry_scripts()` globs `hooks/context/*.py`
directly (not `hooks/**/*.py`) -- deliberately scoped to exactly the
one directory the naming convention uses, the same way
`guard_coverage.discover_guard_entry_scripts()` only ever globs
`hooks/*.py` non-recursively (see that module's docstring and
scripts/ccpr/schema/hook_registry.py's module docstring for why the
two scans staying disjoint is what keeps a context hook out of the
*guard* coverage meta-test in the first place).
"""

import importlib.util

CONTEXT_MANDATORY_CASES = frozenset({"normal", "degrades_gracefully"})


def discover_context_hook_entry_scripts(context_hooks_dir):
    """Filenames of every context hook entry script under
    `context_hooks_dir` (normally `hooks/context/`).
    """
    if not context_hooks_dir.is_dir():
        return []
    return sorted(p.name for p in context_hooks_dir.glob("*.py"))


def _load_module(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_declared_context_coverage(tests_hooks_dir):
    """`{entry_script: {case, ...}}`, merged across every
    `test_*.py` module under `tests_hooks_dir` that declares a
    `CONTEXT_COVERAGE` marker. Modules without the marker (including
    ones that only declare the guard `GUARD_COVERAGE` marker) are
    ignored.
    """
    coverage = {}
    if not tests_hooks_dir.is_dir():
        return coverage

    for path in sorted(tests_hooks_dir.glob("test_*.py")):
        module = _load_module(path)
        declared = getattr(module, "CONTEXT_COVERAGE", None)
        if declared is None:
            continue
        entry_script = declared["entry_script"]
        cases = set(declared["cases"])
        coverage.setdefault(entry_script, set()).update(cases)

    return coverage


def find_context_coverage_gaps(hooks, coverage):
    """`{hook: {missing_case, ...}}` for every entry in `hooks` missing
    at least one of `CONTEXT_MANDATORY_CASES`. A fully-covered hook is
    omitted entirely.
    """
    gaps = {}
    for hook in hooks:
        missing = CONTEXT_MANDATORY_CASES - coverage.get(hook, set())
        if missing:
            gaps[hook] = missing
    return gaps


def find_stale_context_registrations(hooks, coverage):
    """Entry-script names present in `coverage` but not in `hooks`
    (e.g. a renamed or removed context hook whose test module still
    declares `CONTEXT_COVERAGE` for the old filename).
    """
    return set(coverage) - set(hooks)
