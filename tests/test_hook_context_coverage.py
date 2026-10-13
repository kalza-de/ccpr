"""Meta-test: "a context hook without tests fails" -- the
never-blocking counterpart of tests/test_hook_guard_coverage.py.

See tests/hooks/context_coverage.py for the registration convention
(`CONTEXT_COVERAGE = {"hook": ..., "cases": {...}}` at module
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
    discover_context_hooks,
    find_context_coverage_gaps,
    find_stale_context_registrations,
    load_declared_context_coverage,
)
from ccpr.hooknames import HOOK_KINDS  # noqa: E402
from guard_coverage import discover_guard_hooks  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


def _write_test_module(tests_hooks_dir, filename, hook, cases):
    tests_hooks_dir.mkdir(parents=True, exist_ok=True)
    cases_repr = "{" + ", ".join(repr(c) for c in cases) + "}"
    (tests_hooks_dir / filename).write_text(
        f"CONTEXT_COVERAGE = {{'hook': {hook!r}, 'cases': {cases_repr}}}\n"
    )


def test_discover_context_hooks_lists_context_names_only():
    kinds = {"b-hook": "context", "a-hook": "context", "some-guard": "guard"}

    assert discover_context_hooks(kinds) == ["a-hook", "b-hook"]


def test_discover_context_hooks_on_no_context_hooks_returns_empty():
    assert discover_context_hooks({"some-guard": "guard"}) == []


def test_load_declared_context_coverage_merges_across_modules(tmp_path):
    tests_hooks_dir = tmp_path / "tests_hooks"
    _write_test_module(tests_hooks_dir, "test_a.py", "a-hook", {"normal"})
    _write_test_module(tests_hooks_dir, "test_a_more.py", "a-hook", {"degrades_gracefully"})

    coverage = load_declared_context_coverage(tests_hooks_dir)

    assert coverage == {"a-hook": {"normal", "degrades_gracefully"}}


def test_load_declared_context_coverage_ignores_modules_without_the_marker(tmp_path):
    tests_hooks_dir = tmp_path / "tests_hooks"
    tests_hooks_dir.mkdir(parents=True)
    (tests_hooks_dir / "test_helpers_only.py").write_text("def helper():\n    return 1\n")

    assert load_declared_context_coverage(tests_hooks_dir) == {}


def test_find_context_coverage_gaps_flags_a_hook_with_no_test_module():
    gaps = find_context_coverage_gaps(["a-hook"], {})

    assert gaps == {"a-hook": CONTEXT_MANDATORY_CASES}


def test_find_context_coverage_gaps_flags_a_partially_covered_hook():
    gaps = find_context_coverage_gaps(["a-hook"], {"a-hook": {"normal"}})

    assert gaps == {"a-hook": {"degrades_gracefully"}}


def test_find_context_coverage_gaps_is_empty_for_a_fully_covered_hook():
    gaps = find_context_coverage_gaps(["a-hook"], {"a-hook": set(CONTEXT_MANDATORY_CASES)})

    assert gaps == {}


def test_find_stale_context_registrations_flags_coverage_for_a_removed_hook():
    stale = find_stale_context_registrations(
        ["a-hook"], {"a-hook": {"normal"}, "ghost-hook": {"normal"}}
    )

    assert stale == {"ghost-hook"}


def test_every_real_context_hook_has_full_mandatory_case_coverage():
    tests_hooks_dir = REPO_ROOT / "tests" / "hooks"

    hooks = discover_context_hooks()
    coverage = load_declared_context_coverage(tests_hooks_dir)
    gaps = find_context_coverage_gaps(hooks, coverage)

    assert hooks, "expected at least one shipped context hook"
    assert not gaps, f"Context hook(s) without full test coverage: {gaps}"


def test_a_context_hook_without_a_registered_test_module_is_reported_as_a_gap():
    tests_hooks_dir = REPO_ROOT / "tests" / "hooks"

    hooks = discover_context_hooks({**HOOK_KINDS, "unregistered-hook": "context"})
    gaps = find_context_coverage_gaps(hooks, load_declared_context_coverage(tests_hooks_dir))

    assert gaps == {"unregistered-hook": CONTEXT_MANDATORY_CASES}


def test_no_real_context_coverage_is_declared_for_a_nonexistent_hook():
    tests_hooks_dir = REPO_ROOT / "tests" / "hooks"

    hooks = discover_context_hooks()
    coverage = load_declared_context_coverage(tests_hooks_dir)
    stale = find_stale_context_registrations(hooks, coverage)

    assert not stale, f"CONTEXT_COVERAGE registered for missing context hook(s): {stale}"


def test_a_hook_is_either_a_guard_or_a_context_hook_never_both():
    """Design-invariant regression guard: the guard and context coverage
    meta-tests each iterate their own kind of `HOOK_KINDS`; a name in
    both would need the cases of both kinds.
    """
    assert discover_guard_hooks()
    assert discover_context_hooks()
    assert set(discover_guard_hooks()).isdisjoint(discover_context_hooks())
