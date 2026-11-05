"""A deadline that expires while the report write is blocked on a full stdout pipe ends the
process by `os._exit(0)`; the watchdog adds no line, but the JSON object the report had
begun to write stays cut off.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from _cli_engine_test_helpers import ccpr_env

REPO_ROOT = Path(__file__).resolve().parent.parent

_HOOK = """
import io, sys
from ccpr.hooks.context_harness import ContextResult, run_context_hook

sys.exit(run_context_hook(
    lambda payload: ContextResult(text="x" * 2_000_000),
    name="probe",
    stdin=io.StringIO("{}"),
    json_event="SessionStart",
    deadline_seconds=0.5,
))
"""


def test_a_deadline_during_a_blocked_report_write_leaves_a_truncated_json_object_and_exit_0():
    process = subprocess.Popen(
        [sys.executable, "-c", _HOOK], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=ccpr_env(REPO_ROOT / "src")
    )

    exit_code = process.wait(timeout=60)
    output = process.stdout.read().decode("utf-8")
    process.stdout.close()
    process.stderr.close()

    assert exit_code == 0
    assert output.startswith('{"hookSpecificOutput"')
    assert "deadline" not in output
    assert not output.endswith("}\n")
    with pytest.raises(json.JSONDecodeError):
        json.loads(output)
