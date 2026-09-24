"""Guard test: the engine CLI can only do what the engine API allows.

No command module may call `ccpr.engine.runs.update()` (the raw,
any-field run-state setter) or otherwise write run-state directly --
every state change must go through one of the engine's already-legal
transition functions (`ccpr.engine.flow.step_done()`/
`record_outcome()`/`gate_passed()`/`decide()`,
`ccpr.engine.gate.record_verdict()`/`decide_gate()`,
`ccpr.engine.runs.start()`, `ccpr.engine.session.bind()`/`unbind()`,
`ccpr.engine.inbox.ingest()`/`mark_seen()`/`set_status()`). This is a
static source scan, not a mock-based unit test, precisely because the
thing being guarded against is a *code path that could exist* -- a
mock only proves the paths a test happens to exercise stay clean.
"""

from pathlib import Path

from ccpr.cli import ENGINE_COMMANDS

COMMANDS_DIR = Path(__file__).resolve().parent.parent / "scripts" / "ccpr" / "commands"

# Anything that mutates run/inbox state without going through a named,
# already-legal engine transition.
FORBIDDEN_PATTERNS = (
    "runs.update(",
    "runs_mod.update(",
    "dataclasses.replace(run_state",
    "dataclasses.replace(run",
    "atomic.write_text(",
    "gitops.commit_only(",
    "gitops.commit_deletion(",
    "._write(",
    "._render(",
)


def test_documented_engine_subcommands_are_exactly_these():
    # A regression guard as much as a documentation check: adding a new
    # engine subcommand should be a deliberate, visible edit to this
    # set, not an accidental side effect of some other change.
    assert set(ENGINE_COMMANDS) == {"status", "next", "runs", "step", "outcome", "gate", "decide", "inbox"}


def test_no_command_module_writes_run_state_directly():
    offenders = []

    for path in sorted(COMMANDS_DIR.glob("*.py")):
        if path.name == "__init__.py":
            continue  # package docstring only, names the forbidden calls as documentation
        content = path.read_text(encoding="utf-8")
        for pattern in FORBIDDEN_PATTERNS:
            if pattern in content:
                offenders.append(f"{path.name}: contains {pattern!r}")

    assert not offenders, "Raw run-state setter usage found in the engine CLI:\n" + "\n".join(offenders)
