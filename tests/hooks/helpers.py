"""Reusable test template for guard hooks (`ccpr hook <name>`).

Every guard in `ccpr.hooknames.HOOK_KINDS` must have a test module that
runs `ccpr hook <name>` as a real subprocess (not its `decide()` function in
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
        "hook": "<guard-name>",  # a guard name in HOOK_KINDS
        "cases": {"allowed", "forbidden", "broken_input"},
    }

The meta-test loads every tests/hooks/test_*.py module directly and
fails if any guard in `HOOK_KINDS` lacks a module declaring all
three mandatory cases for it.
"""

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SRC_ROOT = REPO_ROOT / "src"

MANDATORY_CASES = frozenset({"allowed", "forbidden", "broken_input"})


def run_guard_case(hook_name, stdin_text, *, env=None):
    """Run `ccpr hook <hook_name>` as a subprocess with `stdin_text` on
    stdin. Returns the `subprocess.CompletedProcess`.

    `env`, if given, replaces the subprocess's environment (not merged
    with the caller's) -- a guard that reads an env var (e.g.
    `CLAUDE_PROJECT_DIR`) needs a test seam for "the var is unset" as
    well as "the var is set to X", and a merge could leak the test
    runner's own environment into either case. `PYTHONPATH` is always
    set on top, so the launched ccpr is this checkout's.
    """
    launched = dict(os.environ if env is None else env)
    launched["PYTHONPATH"] = str(SRC_ROOT)
    return subprocess.run(
        [sys.executable, "-m", "ccpr", "hook", hook_name],
        input=stdin_text,
        capture_output=True,
        text=True,
        env=launched,
    )
