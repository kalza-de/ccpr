"""Tests for `ccpr.commands.render` -- currently just
`criterion_line()`'s terminal-safety behaviour (IC-58 pentest
MEDIUM-002); every other `render` function is exercised indirectly
through the CLI command tests that call it.
"""

from ccpr.commands import render
from ccpr.engine.gate import CriterionResult


def test_criterion_line_neutralises_a_hostile_detail():
    # `detail` can carry a work item's title verbatim (see
    # ccpr.engine.gate._format_workitems(), used by several
    # `workitems` criterion checks) -- a hostile title must not reach
    # the terminal unescaped via this, the one place `detail` is
    # printed in human-readable mode (`--json` goes through
    # dataclasses.asdict() instead, never through this function).
    criterion = CriterionResult(
        id="workitems[0]",
        type="workitems",
        status="fail",
        detail="open child items: wi-a1b2c3 (Fix login\x1b]0;pwned\x07 bug)",
    )

    line = render.criterion_line(criterion)

    assert "\x1b" not in line
    assert "\x07" not in line
    assert "\\x1b" in line
