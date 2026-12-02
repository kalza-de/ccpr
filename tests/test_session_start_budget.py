"""The SessionStart output stays under what Claude Code delivers inline.

Claude Code 2.1.334 persists a hook output above 10000 characters to a file
and shows the model only a 2 KB preview (measured in IC-431); the rest of the
orchestrator brief then never reaches it. The limits below leave the open runs,
the recipe list and the warnings 3500 characters of room.
"""

from _cli_engine_test_helpers import DEFAULT_CONFIG, init_repo

from ccpr.hooks import context
from ccpr.install.run import run_init
from ccpr.install.self_test import self_test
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


def _long_project(tmp_path):
    return init_repo(tmp_path / ("nested-directory-" * 6) / "project")


def _session_start_text(project):
    payload = {"session_id": "sess-budget", "hook_event_name": "SessionStart", "source": "startup"}
    return context.build_session_start_context(
        payload, data_root=data_root(), env={"CLAUDE_PROJECT_DIR": str(project)}
    ).text


def _assert_fits_and_keeps_the_brief(text):
    assert len(text) <= SESSION_START_BUDGET
    assert context.load_brief(data_root()) in text
    assert "ccpr init" in text
    assert "ccpr self-test" not in text


def test_session_start_context_with_all_agent_copies_missing_fits_the_budget(tmp_path):
    project = _long_project(tmp_path)
    (project / "ccpr.config.yml").write_text(DEFAULT_CONFIG, encoding="utf-8")

    results = self_test(project, data_root(), quick=True)
    text = _session_start_text(project)

    assert len([r for r in results if r.status == "fail" and r.id.startswith("agent-copy:")]) >= 15
    _assert_fits_and_keeps_the_brief(text)


def test_session_start_context_with_stale_agent_copies_fits_the_budget(tmp_path):
    project = _long_project(tmp_path)
    (project / "ccpr.config.yml").write_text(DEFAULT_CONFIG, encoding="utf-8")
    assert run_init(data_root=data_root(), project=project, non_interactive=True).exit_code == 0
    for agent_file in (project / ".claude" / "agents").glob("*.md"):
        with agent_file.open("a", encoding="utf-8") as handle:
            handle.write("\nlocal edit\n")

    results = self_test(project, data_root(), quick=True)
    text = _session_start_text(project)

    assert len([r for r in results if r.status == "fail" and r.id.startswith("agent-copy:")]) >= 15
    _assert_fits_and_keeps_the_brief(text)


def test_session_start_context_with_many_invalid_inbox_entries_fits_the_budget(tmp_path):
    project = _long_project(tmp_path)
    (project / "ccpr.config.yml").write_text(DEFAULT_CONFIG, encoding="utf-8")
    assert run_init(data_root=data_root(), project=project, non_interactive=True).exit_code == 0
    entries = project / ".ccpr-state" / "inbox" / "entries"
    entries.mkdir(parents=True, exist_ok=True)
    for number in range(60):
        (entries / f"{number:016x}.md").write_text("", encoding="utf-8")

    text = _session_start_text(project)

    assert "inbox invalid entry:" in text
    assert len(text) <= SESSION_START_BUDGET
    assert context.load_brief(data_root()) in text
