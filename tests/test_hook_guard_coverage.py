"""Meta-test: "a guard without tests fails."

Every guard in `ccpr.hooknames.HOOK_KINDS` must have a test module
declaring full coverage of the three mandatory cases (see
tests/hooks/helpers.py for the registration convention:
`GUARD_COVERAGE = {"hook": ..., "cases": {...}}` at module level in a `tests/hooks/test_<guard>.py` module).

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
    discover_guard_hooks,
    find_coverage_gaps,
    find_stale_registrations,
    load_declared_coverage,
)

from ccpr.hooknames import HOOK_KINDS  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


def _write_test_module(tests_hooks_dir, filename, hook, cases):
    tests_hooks_dir.mkdir(parents=True, exist_ok=True)
    cases_repr = "{" + ", ".join(repr(c) for c in cases) + "}"
    (tests_hooks_dir / filename).write_text(
        f"GUARD_COVERAGE = {{'hook': {hook!r}, 'cases': {cases_repr}}}\n"
    )


def test_discover_guard_hooks_lists_guard_names_only():
    kinds = {"b-guard": "guard", "a-guard": "guard", "some-context": "context"}

    assert discover_guard_hooks(kinds) == ["a-guard", "b-guard"]


def test_discover_guard_hooks_on_no_guards_returns_empty():
    assert discover_guard_hooks({"some-context": "context"}) == []


def test_load_declared_coverage_merges_across_modules(tmp_path):
    tests_hooks_dir = tmp_path / "tests_hooks"
    _write_test_module(tests_hooks_dir, "test_a.py", "a-guard", {"allowed"})
    _write_test_module(tests_hooks_dir, "test_a_more.py", "a-guard", {"forbidden", "broken_input"})

    coverage = load_declared_coverage(tests_hooks_dir)

    assert coverage == {"a-guard": {"allowed", "forbidden", "broken_input"}}


def test_load_declared_coverage_ignores_modules_without_the_marker(tmp_path):
    tests_hooks_dir = tmp_path / "tests_hooks"
    tests_hooks_dir.mkdir(parents=True)
    (tests_hooks_dir / "test_helpers_only.py").write_text("def helper():\n    return 1\n")

    assert load_declared_coverage(tests_hooks_dir) == {}


def test_find_coverage_gaps_flags_a_guard_with_no_test_module():
    gaps = find_coverage_gaps(["a-guard"], {})

    assert gaps == {"a-guard": MANDATORY_CASES}


def test_find_coverage_gaps_flags_a_partially_covered_guard():
    gaps = find_coverage_gaps(["a-guard"], {"a-guard": {"allowed"}})

    assert gaps == {"a-guard": {"forbidden", "broken_input"}}


def test_find_coverage_gaps_is_empty_for_a_fully_covered_guard():
    gaps = find_coverage_gaps(["a-guard"], {"a-guard": set(MANDATORY_CASES)})

    assert gaps == {}


def test_find_stale_registrations_flags_coverage_for_a_removed_guard():
    stale = find_stale_registrations(["a-guard"], {"a-guard": {"allowed"}, "ghost-guard": {"allowed"}})

    assert stale == {"ghost-guard"}


def test_every_real_guard_hook_has_full_mandatory_case_coverage():
    tests_hooks_dir = REPO_ROOT / "tests" / "hooks"

    guards = discover_guard_hooks()
    coverage = load_declared_coverage(tests_hooks_dir)
    gaps = find_coverage_gaps(guards, coverage)

    assert guards, "expected at least one shipped guard hook"
    assert not gaps, f"Guard(s) without full test coverage: {gaps}"


def test_a_guard_hook_without_a_registered_test_module_is_reported_as_a_gap():
    tests_hooks_dir = REPO_ROOT / "tests" / "hooks"

    guards = discover_guard_hooks({**HOOK_KINDS, "unregistered-guard": "guard"})
    gaps = find_coverage_gaps(guards, load_declared_coverage(tests_hooks_dir))

    assert gaps == {"unregistered-guard": MANDATORY_CASES}


def test_no_real_guard_coverage_is_declared_for_a_nonexistent_guard():
    tests_hooks_dir = REPO_ROOT / "tests" / "hooks"

    guards = discover_guard_hooks()
    coverage = load_declared_coverage(tests_hooks_dir)
    stale = find_stale_registrations(guards, coverage)

    assert not stale, f"GUARD_COVERAGE registered for missing guard(s): {stale}"
