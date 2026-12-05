"""Shared setup for the CLI tests of a recipe with `worktree: true` (not collected by pytest itself)."""

import json
import re
import shlex
import shutil
import subprocess
import sys

from _cli_engine_test_helpers import SHIPPED_DATA_ROOT, DEFAULT_CONFIG, ccpr_data_dir, git, make_project, run_ccpr

RECIPE = """\
---
id: {id}
version: 1
title: In a worktree
summary: A recipe whose run builds in its own worktree.
work_item:
  mode: none
{field}phases:
  - use: retro
---
# In a worktree
"""

DOD_RECIPE = """\
---
id: with-dod
version: 1
title: In a worktree, with a definition of done
summary: A recipe in a worktree whose definition of done runs the tests.
work_item:
  mode: optional
worktree: true
phases:
  - use: retro
dod:
  - type: command
    run: tests
---
# In a worktree, with a definition of done
"""

OUTCOME_RECIPE = """\
---
id: with-outcome
version: 1
title: In a worktree, ending by an outcome
summary: A recipe in a worktree whose triage phase can end the run.
work_item:
  mode: none
worktree: true
phases:
  - use: triage
    outcomes:
      bug: continue
      not_reproducible: "end:rejected"
      change_request: "handoff:plain"
  - use: retro
---
# In a worktree, ending by an outcome
"""

SETUP_OK = f'{sys.executable} -c \'open("setup-ran", "w").write("ok")\''
SETUP_FAILS = f"{sys.executable} -c 'import sys; print(\"setup-says-no\"); sys.exit(4)'"


def project(tmp_path, setup=SETUP_OK, tests="true"):
    config = DEFAULT_CONFIG.replace('tests: "true"', f"tests: {json.dumps(tests)}")
    config += f"  setup: {json.dumps(setup)}\n" if setup else ""
    root = make_project(tmp_path, config=config)
    recipes = ccpr_data_dir(root) / "recipes"
    (recipes / "with-dod.md").write_text(DOD_RECIPE, encoding="utf-8")
    (recipes / "with-outcome.md").write_text(OUTCOME_RECIPE, encoding="utf-8")
    (recipes / "in-worktree.md").write_text(RECIPE.format(id="in-worktree", field="worktree: true\n"), encoding="utf-8")
    (recipes / "plain.md").write_text(RECIPE.format(id="plain", field=""), encoding="utf-8")
    return root


def worktree_of(root, run_id):
    return root / ".ccpr-worktrees" / run_id


def branches(root):
    return git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()


def run_files(root):
    runs_dir = root / ".ccpr-state" / "runs"
    return sorted(p.name for p in runs_dir.iterdir()) if runs_dir.exists() else []


def start(root, recipe="in-worktree"):
    result = run_ccpr(root, "runs", "start", recipe, "--json")
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def commit_file(tree, name, text, message="add a file"):
    """Write `name` in `tree` (the main checkout or a worktree) and commit it there; returns the commit."""
    path = tree / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    git(tree, "add", "--", name)
    git(tree, "commit", "-q", "-m", message)
    return git(tree, "rev-parse", "HEAD").strip()


def land(root, *args):
    return run_ccpr(root, "runs", "land", *args)


def way_out_commands(text):
    """The commands a message puts in backticks, in order."""
    return re.findall(r"`([^`]+)`", text)


def run_named(text, fragment, **placeholders):
    """Run the first command in backticks in `text` (a message) that contains `fragment`, after replacing each
    `<name>` of `placeholders`, as written; returns the finished process.
    """
    command = next(c for c in way_out_commands(text) if fragment in c)
    for name, value in placeholders.items():
        command = command.replace(f"<{name}>", value)
    return subprocess.run(shlex.split(command), capture_output=True, text=True)


def reach_dod(root):
    """Start `with-dod`, finish its one phase and return its run id; the definition of done is due then."""
    run_id = start(root, "with-dod")["run"]
    assert run_ccpr(root, "step", "done", "write-retro").returncode == 0
    assert run_ccpr(root, "gate-manual", "--judge", "exit[0]=pass").returncode == 0
    return run_id


def commits(root, revision="HEAD"):
    """`[(subject, [parents])]` of `revision`, newest first."""
    lines = git(root, "log", "--format=%s%x09%P", revision).splitlines()
    return [(line.split("\t")[0], line.split("\t")[1].split()) for line in lines]


LANDING_RECIPE = """\
---
id: with-landing
version: 1
title: In a worktree, with the landing phase
summary: A recipe in a worktree that lands before its definition of done.
work_item:
  mode: none
worktree: true
phases:
  - use: prep
  - use: landing
dod:
  - type: command
    run: tests
---
# In a worktree, with the landing phase
"""


PREP_MANIFEST = """\
---
id: prep
title: Prep
tags: []
team: []
inputs: []
outputs: []
steps:
  - prepare
exit:
  - type: manual
    check: "prepared"
---
# Prep

A phase without a team, so nothing checks the main checkout while it runs.
"""

PREP_STEP = """\
---
id: prepare
agent: orchestrator
---
Prepare.
"""


def landing_project(tmp_path, **kwargs):
    """`project()` plus the shipped `landing` phase and the agents it names, and the recipe `with-landing`."""
    root = project(tmp_path, setup=None, **kwargs)
    data = ccpr_data_dir(root)
    shutil.copytree(SHIPPED_DATA_ROOT / "phases" / "landing", data / "phases" / "landing")
    for agent in ("senior-developer", "code-reviewer"):
        shutil.copy(SHIPPED_DATA_ROOT / "agents" / f"{agent}.md", data / "agents" / f"{agent}.md")
    (data / "recipes" / "with-landing.md").write_text(LANDING_RECIPE, encoding="utf-8")
    (data / "phases" / "prep").mkdir()
    (data / "phases" / "prep" / "manifest.md").write_text(PREP_MANIFEST, encoding="utf-8")
    (data / "phases" / "prep" / "prepare.md").write_text(PREP_STEP, encoding="utf-8")
    return root


def reach_landing(root, while_preparing=lambda run_id: None):
    """Start `with-landing` and finish its first phase, a phase without a team (`while_preparing(run_id)` runs
    in it, so it may change the main checkout); the `landing` phase is current. Returns the run id.
    """
    run_id = start(root, "with-landing")["run"]
    while_preparing(run_id)
    assert run_ccpr(root, "step", "done", "prepare").returncode == 0
    assert run_ccpr(root, "gate-manual", "--judge", "exit[0]=pass").returncode == 0
    return run_id


def push_with_upstream(root, run_id, remote="origin"):
    """Push `run/<run id>` of `root` to a new bare repository next to the project, with the upstream set (what a
    handover leaves); returns the bare repository's path."""
    bare = root.parent / "remote.git"
    git(root.parent, "init", "-q", "--bare", str(bare))
    git(root, "remote", "add", remote, str(bare))
    git(worktree_of(root, run_id), "push", "-q", "-u", remote, f"run/{run_id}")
    return bare


def remote_branches(bare):
    return git(bare, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()
