"""Guard test: the engine CLI can only do what the engine API allows.

No command module may call `ccpr.engine.runs.update()` (the raw,
any-field run-state setter) or otherwise write run-state directly --
every state change must go through one of the engine's already-legal
transition functions (`ccpr.engine.flow.step_done()`/
`record_outcome()`/`gate_passed()`/`decide()`,
`ccpr.engine.gate.record()`/`decide()`,
`ccpr.engine.runs.start()`/`abandon()` (human-only, see below), `ccpr.engine.session.bind()`,
`ccpr.engine.inbox.ingest()`/`mark_seen()`/`set_status()`). This is a
static source scan, not a mock-based unit test, precisely because the
thing being guarded against is a *code path that could exist* -- a
mock only proves the paths a test happens to exercise stay clean.

A plain substring/name scan like this one can still be evaded by an
import alias it doesn't happen to list (`import ccpr.atomic as
_x; _x.write_text(...)`) -- `tests/test_cli_engine_state_write_guard.py`
is the complement: a *runtime* check that patches `ccpr.atomic.write_atomic`
and inspects each call's actual caller. It only sees calls made through the
module attribute, not a name bound earlier with `from ..atomic import
write_atomic`, which is why `test_only_config_cmd_imports_the_atomic_writer`
below pins who may import the writer at all.
"""

import ast
import re
from pathlib import Path

from ccpr.cli import ENGINE_COMMANDS

COMMANDS_DIR = Path(__file__).resolve().parent.parent / "src" / "ccpr" / "commands"

# Anything that mutates run/inbox state without going through a named,
# already-legal engine transition.
FORBIDDEN_PATTERNS = (
    "runs.update(",
    "runs_mod.update(",
    "dataclasses.replace(run_state",
    "dataclasses.replace(run",
    "atomic.write_atomic(",
    "gitops.commit_only(",
    "._write(",
    "._render(",
)

# Generic filesystem-write primitives no command module should ever
# need at all (they only ever print/return data; every real state
# change goes through the engine) -- word-boundary regexes so a
# legitimate call like `runs_mod.list_open(...)` doesn't false-positive
# on a bare "open(" substring.
FORBIDDEN_REGEXES = (
    re.compile(r"\.write_text\("),
    re.compile(r"\.write_bytes\("),
    re.compile(r"\bos\.write\("),
    re.compile(r"\bos\.open\("),
    re.compile(r"(?<![\w.])open\("),
)


def test_documented_engine_subcommands_are_exactly_these():
    # A regression guard as much as a documentation check: adding a new
    # engine subcommand should be a deliberate, visible edit to this
    # set, not an accidental side effect of some other change.
    assert set(ENGINE_COMMANDS) == {
        "status",
        "next",
        "runs",
        "step",
        "outcome",
        "gate",
        "gate-manual",
        "decide",
        "inbox",
        "item",
        "milestone",
        "roadmap",
        "sprint",
        "cleanup",
    }


def test_no_command_module_writes_run_state_directly():
    offenders = []

    for path in sorted(COMMANDS_DIR.glob("*.py")):
        if path.name == "__init__.py":
            continue  # package docstring only, names the forbidden calls as documentation
        content = path.read_text(encoding="utf-8")
        for pattern in FORBIDDEN_PATTERNS:
            if pattern in content:
                offenders.append(f"{path.name}: contains {pattern!r}")
        for regex in FORBIDDEN_REGEXES:
            match = regex.search(content)
            if match:
                offenders.append(f"{path.name}: contains {match.group(0)!r}")

    assert not offenders, "Raw run-state setter usage found in the engine CLI:\n" + "\n".join(offenders)


# `config write` writes the project's `ccpr.config.yml`, which is configuration,
# not run state, so it is the one command module that may use the atomic writer.
MAY_IMPORT_ATOMIC = {"config_cmd.py"}


def _imports_atomic(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[-1] == "atomic" or any(alias.name == "atomic" for alias in node.names):
                return True
        elif isinstance(node, ast.Import):
            if any(alias.name.split(".")[-1] == "atomic" for alias in node.names):
                return True
    return False


def test_only_config_cmd_imports_the_atomic_writer():
    importers = {
        path.name for path in COMMANDS_DIR.glob("*.py") if _imports_atomic(ast.parse(path.read_text(encoding="utf-8")))
    }

    assert importers == MAY_IMPORT_ATOMIC


def test_the_atomic_import_check_sees_every_spelling():
    for snippet in (
        "from ..atomic import write_atomic",
        "from .. import atomic",
        "from .. import atomic as a",
        "import ccpr.atomic",
        "def f():\n    from ccpr.atomic import write_atomic\n",
    ):
        assert _imports_atomic(ast.parse(snippet)), snippet
    assert not _imports_atomic(ast.parse("from ..engine import runs\nimport os"))


def test_runs_abandon_is_the_only_way_to_end_a_run_outside_the_gate_and_stays_in_runs_cmd():
    # `abandon` ends a run without completing it and deletes a run file that no
    # longer loads, but takes no field value from the caller: it is no raw state
    # setter. It is reachable from one command only (human-only in the hook).
    callers = sorted(
        path.name for path in COMMANDS_DIR.glob("*.py") if "runs_mod.abandon(" in path.read_text(encoding="utf-8")
    )

    assert callers == ["runs_cmd.py"]
