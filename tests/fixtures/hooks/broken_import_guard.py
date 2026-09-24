#!/usr/bin/env python3
"""Fixture for tests/test_hook_harness.py.

An entry script whose own package import fails, used to prove the
ImportError case still exits 2 (see the "Entry script structure"
section of scripts/ccpr/hooks/harness.py's module docstring). This is
not a real guard: it is not registered under hooks/ and is not
subject to the guard-coverage meta-test.
"""

import sys


def main():
    try:
        # Deliberately nonexistent module: this import intentionally
        # fails before the harness itself is ever reached.
        from ccpr.hooks.this_module_does_not_exist import decide  # noqa: F401
    except Exception as exc:
        try:
            print(
                f"ccpr guard broken_import_guard failed closed: import error: {exc}",
                file=sys.stderr,
            )
        except Exception:
            pass
        return 2
    return 0  # unreachable


if __name__ == "__main__":
    sys.exit(main())
