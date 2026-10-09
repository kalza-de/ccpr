"""The `ccpr` engine CLI subcommands ("escape hatch").

`ccpr.cli` is a thin dispatcher; each subcommand lives in its own module
exposing `run(argv, ccpr_root)`: parse `argv`, do the work, print, return an
exit code.

These modules only call the engine's already-legal transitions
(`ccpr.engine.flow`, `gate`, `runs.start`, `session`, `inbox`), never
`runs.update()` or another raw field setter. See
`tests/test_cli_engine_no_backdoor.py`.
"""
