#!/usr/bin/env python3
"""Fixture for tests/test_hook_context_deadline.py.

Not a production context hook: it is not registered in
`ccpr.hooknames.HOOK_KINDS` and not subject to the context-coverage meta-test
(same convention as tests/fixtures/hooks/deadline_guard.py on the
guard side, which this mirrors -- see that fixture's module docstring
for the full rationale on why a genuinely stalled OS-level read/write
can only be reproduced by a real subprocess, not an `io.StringIO`
double). This fixture exercises
`ccpr.hooks.context_harness.run_context_hook()`'s wall-clock deadline
end to end.

Env vars, all TEST-ONLY (read only by this fixture, never by
`ccpr.hooks.context_harness` itself -- `deadline_seconds` stays a
plain function parameter):

- `CCPR_TEST_DEADLINE_SECONDS` (required): the `deadline_seconds`
  passed to `run_context_hook()`.
- `CCPR_TEST_BUILD_SLEEP_SECONDS` (optional, default `0`): how long
  `build()` sleeps before returning. Left at `0` to exercise a hang in
  the bounded stdin read instead.
- `CCPR_TEST_TEXT` (optional, default `"fixture text"`): the
  `ContextResult.text` `build()` returns.
- `CCPR_TEST_TEXT_BYTES` (optional): if set, `CCPR_TEST_TEXT` is
  padded to this many bytes -- used to reproduce a `report()` write
  that blocks on a full, undrained stdout pipe buffer (the parent test
  process deliberately not reading stdout), the same technique
  tests/test_hook_deadline.py's `CCPR_TEST_REASON_BYTES` uses on the
  guard side.
- `CCPR_TEST_JSON_EVENT` (optional): passed as `json_event`, so the
  hook runs in the JSON mode SessionStart uses.
"""

import os
import sys
import time
from pathlib import Path


def main():
    try:
        repo_root = Path(__file__).resolve().parent.parent.parent.parent
        scripts_dir = str(repo_root / "src")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        from ccpr.hooks.context_harness import ContextResult, run_context_hook
    except Exception as exc:
        try:
            print(f"[ccpr] deadline_context unavailable: import error: {exc}", file=sys.stdout)
        except Exception:
            pass
        return 0

    deadline_seconds = float(os.environ["CCPR_TEST_DEADLINE_SECONDS"])
    sleep_seconds = float(os.environ.get("CCPR_TEST_BUILD_SLEEP_SECONDS", "0"))
    text = os.environ.get("CCPR_TEST_TEXT", "fixture text")
    text_bytes = os.environ.get("CCPR_TEST_TEXT_BYTES")

    def build(payload):
        if sleep_seconds:
            time.sleep(sleep_seconds)
        body = text
        if text_bytes:
            body = body.ljust(int(text_bytes), "x")
        return ContextResult(text=body)

    return run_context_hook(
        build,
        name="deadline_context",
        deadline_seconds=deadline_seconds,
        json_event=os.environ.get("CCPR_TEST_JSON_EVENT") or None,
    )


if __name__ == "__main__":
    sys.exit(main())
