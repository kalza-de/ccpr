"""Reusable test template for context-hook entry scripts (IC-23) --
the never-blocking counterpart of tests/hooks/helpers.py.

Every context hook entry script under `hooks/context/` must have a
test module that runs the script as a real subprocess (not its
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
        "entry_script": "<hook-file>.py",  # filename under hooks/context/
        "cases": {"normal", "degrades_gracefully"},
    }
"""

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
CONTEXT_HOOKS_DIR = REPO_ROOT / "hooks" / "context"

CONTEXT_MANDATORY_CASES = frozenset({"normal", "degrades_gracefully"})


def run_context_hook_case(entry_script, stdin_text, *, env=None):
    """Run `hooks/context/<entry_script>` as a subprocess with
    `stdin_text` on stdin. Returns the `subprocess.CompletedProcess`.

    `env`, if given, replaces the subprocess's environment entirely --
    same rationale as `tests.hooks.helpers.run_guard_case`'s `env`
    parameter.
    """
    path = CONTEXT_HOOKS_DIR / entry_script
    return subprocess.run(
        [sys.executable, str(path)],
        input=stdin_text,
        capture_output=True,
        text=True,
        env=env,
    )
