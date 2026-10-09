"""How the status views print a phase's team.

Neutral top-level module: both `commands/` and `hooks/` print the team and
may not import each other. The core pack itself (`ccpr.hooks.team.CORE_PACK`)
is not listed here -- only its existence is shown.
"""


def format_team(phase_team):
    """The phase's own agents, then a marker for the core pack the team guard
    always allows on top of them."""
    return f"{', '.join(phase_team) or '(none)'} + core pack"
