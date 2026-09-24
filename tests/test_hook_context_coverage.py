"""Meta-test: "a context hook without tests fails" -- the
never-blocking counterpart of tests/test_hook_guard_coverage.py.

See tests/hooks/context_coverage.py for the registration convention
(`CONTEXT_COVERAGE = {"entry_script": ..., "cases": {...}}` at module
level in a tests/hooks/test_<hook>.py module).

The diffing logic is unit-tested here against throwaway `tmp_path`
directories first, then applied to the real repository -- same
two-step structure test_hook_guard_coverage.py uses for the guard
side.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "hooks"))
from context_coverage import (  # noqa: E402
    CONTEXT_MANDATORY_CASES,
    discover_context_hook_entry_scripts,
    find_context_coverage_gaps,
    find_stale_context_registrations,
    load_declared_context_coverage,
)
from guard_coverage import discover_guard_entry_scripts  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


def _write_hook(context_dir, filename):
    context_dir.mkdir(parents=True, exist_ok=True)
    (context_dir / filename).write_text("#!/usr/bin/env python3\n")


def _write_test_module(tests_hooks_dir, filename, entry_script, cases):
    tests_hooks_dir.mkdir(parents=True, exist_ok=True)
    cases_repr = "{" + ", ".join(repr(c) for c in cases) + "}"
    (tests_hooks_dir / filename).write_text(
        f"CONTEXT_COVERAGE = {{'entry_script': {entry_script!r}, 'cases': {cases_repr}}}\n"
    )


def test_discover_context_hook_entry_scripts_lists_py_files_only(tmp_path):
    context_dir = tmp_path / "hooks" / "context"
    _write_hook(context_dir, "a_hook.py")
    _write_hook(context_dir, "b_hook.py")
    (context_dir / "README.md").write_text("# not a hook\n")

    assert discover_context_hook_entry_scripts(context_dir) == ["a_hook.py", "b_hook.py"]


def test_discover_context_hook_entry_scripts_on_missing_dir_returns_empty(tmp_path):
    assert discover_context_hook_entry_scripts(tmp_path / "does-not-exist") == []


def test_load_declared_context_coverage_merges_across_modules(tmp_path):
    tests_hooks_dir = tmp_path / "tests_hooks"
    _write_test_module(tests_hooks_dir, "test_a.py", "a_hook.py", {"normal"})
    _write_test_module(tests_hooks_dir, "test_a_more.py", "a_hook.py", {"degrades_gracefully"})

    coverage = load_declared_context_coverage(tests_hooks_dir)

    assert coverage == {"a_hook.py": {"normal", "degrades_gracefully"}}


def test_load_declared_context_coverage_ignores_modules_without_the_marker(tmp_path):
    tests_hooks_dir = tmp_path / "tests_hooks"
    tests_hooks_dir.mkdir(parents=True)
    (tests_hooks_dir / "test_helpers_only.py").write_text("def helper():\n    return 1\n")

    assert load_declared_context_coverage(tests_hooks_dir) == {}


def test_find_context_coverage_gaps_flags_a_hook_with_no_test_module():
    gaps = find_context_coverage_gaps(["a_hook.py"], {})

    assert gaps == {"a_hook.py": CONTEXT_MANDATORY_CASES}


def test_find_context_coverage_gaps_flags_a_partially_covered_hook():
    gaps = find_context_coverage_gaps(["a_hook.py"], {"a_hook.py": {"normal"}})

    assert gaps == {"a_hook.py": {"degrades_gracefully"}}


def test_find_context_coverage_gaps_is_empty_for_a_fully_covered_hook():
    gaps = find_context_coverage_gaps(["a_hook.py"], {"a_hook.py": set(CONTEXT_MANDATORY_CASES)})

    assert gaps == {}


def test_find_stale_context_registrations_flags_coverage_for_a_removed_hook():
    stale = find_stale_context_registrations(
        ["a_hook.py"], {"a_hook.py": {"normal"}, "ghost_hook.py": {"normal"}}
    )

    assert stale == {"ghost_hook.py"}


def test_every_real_context_hook_entry_script_has_full_mandatory_case_coverage():
    context_dir = REPO_ROOT / "hooks" / "context"
    tests_hooks_dir = REPO_ROOT / "tests" / "hooks"

    hooks = discover_context_hook_entry_scripts(context_dir)
    coverage = load_declared_context_coverage(tests_hooks_dir)
    gaps = find_context_coverage_gaps(hooks, coverage)

    assert not gaps, f"Context hook(s) without full test coverage: {gaps}"


def test_no_real_context_coverage_is_declared_for_a_nonexistent_hook():
    context_dir = REPO_ROOT / "hooks" / "context"
    tests_hooks_dir = REPO_ROOT / "tests" / "hooks"

    hooks = discover_context_hook_entry_scripts(context_dir)
    coverage = load_declared_context_coverage(tests_hooks_dir)
    stale = find_stale_context_registrations(hooks, coverage)

    assert not stale, f"CONTEXT_COVERAGE registered for missing context hook(s): {stale}"


def test_the_guard_coverage_scan_never_picks_up_a_context_hook():
    """Design-invariant regression guard: `hooks/*.py` (guard
    discovery) and `hooks/context/*.py` (context-hook discovery) must
    stay disjoint, since that's the entire mechanism that keeps a
    context hook out of the *guard* coverage meta-test (see
    scripts/ccpr/schema/hook_registry.py's module docstring). If a
    future refactor ever made `discover_guard_entry_scripts()`
    recursive, every context hook would suddenly also need the three
    guard-shaped GUARD_COVERAGE cases -- this test exists to catch
    that regression immediately rather than via a confusing meta-test
    failure elsewhere.
    """
    guard_hooks = set(discover_guard_entry_scripts(REPO_ROOT / "hooks"))
    context_hook_names = set(discover_context_hook_entry_scripts(REPO_ROOT / "hooks" / "context"))

    assert context_hook_names, "expected at least one shipped context hook by this point in IC-23"
    assert guard_hooks.isdisjoint(context_hook_names)
