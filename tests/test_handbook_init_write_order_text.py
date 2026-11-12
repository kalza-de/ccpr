"""What `ccpr init` has written when it stops, and what the handbook says about it."""

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

from ccpr import saferead
from ccpr.install import projectfiles
from ccpr.install.run import run_init
from ccpr.paths import data_root

from _cli_engine_test_helpers import ccpr_argv, ccpr_env, git

REPO_ROOT = Path(__file__).resolve().parent.parent
COMMANDS = REPO_ROOT / "docs" / "handbook" / "commands.md"
CCPR_ENV = ccpr_env(REPO_ROOT / "src")


def _init_section():
    text = COMMANDS.read_text(encoding="utf-8")
    start = text.index("### `ccpr init`")
    end = text.index("### `ccpr check`", start)
    return " ".join(text[start:end].split())


def _run_init(project):
    return subprocess.run(
        ccpr_argv("init", "--project", str(project), "--non-interactive"),
        capture_output=True,
        text=True,
        env=CCPR_ENV,
    )


def _repo(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    git(project, "init", "-q")
    return project


def _copied_agents(project):
    return {p.name for p in (project / ".claude" / "agents").glob("*.md")}


def _shipped_agents():
    return {p.name for p in (data_root() / "agents").glob("*.md")}


def _state_commit_subjects(project):
    return git(project, "log", "--format=%s").splitlines()


def test_the_handbook_says_a_legacy_finding_stops_init_before_step_3():
    assert (
        "Any finding stops `init` with exit `1` before step 3, so nothing is created in the project" in _init_section()
    )


def test_the_handbook_step_2_points_to_the_config_check_after_the_list():
    section = _init_section()
    step_2 = section[section.index(" 2. Detects entries") : section.index(" 3. Creates")]

    assert "Then an existing `ccpr.config.yml` is checked; see the paragraph after this list." in step_2


def test_the_handbook_says_only_a_git_init_of_step_1_can_precede_a_legacy_finding():
    assert "(a `git init` from step 1 is the only possible exception)" in _init_section()


def test_a_legacy_finding_after_an_accepted_git_init_leaves_nothing_but_the_git_directory(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (project / ".gitmodules").write_text('[submodule ".ccpr"]\n\tpath = .ccpr\n\turl = u\n', encoding="utf-8")

    outcome = run_init(
        data_root=data_root(), project=project, non_interactive=False, input_fn=lambda _p: "y", stdin_isatty=True
    )

    assert outcome.exit_code == 1
    assert sorted(p.name for p in project.iterdir()) == [".git", ".gitmodules"]


def _config_paragraph():
    section = _init_section()
    start = section.index("An existing `ccpr.config.yml`")
    return section[start : section.index("`init` rolls nothing back", start)]


def test_the_handbook_says_an_invalid_config_stops_init_with_exit_1():
    assert "stops `init` with exit `1`" in _config_paragraph()


def test_the_handbook_names_the_config_states_that_stop_init():
    assert (
        "that is not a valid config (not a regular file, unreadable, invalid YAML, a schema issue)"
        in _config_paragraph()
    )


def test_the_handbook_says_an_invalid_config_stops_init_before_step_3():
    assert "stops `init` with exit `1` before step 3" in _config_paragraph()


def test_the_handbook_says_an_invalid_config_leaves_nothing_created():
    assert "so nothing is created in the project" in _config_paragraph()


def test_the_handbook_says_only_a_git_init_of_step_1_can_precede_a_config_refusal():
    assert "(a `git init` from step 1 is the only possible exception)" in _config_paragraph()


def test_the_handbook_says_an_absent_config_is_fine():
    assert "An absent config is fine." in _config_paragraph()


def test_a_config_refusal_after_an_accepted_git_init_leaves_nothing_but_the_git_directory(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "ccpr.config.yml").mkdir()

    outcome = run_init(
        data_root=data_root(), project=project, non_interactive=False, input_fn=lambda _p: "y", stdin_isatty=True
    )

    assert outcome.exit_code == 1
    assert sorted(p.name for p in project.iterdir()) == [".git", "ccpr.config.yml"]


def test_the_handbook_says_init_rolls_nothing_back():
    assert "`init` rolls nothing back" in _init_section()


def test_the_handbook_says_a_failure_after_step_2_leaves_what_the_steps_before_it_wrote():
    assert "a failure after step 2 leaves what the steps before it wrote" in _init_section()


def test_the_handbook_says_a_failed_commit_in_step_3_leaves_the_created_directories():
    assert "a failed commit in step 3 leaves the created directories" in _init_section()


def test_the_handbook_says_an_unreadable_gitignore_in_step_4_leaves_step_3():
    assert "an unreadable `.gitignore` in step 4 leaves what step 3 wrote," in _init_section()


def test_the_handbook_says_an_unreadable_gitattributes_leaves_step_3_plus_the_replaced_gitignore_lines():
    assert (
        "and an unreadable `.gitattributes` leaves that plus the `.gitignore` lines already replaced,"
        in _init_section()
    )


def test_the_handbook_says_init_names_the_replaced_gitignore_lines_on_that_failure():
    assert "lines already replaced, which `init` names;" in _init_section()


def test_the_handbook_says_a_step_5_conflict_leaves_the_agent_copies_that_did_not_conflict():
    assert "a conflict in step 5 leaves the agent copies that did not conflict" in _init_section()


def test_a_failing_commit_in_step_3_leaves_the_created_directories(tmp_path):
    project = _repo(tmp_path)
    hook = project / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)

    result = _run_init(project)

    assert result.returncode == 1, result.stderr
    assert "could not commit the state directories" in result.stderr
    assert (project / ".ccpr-state" / "runs").is_dir()
    assert (project / ".ccpr-state" / "inbox" / "incoming").is_dir()
    assert not (project / ".gitattributes").exists()
    assert not (project / ".claude").exists()


def test_an_unreadable_gitignore_in_step_4_leaves_step_3(tmp_path):
    project = _repo(tmp_path)
    (project / "elsewhere").write_text(".claude\n", encoding="utf-8")
    (project / ".gitignore").symlink_to(project / "elsewhere")

    result = _run_init(project)

    assert result.returncode == 1, result.stderr
    assert "cannot read a project file" in result.stderr
    assert "chore(ccpr): init state directories" in _state_commit_subjects(project)
    assert not (project / ".gitattributes").exists()
    assert not (project / ".claude").exists()


def test_an_agent_conflict_in_step_5_leaves_steps_3_and_4_and_the_other_agent_copies(tmp_path):
    project = _repo(tmp_path)
    conflicting = sorted(_shipped_agents())[0]
    (project / ".claude" / "agents").mkdir(parents=True)
    (project / ".claude" / "agents" / conflicting).write_text("project-authored\n", encoding="utf-8")

    result = _run_init(project)

    assert result.returncode == 1, result.stderr
    assert "chore(ccpr): init state directories" in _state_commit_subjects(project)
    assert "merge=union" in (project / ".gitattributes").read_text(encoding="utf-8")
    assert _copied_agents(project) == _shipped_agents()
    assert (project / ".claude" / "agents" / conflicting).read_text(encoding="utf-8") == "project-authored\n"
    assert not (project / ".claude" / "settings.json").exists()


def test_an_unusable_settings_file_in_step_6_leaves_steps_3_to_5(tmp_path):
    project = _repo(tmp_path)
    (project / ".claude").mkdir()
    (project / ".claude" / "settings.json").write_text("[]", encoding="utf-8")

    result = _run_init(project)

    assert result.returncode == 1, result.stderr
    assert "chore(ccpr): init state directories" in _state_commit_subjects(project)
    assert "merge=union" in (project / ".gitattributes").read_text(encoding="utf-8")
    assert _copied_agents(project) == _shipped_agents()
    assert (project / ".claude" / "settings.json").read_text(encoding="utf-8") == "[]"


def test_a_failing_self_test_in_step_7_leaves_steps_3_to_6(tmp_path):
    project = _repo(tmp_path)
    (project / "ccpr.config.yml").write_text(
        "version: 1\nwork_items:\n  provider: files\ncompanion_level: phase\n", encoding="utf-8"
    )
    (project / ".ccpr-state").mkdir()
    (project / ".ccpr-state" / "workitems").symlink_to(tmp_path)

    result = _run_init(project)

    assert result.returncode == 1, result.stderr
    assert "workitems" in result.stderr
    assert "chore(ccpr): init state directories" in _state_commit_subjects(project)
    assert "merge=union" in (project / ".gitattributes").read_text(encoding="utf-8")
    assert _copied_agents(project) == _shipped_agents()
    assert "hooks" in json.loads((project / ".claude" / "settings.json").read_text(encoding="utf-8"))


def test_the_init_section_names_the_numbered_steps_it_refers_to():
    section = _init_section()

    assert re.search(r"\b5\. Copies `agents/\*\.md`", section)
    assert re.search(r"\b6\. Merges ccpr's hook registrations", section)
    assert re.search(r"\b7\. Adds the worktrees directory", section)
    assert re.search(r"\b8\. Runs a self-test", section)


def _step_4():
    section = _init_section()
    return section[section.index(" 4. ") : section.index(" 5. ")]


def test_the_handbook_step_4_says_the_union_merge_line_gets_the_files_own_line_ending():
    assert "The line gets the file's own line ending," in _step_4()


def test_the_handbook_step_4_says_the_line_counts_as_there_only_as_git_reads_it():
    assert "and it counts as already there only as git reads it:" in _step_4()


def test_the_handbook_step_4_says_spaces_and_tabs_at_either_end_are_ignored():
    assert "spaces and tabs at either end are ignored," in _step_4()


def test_the_handbook_step_4_says_nothing_else_is_ignored():
    assert "at either end are ignored, nothing else." in _step_4()


def test_the_handbook_step_4_says_a_file_without_any_line_ending_gets_a_line_feed():
    assert "A file without any line ending gets `\\n`," in _step_4()


def test_the_handbook_step_4_says_a_lone_carriage_return_is_never_a_line_ending():
    assert "and a lone `\\r` is never taken as a line ending." in _step_4()


REPLACED_LINE = "gitignore: replaced the blanket ignore .claude by .claude/settings.local.json"


def _run_init_json(project):
    return subprocess.run(
        ccpr_argv("init", "--project", str(project), "--non-interactive", "--json"),
        capture_output=True,
        text=True,
        env=CCPR_ENV,
    )


def _skip_if_modes_are_not_enforced(tmp_path):
    probe = tmp_path / "probe"
    probe.write_text("x", encoding="utf-8")
    probe.chmod(0)
    try:
        readable = os.access(probe, os.R_OK)
    finally:
        probe.chmod(0o644)
    if readable:
        pytest.skip("file modes are not enforced (running as root)")


def _repo_with_blanket_ignore_and_unreadable_gitattributes(tmp_path):
    project = _repo(tmp_path)
    (project / ".gitignore").write_text(".claude\n", encoding="utf-8")
    (project / ".gitattributes").write_text("* text=auto\n", encoding="utf-8")
    (project / ".gitattributes").chmod(0)
    return project


def test_an_unreadable_gitattributes_in_step_4_still_reports_the_replaced_gitignore_lines(tmp_path):
    _skip_if_modes_are_not_enforced(tmp_path)
    project = _repo_with_blanket_ignore_and_unreadable_gitattributes(tmp_path)
    try:
        result = _run_init(project)
    finally:
        (project / ".gitattributes").chmod(0o644)

    assert result.returncode == 1, result.stderr
    assert REPLACED_LINE in result.stdout.splitlines()
    assert "cannot read a project file" in result.stderr
    assert (project / ".gitignore").read_text(encoding="utf-8") == ".claude/settings.local.json\n"


def test_an_unreadable_gitattributes_in_step_4_names_the_replaced_lines_in_json_messages(tmp_path):
    _skip_if_modes_are_not_enforced(tmp_path)
    project = _repo_with_blanket_ignore_and_unreadable_gitattributes(tmp_path)
    try:
        result = _run_init_json(project)
    finally:
        (project / ".gitattributes").chmod(0o644)

    assert result.returncode == 1, result.stderr
    assert REPLACED_LINE in json.loads(result.stdout)["messages"]


def test_an_unreadable_gitignore_in_step_4_reports_no_replaced_line(tmp_path):
    _skip_if_modes_are_not_enforced(tmp_path)
    project = _repo(tmp_path)
    (project / ".gitignore").write_text(".claude\n", encoding="utf-8")
    (project / ".gitignore").chmod(0)
    try:
        result = _run_init(project)
    finally:
        (project / ".gitignore").chmod(0o644)

    assert result.returncode == 1, result.stderr
    assert "cannot read a project file" in result.stderr
    assert "gitignore: replaced" not in result.stdout


def test_a_failing_gitattributes_read_after_a_replacement_keeps_the_replaced_line_in_the_messages(
    tmp_path, monkeypatch
):
    project = _repo(tmp_path)
    (project / ".gitignore").write_text(".claude\n", encoding="utf-8")

    def unreadable(_project_root):
        raise saferead.UnsafeFileReadError("simulated")

    monkeypatch.setattr(projectfiles, "ensure_union_merge_attribute", unreadable)

    outcome = run_init(data_root=data_root(), project=project, non_interactive=True, input_fn=None, stdin_isatty=False)

    assert outcome.exit_code == 1
    assert REPLACED_LINE in outcome.messages
    assert outcome.messages.index(REPLACED_LINE) == len(outcome.messages) - 1
    assert outcome.errors == ["cannot read a project file: simulated"]
