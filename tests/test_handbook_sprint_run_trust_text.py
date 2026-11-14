"""The handbook paragraph on the trust precondition of `sprint run` (docs/handbook/ending-a-run.md section 4).
The behaviour is pinned in test_cli_sprint_run.py.
"""

from pathlib import Path

PAGE = Path(__file__).resolve().parent.parent / "docs" / "handbook" / "ending-a-run.md"
SENTENCES = (
    "Before the first session the runner reads `~/.claude.json` (never writes it).",
    "If Claude Code has not trusted the project, the sessions ignore the project's allow rules in "
    "`.claude/settings.json`, and the runner prints a warning naming the project root and goes on; "
    "start Claude Code once interactively in the project and accept the trust dialog.",
    "If the file cannot be read or has an unknown format, the runner prints a notice that the trust could not be "
    "checked and goes on.",
)


def _section_4():
    text = " ".join(PAGE.read_text(encoding="utf-8").split())
    start = text.index("## 4. The sprint runner")
    return text[start : text.index("### 4.1 Situations")]


def test_section_4_names_the_trust_precondition_the_warning_and_the_notice():
    section = _section_4()

    for sentence in SENTENCES:
        assert sentence in section
