"""Meta-test: "a guard without tests fails."

Every guard entry script under `hooks/` must have a test module
declaring full coverage of the three mandatory cases (see
tests/hooks/helpers.py for the registration convention:
`GUARD_COVERAGE = {"entry_script": ..., "cases": {...}}` at module
level in a `tests/hooks/test_<guard>.py` module).

The diffing logic (tests/hooks/guard_coverage.py) is unit-tested here
against throwaway `tmp_path` directories first, so the "missing
coverage"/"unknown case"/"stale registration" failure paths are
themselves verified rather than only exercised implicitly by whatever
guards happen to exist today. The final test in this module then
applies the same logic to the real repository.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "hooks"))
from guard_coverage import (  # noqa: E402
    MANDATORY_CASES,
    discover_guard_entry_scripts,
    find_coverage_gaps,
    find_stale_registrations,
    load_declared_coverage,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _write_guard(hooks_dir, filename):
    hooks_dir.mkdir(parents=True, exist_ok=True)
    (hooks_dir / filename).write_text("#!/usr/bin/env python3\n")


def _write_test_module(tests_hooks_dir, filename, entry_script, cases):
    tests_hooks_dir.mkdir(parents=True, exist_ok=True)
    cases_repr = "{" + ", ".join(repr(c) for c in cases) + "}"
    (tests_hooks_dir / filename).write_text(
        f"GUARD_COVERAGE = {{'entry_script': {entry_script!r}, 'cases': {cases_repr}}}\n"
    )


def test_discover_guard_entry_scripts_lists_py_files_only(tmp_path):
    hooks_dir = tmp_path / "hooks"
    _write_guard(hooks_dir, "a_guard.py")
    _write_guard(hooks_dir, "b_guard.py")
    (hooks_dir / ".gitkeep").write_text("")
    (hooks_dir / "README.md").write_text("# not a guard\n")

    assert discover_guard_entry_scripts(hooks_dir) == ["a_guard.py", "b_guard.py"]


def test_discover_guard_entry_scripts_on_missing_dir_returns_empty(tmp_path):
    assert discover_guard_entry_scripts(tmp_path / "does-not-exist") == []


def test_load_declared_coverage_merges_across_modules(tmp_path):
    tests_hooks_dir = tmp_path / "tests_hooks"
    _write_test_module(tests_hooks_dir, "test_a.py", "a_guard.py", {"allowed"})
    _write_test_module(tests_hooks_dir, "test_a_more.py", "a_guard.py", {"forbidden", "broken_input"})

    coverage = load_declared_coverage(tests_hooks_dir)

    assert coverage == {"a_guard.py": {"allowed", "forbidden", "broken_input"}}


def test_load_declared_coverage_ignores_modules_without_the_marker(tmp_path):
    tests_hooks_dir = tmp_path / "tests_hooks"
    tests_hooks_dir.mkdir(parents=True)
    (tests_hooks_dir / "test_helpers_only.py").write_text("def helper():\n    return 1\n")

    assert load_declared_coverage(tests_hooks_dir) == {}


def test_find_coverage_gaps_flags_a_guard_with_no_test_module():
    gaps = find_coverage_gaps(["a_guard.py"], {})

    assert gaps == {"a_guard.py": MANDATORY_CASES}


def test_find_coverage_gaps_flags_a_partially_covered_guard():
    gaps = find_coverage_gaps(["a_guard.py"], {"a_guard.py": {"allowed"}})

    assert gaps == {"a_guard.py": {"forbidden", "broken_input"}}


def test_find_coverage_gaps_is_empty_for_a_fully_covered_guard():
    gaps = find_coverage_gaps(["a_guard.py"], {"a_guard.py": set(MANDATORY_CASES)})

    assert gaps == {}


def test_find_stale_registrations_flags_coverage_for_a_removed_guard():
    stale = find_stale_registrations(["a_guard.py"], {"a_guard.py": {"allowed"}, "ghost_guard.py": {"allowed"}})

    assert stale == {"ghost_guard.py"}


def test_every_real_guard_entry_script_has_full_mandatory_case_coverage():
    hooks_dir = REPO_ROOT / "hooks"
    tests_hooks_dir = REPO_ROOT / "tests" / "hooks"

    guards = discover_guard_entry_scripts(hooks_dir)
    coverage = load_declared_coverage(tests_hooks_dir)
    gaps = find_coverage_gaps(guards, coverage)

    assert not gaps, f"Guard(s) without full test coverage: {gaps}"


def test_no_real_guard_coverage_is_declared_for_a_nonexistent_guard():
    hooks_dir = REPO_ROOT / "hooks"
    tests_hooks_dir = REPO_ROOT / "tests" / "hooks"

    guards = discover_guard_entry_scripts(hooks_dir)
    coverage = load_declared_coverage(tests_hooks_dir)
    stale = find_stale_registrations(guards, coverage)

    assert not stale, f"GUARD_COVERAGE registered for missing guard(s): {stale}"
