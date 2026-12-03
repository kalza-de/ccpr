"""Reusable test template for guard hooks (`ccpr hook <name>`).

Every guard in `ccpr.hooknames.HOOK_KINDS` must have a test module that
runs `ccpr hook <name>` as a real subprocess (not its `decide()` function in
isolation) so exit codes and stderr/stdout are exercised exactly as
Claude Code would see them, covering three mandatory cases:

- **allowed** -- a payload the guard's rule explicitly allows.
- **forbidden** -- a payload the guard's rule explicitly blocks.
- **broken_input** -- invalid JSON, empty stdin, or a payload missing
  (or misusing) a required field.

`run_guard_case()` below is the shared subprocess runner. Each test
should assert a *positive* marker specific to the branch it exercises
(the guard's own reason text on stdout for "allowed", on stderr for
"forbidden"/"broken_input" -- see `ccpr.hooks.harness.run_guard()`),
not merely "the process didn't block"/"the process blocked".

Registration convention for the coverage meta-test
(tests/test_hook_guard_coverage.py): a guard's test module
(tests/hooks/test_<guard>.py) declares a module-level `GUARD_COVERAGE`
dict:

    GUARD_COVERAGE = {
        "hook": "<guard-name>",  # a guard name in HOOK_KINDS
        "cases": {"allowed", "forbidden", "broken_input"},
    }

The meta-test loads every tests/hooks/test_*.py module directly and
fails if any guard in `HOOK_KINDS` lacks a module declaring all
three mandatory cases for it.
"""

import os
import subprocess
import sys
from pathlib import Path

from _engine_test_helpers import init_repo

from ccpr.engine import runs
from ccpr.paths import data_root
from ccpr.resolver import resolve

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SRC_ROOT = REPO_ROOT / "src"

MANDATORY_CASES = frozenset({"allowed", "forbidden", "broken_input"})


def run_guard_case(hook_name, stdin_text, *, env=None):
    """Run `ccpr hook <hook_name>` as a subprocess with `stdin_text` on
    stdin. Returns the `subprocess.CompletedProcess`.

    `env`, if given, replaces the subprocess's environment (not merged
    with the caller's) -- a guard that reads an env var (e.g.
    `CLAUDE_PROJECT_DIR`) needs a test seam for "the var is unset" as
    well as "the var is set to X", and a merge could leak the test
    runner's own environment into either case. `PYTHONPATH` is always
    set on top, so the launched ccpr is this checkout's.
    """
    launched = dict(os.environ if env is None else env)
    launched["PYTHONPATH"] = str(SRC_ROOT)
    return subprocess.run(
        [sys.executable, "-m", "ccpr", "hook", hook_name],
        input=stdin_text,
        capture_output=True,
        text=True,
        env=launched,
    )


RECIPE_MD = """---
id: guard-test
version: 1
title: Guard Test
summary: fixture recipe for the team guard's hook tests.
work_item:
  mode: none
phases:
  - use: impl-phase
---
Fixture recipe.
"""

PHASE_MANIFEST_MD = """---
id: impl-phase
title: Impl Phase
tags: []
team:
  - debugger
  - senior-developer
gate_by: code-reviewer
inputs: []
outputs: []
steps: []
exit:
  - type: review
    by: qa-tester
    check: "exit review"
---
Fixture phase.
"""

DOD_RECIPE_MD = """---
id: guard-test-dod
version: 1
title: Guard Test Dod
summary: fixture recipe with a definition-of-done review criterion.
work_item:
  mode: none
phases:
  - use: impl-phase
dod:
  - type: review
    by: security-master
    check: "dod review"
---
Fixture recipe with a DoD judge.
"""


def write_fixture_recipes(project_root, *, include_dod=False):
    local = project_root / ".ccpr-custom"
    (local / "recipes").mkdir(parents=True, exist_ok=True)
    (local / "phases" / "impl-phase").mkdir(parents=True, exist_ok=True)

    (local / "recipes" / "guard-test.md").write_text(RECIPE_MD, encoding="utf-8")
    (local / "phases" / "impl-phase" / "manifest.md").write_text(PHASE_MANIFEST_MD, encoding="utf-8")
    if include_dod:
        (local / "recipes" / "guard-test-dod.md").write_text(DOD_RECIPE_MD, encoding="utf-8")


def new_project(tmp_path, name="project", *, include_dod=False):
    project = tmp_path / name
    init_repo(project)
    write_fixture_recipes(project, include_dod=include_dod)
    return project


def add_own_agents(project_root, *, in_team=(), unlisted=()):
    """Own agents in `.ccpr-custom/agents/`: all of `in_team` and `unlisted` as files, the
    `in_team` ones also in the fixture phase's team."""
    for name in (*in_team, *unlisted):
        agent = project_root / ".ccpr-custom" / "agents" / f"{name}.md"
        agent.parent.mkdir(parents=True, exist_ok=True)
        agent.write_text(f"---\nname: {name}\ndescription: Own agent.\n---\nOwn prompt.\n", encoding="utf-8")
    manifest = project_root / ".ccpr-custom" / "phases" / "impl-phase" / "manifest.md"
    text = manifest.read_text(encoding="utf-8")
    assert "  - senior-developer\n" in text
    listing = "".join(f"  - {name}\n" for name in in_team)
    manifest.write_text(text.replace("  - senior-developer\n", f"  - senior-developer\n{listing}"), encoding="utf-8")


def bare_project(tmp_path, name="project"):
    """A real git project with no fixture recipes -- for cases that
    never get as far as resolving one (no bound run, broken input,
    unsafe session id, ...).
    """
    project = tmp_path / name
    init_repo(project)
    return project


def start_run(project_root, recipe_id="guard-test", *, gate_passed=False):
    resolution = resolve(data_root(), project_root=project_root, config=None)
    assert resolution.errors == [], resolution.errors
    run_state = runs.start(resolution, recipe_id, project_root)
    if gate_passed:
        run_state = runs.update(project_root, run_state.run, "test", gate_passed=True)
    return run_state
