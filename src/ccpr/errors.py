"""The common base of every error the engine raises on purpose.

Neutral module (imports nothing from ccpr) so `engine/`, `commands/` and
`hooks/` can all use it without cycles. `commands.context.failure_exit_code()` is
the one place that turns a failure into a message and an exit code; both `context.guarded` (command entry points) and
`cli.main` call it. A command catches a specific subclass only to return a
different exit code or to recover.
"""


class EngineError(Exception):
    """An expected engine failure, e.g. a missing run, an illegal transition,
    a git or tracker problem. The message is meant for the user.
    """
