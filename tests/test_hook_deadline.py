"""Subprocess-level tests for `run_guard()`'s wall-clock deadline.

These run the real fixture entry script (tests/fixtures/hooks/deadline_guard.py)
as a subprocess so a stalled stdin read and a hung `decide()` are
genuine OS-level blocking conditions, not something an in-memory
`io.StringIO` double could reproduce -- see that fixture's module
docstring for why, and for the TEST-ONLY env vars it reads.

A short `deadline_seconds` (well under a second) keeps this suite
fast; production code never gets this value from the environment (see
scripts/ccpr/hooks/harness.py's module docstring for the production
default).
"""

import os
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEADLINE_FIXTURE = REPO_ROOT / "tests" / "fixtures" / "hooks" / "deadline_guard.py"

# Generous multiple of the test deadline so a loaded CI box doesn't
# flake; still small in absolute terms, so the suite stays fast.
TEST_DEADLINE_SECONDS = 0.3
SUBPROCESS_TIMEOUT_SECONDS = 5


def _run(env_overrides, stdin_text=None, stdin_pipe_open=False):
    env = dict(os.environ)
    env["CCPR_TEST_DEADLINE_SECONDS"] = str(TEST_DEADLINE_SECONDS)
    env.update(env_overrides)

    if stdin_pipe_open:
        # A real pipe that stays open with no data written and is
        # never closed -- the only faithful way to reproduce a
        # stalled stdin read; an io.StringIO can't block.
        #
        # Deliberately not using communicate(): with input=None it
        # would close stdin right away, turning a "stalled write"
        # into an immediate EOF (empty stdin) -- the wrong failure
        # mode. Instead, wait for the process to terminate on its own
        # (it must, via the deadline watchdog) without ever touching
        # its stdin, then read the already-closed-by-exit stdout/
        # stderr pipes -- safe to read to EOF once the child is gone.
        proc = subprocess.Popen(
            [sys.executable, str(DEADLINE_FIXTURE)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )
        try:
            proc.wait(timeout=SUBPROCESS_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise AssertionError(
                "guard did not exit within the subprocess timeout -- the "
                "deadline watchdog failed to terminate a stalled stdin read"
            )
        stdout = proc.stdout.read()
        stderr = proc.stderr.read()
        proc.stdin.close()
        return subprocess.CompletedProcess(proc.args, proc.returncode, stdout, stderr)

    return subprocess.run(
        [sys.executable, str(DEADLINE_FIXTURE)],
        input=stdin_text if stdin_text is not None else '{"session_id": "abc"}',
        capture_output=True,
        text=True,
        env=env,
        timeout=SUBPROCESS_TIMEOUT_SECONDS,
    )


def test_stalled_stdin_fails_closed_within_deadline():
    start = time.monotonic()

    result = _run({}, stdin_pipe_open=True)

    elapsed = time.monotonic() - start
    assert result.returncode == 2
    assert f"deadline of {TEST_DEADLINE_SECONDS}s exceeded" in result.stderr
    # Small margin above the deadline for process-spawn/scheduling
    # overhead, but nowhere near Claude Code's own hook timeout.
    assert elapsed < TEST_DEADLINE_SECONDS + 2.0


def test_hanging_decide_fails_closed_within_deadline():
    start = time.monotonic()

    result = _run({"CCPR_TEST_DECIDE_SLEEP_SECONDS": "60"})

    elapsed = time.monotonic() - start
    assert result.returncode == 2
    assert f"deadline of {TEST_DEADLINE_SECONDS}s exceeded" in result.stderr
    assert elapsed < TEST_DEADLINE_SECONDS + 2.0


def test_fast_allow_exits_zero_and_deadline_message_never_appears():
    result = _run({})

    assert result.returncode == 0
    assert "fixture allow reason" in result.stdout
    assert "deadline" not in result.stderr


def test_fast_block_exits_two_with_block_reason_not_deadline_message():
    result = _run({"CCPR_TEST_DECISION": "block"})

    assert result.returncode == 2
    assert "fixture block reason" in result.stderr
    assert "deadline of" not in result.stderr
