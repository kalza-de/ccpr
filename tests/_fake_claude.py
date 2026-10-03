#!/usr/bin/env python3
"""A stand-in for the `claude` binary in the sprint runner tests (CCPR_CLAUDE_BIN).

Called like `claude -p --permission-mode acceptEdits --add-dir <dir> --session-id <id> <prompt>`.
What it does comes from the FAKE_CLAUDE_SCENARIO env var, a JSON object
`{"<item id>": <action>, "final": <action>}`; an item without an entry does nothing.
An action is a list of steps:
  ["accept"]       run the real `ccpr item accept` (the item must be resolved first: see "resolve")
  ["resolve"]      run `ccpr item set <id> --state in-progress`, then `ccpr item resolve <id>`
  ["ask", "text"]  run `ccpr item ask <id> text`
  ["step-done"]    run `ccpr step done build`
  ["sleep", secs]  sleep
  ["exit", code]   exit with code
It records every call (argv and cwd) in $FAKE_CLAUDE_LOG, one JSON line per call.
"""

import json
import os
import re
import subprocess
import sys
import time

argv = sys.argv[1:]
prompt = argv[-1]
with open(os.environ["FAKE_CLAUDE_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps({"argv": argv, "cwd": os.getcwd()}) + "\n")

scenario = json.loads(os.environ.get("FAKE_CLAUDE_SCENARIO", "{}"))
match = re.search(r"exactly one item: (\S+)\.", prompt)
key = match.group(1) if match else "final"
ccpr = os.path.join(os.getcwd(), ".ccpr", "bin", "ccpr")


def ccpr_run(*args):
    result = subprocess.run([sys.executable, ccpr, *args], capture_output=True, text=True)
    sys.stdout.write(result.stdout)
    sys.stderr.write(result.stderr)
    if result.returncode != 0:
        sys.exit(result.returncode)


for step in scenario.get(key, []):
    name = step[0]
    if name == "resolve":
        ccpr_run("item", "set", key, "--state", "in-progress")
        ccpr_run("item", "resolve", key)
    elif name == "accept":
        ccpr_run("item", "accept", key)
    elif name == "ask":
        ccpr_run("item", "ask", key, step[1])
    elif name == "step-done":
        ccpr_run("step", "done", "build")
    elif name == "sleep":
        time.sleep(step[1])
    elif name == "exit":
        sys.exit(step[1])
