"""The SessionStart output stays under what Claude Code delivers inline.

Claude Code 2.1.334 persists a hook output above 10000 characters to a file
and shows the model only a 2 KB preview (measured in IC-431); the rest of the
orchestrator brief then never reaches it. The limits below leave the open runs,
the recipe list and the warnings 3500 characters of room.
"""

from _cli_engine_test_helpers import DEFAULT_CONFIG, init_repo

from ccpr.hooks import context
from ccpr.install.run import run_init
from ccpr.paths import data_root

SESSION_START_BUDGET = 9000
BRIEF_BUDGET = 6500


def test_the_real_session_start_context_fits_the_budget(tmp_path):
    project = init_repo(tmp_path / "project")
    (project / "ccpr.config.yml").write_text(DEFAULT_CONFIG, encoding="utf-8")
    assert run_init(data_root=data_root(), project=project, non_interactive=True).exit_code == 0
    payload = {"session_id": "sess-budget", "hook_event_name": "SessionStart", "source": "startup"}

    result = context.build_session_start_context(
        payload, data_root=data_root(), env={"CLAUDE_PROJECT_DIR": str(project)}
    )

    assert len(result.text) <= SESSION_START_BUDGET


def test_the_orchestrator_brief_fits_the_budget():
    brief = context.load_brief(data_root())

    assert len(brief) <= BRIEF_BUDGET
