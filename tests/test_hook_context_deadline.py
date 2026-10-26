"""Subprocess-level tests for `run_context_hook()`'s wall-clock
deadline -- the never-blocking counterpart of tests/test_hook_deadline.py.

These run the real fixture script
(tests/fixtures/hooks/deadline_context.py) as a subprocess so a
stalled stdin read, a hung `build()`, and a `report()` write blocked
on a full, undrained stdout pipe are genuine OS-level blocking
conditions -- see that fixture's module docstring, and
tests/test_hook_deadline.py's identical rationale on the guard side.

Every case here must still exit **0**: unlike a guard, a context hook
has nothing to fail *closed* about (see
src/ccpr/hooks/context_harness.py's module docstring) -- the
deadline firing is only ever visible as a `[ccpr] deadline_context
unavailable: deadline of Ns exceeded` line on stdout, never a
different exit code.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEADLINE_FIXTURE = REPO_ROOT / "tests" / "fixtures" / "hooks" / "deadline_context.py"

# Same rationale as tests/test_hook_deadline.py's identically-named
# constant: short enough to keep this suite fast, nowhere near the
# production DEFAULT_DEADLINE_SECONDS.
TEST_DEADLINE_SECONDS = 1.0
SUBPROCESS_TIMEOUT_SECONDS = 5


def _run(env_overrides, stdin_text=None, stdin_pipe_open=False):
    env = dict(os.environ)
    env["CCPR_TEST_DEADLINE_SECONDS"] = str(TEST_DEADLINE_SECONDS)
    env.update(env_overrides)

    if stdin_pipe_open:
        # A real pipe left open with no data written and never closed
        # -- the only faithful way to reproduce a stalled stdin read;
        # an io.StringIO can't block. See tests/test_hook_deadline.py's
        # identical helper for the full reasoning.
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
                "context hook did not exit within the subprocess timeout -- the "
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


def test_stalled_stdin_degrades_gracefully_within_deadline_and_exits_zero():
    start = time.monotonic()

    result = _run({}, stdin_pipe_open=True)

    elapsed = time.monotonic() - start
    assert result.returncode == 0
    assert f"deadline of {TEST_DEADLINE_SECONDS}s exceeded" in result.stdout
    assert elapsed < TEST_DEADLINE_SECONDS + 2.0


def test_hanging_build_degrades_gracefully_within_deadline_and_exits_zero():
    start = time.monotonic()

    result = _run({"CCPR_TEST_BUILD_SLEEP_SECONDS": "60"})

    elapsed = time.monotonic() - start
    assert result.returncode == 0
    assert f"deadline of {TEST_DEADLINE_SECONDS}s exceeded" in result.stdout
    assert elapsed < TEST_DEADLINE_SECONDS + 2.0


def test_fast_normal_payload_exits_zero_and_deadline_message_never_appears():
    result = _run({})

    assert result.returncode == 0
    assert "fixture text" in result.stdout
    assert "deadline" not in result.stdout


def test_report_blocked_on_a_full_undrained_pipe_still_degrades_within_deadline():
    # build() itself returns promptly here -- the hang is in
    # *reporting* the text: a large payload written to stdout blocks
    # once it exceeds the OS pipe buffer, if the parent never reads
    # it (exactly what this test deliberately does not do). The
    # deadline must stay armed through report(), not just through
    # stdin-reading/build(), the same property
    # tests/test_hook_deadline.py verifies on the guard side -- see
    # context_harness.py's module docstring for why this is still a
    # real risk even though a context hook's payload is typically a
    # multi-section blob rather than a guard's one-line reason.
    env = {
        "CCPR_TEST_DEADLINE_SECONDS": str(TEST_DEADLINE_SECONDS),
        # Comfortably larger than a typical OS pipe buffer (64 KiB on
        # Linux) so the write blocks without a reader draining it.
        "CCPR_TEST_TEXT_BYTES": str(4 * 1024 * 1024),
    }
    full_env = dict(os.environ)
    full_env.update(env)

    proc = subprocess.Popen(
        [sys.executable, str(DEADLINE_FIXTURE)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=full_env,
    )
    try:
        proc.stdin.write('{"session_id": "abc"}')
        proc.stdin.close()
        # Deliberately never read proc.stdout/proc.stderr before
        # wait(): draining them would defeat the point of this test.
        proc.wait(timeout=SUBPROCESS_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        raise AssertionError(
            "context hook did not exit within the subprocess timeout -- the deadline "
            "watchdog failed to terminate a report() blocked on a full pipe"
        )

    assert proc.returncode == 0


JSON_ENV = {"CCPR_TEST_JSON_EVENT": "SessionStart"}


def test_json_mode_stalled_stdin_delivers_the_deadline_line_as_one_json_object():
    result = _run(JSON_ENV, stdin_pipe_open=True)

    obj = json.loads(result.stdout)
    assert result.returncode == 0
    assert f"deadline of {TEST_DEADLINE_SECONDS}s exceeded" in obj["systemMessage"]
    assert obj["hookSpecificOutput"] == {
        "hookEventName": "SessionStart",
        "additionalContext": obj["systemMessage"],
    }


def test_json_mode_hanging_build_delivers_the_deadline_line_as_one_json_object():
    result = _run({**JSON_ENV, "CCPR_TEST_BUILD_SLEEP_SECONDS": "60"})

    obj = json.loads(result.stdout)
    assert result.returncode == 0
    assert f"deadline of {TEST_DEADLINE_SECONDS}s exceeded" in obj["systemMessage"]


def test_json_mode_fast_payload_is_one_json_object_without_deadline_text():
    result = _run(JSON_ENV)

    obj = json.loads(result.stdout)
    assert result.returncode == 0
    assert obj["hookSpecificOutput"]["additionalContext"] == "fixture text"
    assert "systemMessage" not in obj


def test_json_mode_report_blocked_on_a_full_undrained_pipe_still_exits_within_deadline():
    # The JSON counterpart of the plain-text test above: one JSON document
    # larger than the pipe buffer, never read. Pins that the single JSON write
    # (with the watchdog's begin_write() before it) cannot keep the deadline
    # from ending the process on a real blocked pipe. That the watchdog adds no
    # second write is pinned in-process (tests/test_hook_deadline_inprocess.py);
    # on a full pipe a second write would be blocked too and stay invisible here.
    env = {**os.environ, **JSON_ENV}
    env["CCPR_TEST_DEADLINE_SECONDS"] = str(TEST_DEADLINE_SECONDS)
    env["CCPR_TEST_TEXT_BYTES"] = str(4 * 1024 * 1024)

    proc = subprocess.Popen(
        [sys.executable, str(DEADLINE_FIXTURE)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )
    try:
        proc.stdin.write('{"session_id": "abc"}')
        proc.stdin.close()
        proc.wait(timeout=SUBPROCESS_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        raise AssertionError(
            "JSON-mode context hook did not exit within the subprocess timeout -- the deadline "
            "watchdog failed to terminate a report() blocked on a full pipe"
        )

    assert proc.returncode == 0
