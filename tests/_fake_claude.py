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
  ["say", text]    print text to stdout
  ["say-err", text]  print text to stderr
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
  ["rule-commit"]      commit a new file .claude/rules/mine.md with a non-engine subject
  ["empty-branch"]     create branch item/<id> at the current commit, with no commits of its own
  ["tagged-unmerged-branch"]  tag item/<id> on the current commit, then create branch item/<id> with one empty commit of its own, unmerged
  ["memory"]           write an agent memory file (an uncommitted change under .claude/agent-memory/)
  ["memory-commit"]    commit an agent memory file
  ["dirty-settings"]   leave an uncommitted .claude/settings.json
  ["spawn-orphan", pidfile]  start a grandchild that ignores SIGTERM and write its pid
When the prompt names a sprint worktree ("The sprint worktree is <path>, the place where ..."), the steps that
merge or branch ("merge", "merge-delete", "empty-branch", "tagged-unmerged-branch") act there, as the step
file tells a session; the checkout steps ("checkout-*", "dirty*", "protected-commit", "memory*") act in the
working directory, the main checkout. This one merges in the working directory even with a sprint worktree named:
  ["merge-in-main-checkout"]   like "merge", but in the main checkout
These act in the sprint worktree:
  ["sprint-dirty"]             leave an uncommitted file
  ["sprint-memory"]            write an agent memory file (an uncommitted change under .claude/agent-memory/)
  ["sprint-checkout-other"]    leave the sprint worktree on a branch "other"
  ["sprint-protected-commit"]  commit a change to ccpr.config.yml with a non-engine subject
  ["sprint-engine-commit"]     commit a change under .ccpr-state/ with a `chore(ccpr):` subject
  ["sprint-merge-in-progress"] leave a merge in progress (MERGE_HEAD)
  ["sprint-vanish"]            remove the sprint worktree directory
It records every call (argv and cwd) in $FAKE_CLAUDE_LOG, one JSON line per call.
"""

import json
import os
import re
import shutil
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
                "path": os.environ.get("PATH", ""),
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


sprint_worktree_match = re.search(r"The sprint worktree is (.+?), the place where", prompt)
sprint_worktree = sprint_worktree_match.group(1) if sprint_worktree_match else None
integration = sprint_worktree or "."  # where an item is merged into the sprint branch
# The closing prompt names no sprint worktree; the sprint-* steps find it as the runner's worktrees directory
# (--add-dir) plus the run id, where `ccpr sprint start` puts it.
run_match = re.search(r"Sprint run (\S+),", prompt)
if sprint_worktree is None and run_match and "--add-dir" in argv:
    sprint_worktree = os.path.join(argv[argv.index("--add-dir") + 1], run_match.group(1))


def git(*args, repo="."):
    result = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        sys.exit(result.returncode)
    return result.stdout.strip()


def merge(delete, integration=integration):
    start = git("rev-parse", "--abbrev-ref", "HEAD", repo=integration)
    git("checkout", "-q", "-b", f"item/{key}", repo=integration)
    git("commit", "-q", "--allow-empty", "-m", "feat: work", repo=integration)
    git("checkout", "-q", start, repo=integration)
    git("merge", "-q", "--no-ff", "-m", f"feat: {key} title ({key})", f"item/{key}", repo=integration)
    if delete:
        git("branch", "-q", "-d", f"item/{key}", repo=integration)


def commit_file(repo, path, subject):
    os.makedirs(os.path.dirname(os.path.join(repo, path)) or repo, exist_ok=True)
    with open(os.path.join(repo, path), "a") as handle:
        handle.write("# sneaky\n")
    git("add", path, repo=repo)
    git("commit", "-q", "-m", subject, repo=repo)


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
    elif name == "merge-in-main-checkout":
        merge(False, integration=".")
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
    elif name == "rule-commit":
        os.makedirs(".claude/rules", exist_ok=True)
        with open(".claude/rules/mine.md", "w") as rule:
            rule.write("a rule\n")
        git("add", ".claude/rules/mine.md")
        git("commit", "-q", "-m", "docs: a rule")
    elif name == "empty-branch":
        git("branch", f"item/{key}", repo=integration)
    elif name == "tagged-unmerged-branch":
        start = git("rev-parse", "--abbrev-ref", "HEAD", repo=integration)
        git("tag", f"item/{key}", repo=integration)
        git("checkout", "-q", "-b", f"item/{key}", repo=integration)
        git("commit", "-q", "--allow-empty", "-m", "feat: work", repo=integration)
        git("checkout", "-q", start, repo=integration)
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
    elif name == "sprint-dirty":
        open(os.path.join(sprint_worktree, "stray.txt"), "w").write("x")
    elif name == "sprint-memory":
        os.makedirs(os.path.join(sprint_worktree, ".claude/agent-memory/dev"), exist_ok=True)
        open(os.path.join(sprint_worktree, ".claude/agent-memory/dev/MEMORY.md"), "a").write("learned something\n")
    elif name == "sprint-checkout-other":
        git("checkout", "-q", "-b", "other", repo=sprint_worktree)
    elif name == "sprint-protected-commit":
        commit_file(sprint_worktree, "ccpr.config.yml", "feat: sneaky")
    elif name == "sprint-engine-commit":
        commit_file(sprint_worktree, ".ccpr-state/sneaky.txt", "chore(ccpr): looks like the engine")
    elif name == "sprint-merge-in-progress":
        merge_head = git("rev-parse", "--git-path", "MERGE_HEAD", repo=sprint_worktree)
        open(os.path.join(sprint_worktree, merge_head), "w").write(
            git("rev-parse", "HEAD", repo=sprint_worktree) + "\n"
        )
    elif name == "sprint-vanish":
        shutil.rmtree(sprint_worktree)
    elif name == "say":
        print(step[1])
    elif name == "say-err":
        print(step[1], file=sys.stderr)
    elif name == "sleep":
        time.sleep(step[1])
    elif name == "exit":
        sys.exit(step[1])
