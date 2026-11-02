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
  ["merge"]            create branch item/<id> with one empty commit and merge it (--no-ff, "(<id>)" in the subject)
  ["merge-delete"]     like "merge", then delete the branch
  ["set-done"]         `ccpr item set <id> --state done` (done without any build flow)
  ["wont-do"]          `ccpr item set <id> --state wont-do`
  ["leave-sprint"]     `ccpr item set <id> --clear-sprint`
  ["checkout-item"]    leave the main checkout on branch item/<id>
  ["checkout-other"]   leave the main checkout on a branch "other"
  ["dirty"]            leave an uncommitted file
  ["protected-commit"] commit a change to ccpr.config.yml with a non-engine subject
  ["empty-branch"]     create branch item/<id> at the current commit, with no commits of its own
  ["tagged-unmerged-branch"]  tag item/<id> on the current commit, then create branch item/<id> with a commit of its own
  ["tagged-unmerged-branch"]  tag item/<id> on the current commit, then create branch item/<id> with one empty commit of its own, unmerged
  ["memory"]           write an agent memory file (an uncommitted change under .claude/agent-memory/)
  ["memory-commit"]    commit an agent memory file
  ["dirty-settings"]   leave an uncommitted .claude/settings.json
  ["spawn-orphan", pidfile]  start a grandchild that ignores SIGTERM and write its pid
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
    log.write(
        json.dumps(
            {
                "argv": argv,
                "cwd": os.getcwd(),
                "stdin": sys.stdin.read(),
            }
        )
        + "\n"
    )

scenario = json.loads(os.environ.get("FAKE_CLAUDE_SCENARIO", "{}"))
match = re.search(r"exactly one item: (\S+)\.", prompt)
key = match.group(1) if match else "final"
ccpr_src = os.path.join(os.path.dirname(os.getcwd()), "ccpr", "src")


def ccpr_run(*args):
    result = subprocess.run(
        [sys.executable, "-m", "ccpr", *args],
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": ccpr_src},
    )
    sys.stdout.write(result.stdout)
    sys.stderr.write(result.stderr)
    if result.returncode != 0:
        sys.exit(result.returncode)


def git(*args):
    result = subprocess.run(["git", *args], capture_output=True, text=True)
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        sys.exit(result.returncode)
    return result.stdout.strip()


def merge(delete):
    start = git("rev-parse", "--abbrev-ref", "HEAD")
    git("checkout", "-q", "-b", f"item/{key}")
    git("commit", "-q", "--allow-empty", "-m", "feat: work")
    git("checkout", "-q", start)
    git("merge", "-q", "--no-ff", "-m", f"feat: {key} title ({key})", f"item/{key}")
    if delete:
        git("branch", "-q", "-d", f"item/{key}")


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
    elif name == "merge":
        merge(False)
    elif name == "merge-delete":
        merge(True)
    elif name == "set-done":
        ccpr_run("item", "set", key, "--state", "done")
    elif name == "wont-do":
        ccpr_run("item", "set", key, "--state", "wont-do")
    elif name == "leave-sprint":
        ccpr_run("item", "set", key, "--clear-sprint")
    elif name == "checkout-item":
        git("checkout", "-q", "-b", f"item/{key}")
    elif name == "checkout-other":
        git("checkout", "-q", "-b", "other")
    elif name == "dirty":
        open("stray.txt", "w").write("x")
    elif name == "protected-commit":
        with open("ccpr.config.yml", "a") as config:
            config.write("# sneaky\n")
        git("add", "ccpr.config.yml")
        git("commit", "-q", "-m", "feat: sneaky")
    elif name == "empty-branch":
        git("branch", f"item/{key}")
    elif name == "tagged-unmerged-branch":
        start = git("rev-parse", "--abbrev-ref", "HEAD")
        git("tag", f"item/{key}")
        git("checkout", "-q", "-b", f"item/{key}")
        git("commit", "-q", "--allow-empty", "-m", "feat: work")
        git("checkout", "-q", start)
    elif name in ("memory", "memory-commit"):
        os.makedirs(".claude/agent-memory/dev", exist_ok=True)
        with open(".claude/agent-memory/dev/MEMORY.md", "a") as memory:
            memory.write("learned something\n")
        if name == "memory-commit":
            git("add", ".claude/agent-memory/dev/MEMORY.md")
            git("commit", "-q", "-m", "docs: agent memory")
    elif name == "dirty-settings":
        os.makedirs(".claude", exist_ok=True)
        open(".claude/settings.json", "w").write("{}")
    elif name == "spawn-orphan":
        code = (
            "import signal, time, os; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
            f"open({step[1]!r}, 'w').write(str(os.getpid())); time.sleep(60)"
        )
        subprocess.Popen([sys.executable, "-c", code])
        time.sleep(0.5)
    elif name == "sleep":
        time.sleep(step[1])
    elif name == "exit":
        sys.exit(step[1])
