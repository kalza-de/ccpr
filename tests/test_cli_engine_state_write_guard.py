"""Runtime guard, complementing `tests/test_cli_engine_no_backdoor.py`'s
static source scan: every actual write to run/session/inbox state
during a full drive of the engine CLI must originate from *inside*
`ccpr.engine`, never directly from a `ccpr.commands` module.

A source-text scan for `"atomic.write_atomic("` etc. can be evaded by an
import alias a static pattern list doesn't happen to list (`import
ccpr.atomic as A; A.write_atomic(...)`); this instead patches the module
attribute `ccpr.atomic.write_atomic()` and inspects each call's actual
immediate caller module at runtime, so it is not fooled by how a call through
the module was spelled.

Its blind spot is a name bound before the patch: `from ..atomic import
write_atomic` in a command module (`config_cmd` does this legitimately) keeps
the original function and is invisible here. `tests/test_cli_engine_no_backdoor.py`
closes that gap statically by pinning which command modules import `ccpr.atomic`.

Driven in-process (not via subprocess, unlike the other CLI tests)
specifically so the monkeypatch is visible to the code under test.
"""

import inspect

from ccpr.commands import gate_cmd, inbox_cmd, runs_cmd, steps_cmd
from ccpr import atomic as atomic_mod

from _cli_engine_test_helpers import ccpr_copy_root, make_project, use_copy_data


def test_every_state_write_originates_inside_ccpr_engine(tmp_path, monkeypatch):
    project_root = make_project(tmp_path)
    monkeypatch.chdir(project_root)
    ccpr_root = ccpr_copy_root(project_root)
    use_copy_data(monkeypatch, project_root)
    monkeypatch.setenv("CCPR_SESSION_ID", "guard-test-session")

    caller_modules = []

    def spying_on(writer):
        def spy(*args, **kwargs):
            # index 0 is this spy frame itself, index 1 is the writer's actual
            # immediate caller -- the frame we care about. Writes `atomic`
            # makes for itself (create_exclusive -> write_atomic) are seen
            # through the outer writer's own spy.
            caller = inspect.stack()[1].frame.f_globals.get("__name__", "")
            if caller != atomic_mod.__name__:
                caller_modules.append(caller)
            return writer(*args, **kwargs)

        return spy

    monkeypatch.setattr(atomic_mod, "write_atomic", spying_on(atomic_mod.write_atomic))
    monkeypatch.setattr(atomic_mod, "create_exclusive", spying_on(atomic_mod.create_exclusive))

    # Drive a representative slice of every write-producing subcommand:
    # runs start (+ session bind), step done, outcome, gate --judge,
    # and inbox ingest/mark-seen.
    (project_root / ".ccpr-state" / "inbox" / "incoming").mkdir(parents=True, exist_ok=True)
    (project_root / ".ccpr-state" / "inbox" / "incoming" / "finding.md").write_text(
        "---\n"
        'timestamp: "2026-01-01T00:00:00+00:00"\n'
        "source:\n  agent: dev\n"
        "kind: bug\nseverity: low\nlocation: some/file.py:1\n"
        "summary: guard test finding\n"
        "---\nDetails.\n",
        encoding="utf-8",
    )

    assert runs_cmd.run(["start", "bugfix"], ccpr_root) == 0
    assert steps_cmd.run_step(["done", "investigate"], ccpr_root) == 0
    assert steps_cmd.run_outcome(["bug"], ccpr_root) == 0
    assert gate_cmd.run_manual(["--judge", "exit[0]=pass"], ccpr_root) == 0
    assert inbox_cmd.run(["ingest"], ccpr_root) == 0
    assert inbox_cmd.run(["mark-seen"], ccpr_root) == 0

    assert caller_modules, "expected at least one atomic write during this drive"
    offenders = sorted({m for m in caller_modules if not m.startswith("ccpr.engine")})
    assert not offenders, f"state write(s) originated outside ccpr.engine: {offenders}"
