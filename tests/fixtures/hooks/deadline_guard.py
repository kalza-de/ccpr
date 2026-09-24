#!/usr/bin/env python3
"""Fixture for tests/test_hook_deadline.py.

Not a production guard: it is not registered under `hooks/` and not
subject to the guard-coverage meta-test (see
tests/fixtures/hooks/broken_import_guard.py for the same convention).
This fixture exists to exercise `run_guard()`'s wall-clock deadline
end to end as a real subprocess -- a stalled stdin read or a hung
`decide()` can only be reproduced faithfully by an actual blocked OS
read/thread, not by an in-memory `io.StringIO` double.

Two TEST-ONLY environment variables control it. Both are read only by
this fixture script, never by `ccpr.hooks.harness` itself -- the
harness's `deadline_seconds` stays a plain function parameter, so
nothing about a real guard's deadline is ever configurable via
untrusted process environment:

- `CCPR_TEST_DEADLINE_SECONDS` (required): the `deadline_seconds`
  passed to `run_guard()`. Required rather than defaulted, so a
  missing env var fails this fixture loudly instead of silently
  running with a production-sized deadline in a test.
- `CCPR_TEST_DECIDE_SLEEP_SECONDS` (optional, default `0`): how long
  `decide()` sleeps before returning. Left at `0` to exercise a hang
  in `_read_payload()` (stalled stdin) instead of in `decide()`.
- `CCPR_TEST_DECISION` (optional, default `allow`): `"allow"` or
  `"block"`, to also cover the fast-path cases without a second
  fixture file.
- `CCPR_TEST_REASON_BYTES` (optional, default unset): if set, the
  block reason is padded to this many bytes. Used to reproduce a
  `report()` write that blocks on a full, undrained OS pipe buffer
  (the parent test process deliberately not reading stdout/stderr) --
  the deadline must still fire and terminate the process even though
  the blocking happens *after* `decide()` has already returned.
"""

import os
import sys
import time
from pathlib import Path


def main():
    try:
        repo_root = Path(__file__).resolve().parent.parent.parent.parent
        scripts_dir = str(repo_root / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        from ccpr.hooks.harness import Decision, run_guard
    except Exception as exc:
        try:
            print(f"ccpr guard deadline_guard failed closed: import error: {exc}", file=sys.stderr)
        except Exception:
            pass
        return 2

    deadline_seconds = float(os.environ["CCPR_TEST_DEADLINE_SECONDS"])
    sleep_seconds = float(os.environ.get("CCPR_TEST_DECIDE_SLEEP_SECONDS", "0"))
    decision_kind = os.environ.get("CCPR_TEST_DECISION", "allow")
    reason_bytes = os.environ.get("CCPR_TEST_REASON_BYTES")

    def decide(payload):
        if sleep_seconds:
            time.sleep(sleep_seconds)
        if decision_kind == "block":
            reason = "fixture block reason"
            if reason_bytes:
                reason = reason.ljust(int(reason_bytes), "x")
            return Decision.block(reason)
        return Decision.allow("fixture allow reason")

    return run_guard(decide, name="deadline_guard", deadline_seconds=deadline_seconds)


if __name__ == "__main__":
    sys.exit(main())
