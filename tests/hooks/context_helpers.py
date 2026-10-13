"""Reusable test template for context hooks (`ccpr hook <name>`) --
the never-blocking counterpart of tests/hooks/helpers.py.

Every context hook in `ccpr.hooknames.HOOK_KINDS` must have a
test module that runs `ccpr hook <name>` as a real subprocess (not its
`build()` function in isolation) so exit codes and stdout are
exercised exactly as Claude Code would see them, covering two
mandatory cases:

- **normal** -- a well-formed payload producing the expected context
  text on stdout, exit code 0.
- **degrades_gracefully** -- an internal failure (broken stdin,
  invalid JSON, a missing required field, ...) still exits 0 with a
  short `[ccpr] <name> unavailable: ...` warning line, never a
  non-zero exit and never a crash.

Registration convention for the coverage meta-test
(tests/test_hook_context_coverage.py): a context hook's test module
(tests/hooks/test_<hook>.py) declares a module-level
`CONTEXT_COVERAGE` dict:

    CONTEXT_COVERAGE = {
        "hook": "<hook-name>",  # a context hook name in HOOK_KINDS
        "cases": {"normal", "degrades_gracefully"},
    }
"""

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SRC_ROOT = REPO_ROOT / "src"

CONTEXT_MANDATORY_CASES = frozenset({"normal", "degrades_gracefully"})


def run_context_hook_case(hook_name, stdin_text, *, env=None):
    """Run `ccpr hook <hook_name>` as a subprocess with `stdin_text` on
    stdin. Returns the `subprocess.CompletedProcess`.

    `env`, if given, replaces the subprocess's environment (`PYTHONPATH`
    is set on top) -- same rationale as
    `tests.hooks.helpers.run_guard_case`'s `env` parameter.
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
