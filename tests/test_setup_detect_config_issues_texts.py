"""The setup `detect` step's step 4 (config problems stop the run before `ask`),
pinned claim by claim. The behaviour is pinned in test_commands_config_cmd.py.
"""

import re

import pytest

from ccpr.paths import data_root

DETECT = data_root() / "phases" / "setup" / "detect.md"


def _fold(text):
    return " ".join(text.split())


def _step(number):
    text = DETECT.read_text(encoding="utf-8")
    steps = re.split(r"\n(?=\d+\. )", text)
    found = [_fold(s) for s in steps if s.startswith(f"{number}. ")]
    assert len(found) == 1, f"step {number} must exist exactly once in detect.md"
    return found[0]


STEP_4_CLAIMS = [
    pytest.param("4. If `config_issues` is present,", id="applies-when-config-issues-present"),
    pytest.param("do not move on to `ask`:", id="do-not-move-on-to-ask"),
    pytest.param("name each issue to the human", id="name-each-issue"),
    pytest.param(
        "and ask whether they repair `ccpr.config.yml` or remove it for a first write.", id="ask-repair-or-remove"
    ),
    pytest.param("When they have done it, run `ccpr config detect --json` again", id="run-detect-again"),
    pytest.param("and redo steps 2 and 3 with its output;", id="redo-steps-2-and-3-with-the-rerun-output"),
    pytest.param("go on only when it reports no `config_issues`.", id="go-on-only-without-issues"),
]


@pytest.mark.parametrize("claim", STEP_4_CLAIMS)
def test_step_4_states(claim):
    assert claim in _step(4)


def test_step_4_holds_nothing_but_pinned_claims():
    rest = _step(4)
    for param in STEP_4_CLAIMS:
        rest = rest.replace(param.values[0], "")
    assert rest.strip() == ""


def test_step_4_comes_after_the_existing_config_step_and_the_summary_is_step_5():
    assert "`existing_config`" in _step(3)
    assert _step(5).startswith("5. Summarise the findings for the human")


def test_step_4_redoes_the_steps_that_note_the_findings_and_the_existing_config():
    assert _step(2).startswith("2. Note what it found")
    assert "`existing_config`" in _step(3)
    assert "reconfigure" in _step(3)
