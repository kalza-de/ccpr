"""Reusable test template for hook guard entry scripts.

Every guard entry script under `hooks/` must have a test module that
runs the script as a real subprocess (not its `decide()` function in
isolation) so exit codes and stderr/stdout are exercised exactly as
Claude Code would see them, covering three mandatory cases:

- **allowed** -- a payload the guard's rule explicitly allows.
- **forbidden** -- a payload the guard's rule explicitly blocks.
- **broken_input** -- invalid JSON, empty stdin, or a payload missing
  (or misusing) a required field.

`run_guard_case()` below is the shared subprocess runner. Each test
should assert a *positive* marker specific to the branch it exercises
(the guard's own reason text on stdout for "allowed", on stderr for
"forbidden"/"broken_input" -- see `ccpr.hooks.harness.run_guard()`),
not merely "the process didn't block"/"the process blocked".

Registration convention for the coverage meta-test
(tests/test_hook_guard_coverage.py): a guard's test module
(tests/hooks/test_<guard>.py) declares a module-level `GUARD_COVERAGE`
dict:

    GUARD_COVERAGE = {
        "entry_script": "<guard-file>.py",  # filename under hooks/
        "cases": {"allowed", "forbidden", "broken_input"},
    }

The meta-test loads every tests/hooks/test_*.py module directly and
fails if any *.py file under hooks/ lacks a module declaring all
three mandatory cases for it.
"""

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
HOOKS_DIR = REPO_ROOT / "hooks"

MANDATORY_CASES = frozenset({"allowed", "forbidden", "broken_input"})


def run_guard_case(entry_script, stdin_text):
    """Run `hooks/<entry_script>` as a subprocess with `stdin_text` on
    stdin. Returns the `subprocess.CompletedProcess`.
    """
    path = HOOKS_DIR / entry_script
    return subprocess.run(
        [sys.executable, str(path)],
        input=stdin_text,
        capture_output=True,
        text=True,
    )
