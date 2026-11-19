"""The handbook section "Upgrading to 0.6.0" says what the refusals of the old layout do; each
sentence is pinned to the real command output it describes.
"""

import ast
import json
import re
import subprocess
from pathlib import Path

import pytest
from _cli_engine_test_helpers import commit_all, git, make_project, run_ccpr

from ccpr.engine.legacy_outputs import PROJECT_DOCUMENTS, RUN_OUTPUT_DIRS

TESTS = Path(__file__).resolve().parent
STORAGE = TESTS.parent / "docs" / "handbook" / "storage.md"
GIT_MV = "git mv .ccpr-local .ccpr-custom"


def _section():
    text = STORAGE.read_text(encoding="utf-8")
    start = text.index("## Upgrading to 0.6.0")
    end = text.index("\n## ", start + 1)
    return " ".join(text[start:end].split())


def _says(sentence):
    return sentence in _section()


def _test_names(file_name):
    tree = ast.parse((TESTS / file_name).read_text(encoding="utf-8"))
    return {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}


def _started(tmp_path):
    project_root = make_project(tmp_path)
    return project_root, json.loads(run_ccpr(project_root, "runs", "start", "bugfix", "--json").stdout)["run"]


def _write(project_root, rel, text="x\n"):
    path = project_root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _legacy_local(project_root):
    _write(project_root, ".ccpr-local/recipes/.gitkeep", "")


def _commands_of(message):
    return re.findall(r"`([^`]+)`", message)


def test_the_section_exists_and_says_ccpr_moves_nothing_itself_but_names_the_commands(tmp_path):
    assert _says(
        "Version 0.6.0 renames the directory of the project's own recipes and phases to `.ccpr-custom/` and moves "
        "ccpr's output documents from `docs/` to `.ccpr-docs/`. ccpr moves nothing itself: it refuses and names "
        "the commands."
    )
    project_root, run_id = _started(tmp_path)
    _legacy_local(project_root)
    _write(project_root, f"docs/reviews/{run_id}-review.md")
    before = git(project_root, "status", "--porcelain")

    refused = run_ccpr(project_root, "status")

    assert refused.returncode == 1
    assert GIT_MV in refused.stderr
    assert (project_root / ".ccpr-local").is_dir() and not (project_root / ".ccpr-custom").exists()
    assert (project_root / "docs" / "reviews" / f"{run_id}-review.md").is_file()
    assert git(project_root, "status", "--porcelain") == before


def test_the_old_directory_is_refused_by_recipe_commands_check_and_init_with_the_git_mv_of_the_handbook(tmp_path):
    assert _says(f"Rename the directory with `{GIT_MV}`.")
    assert _says(
        "A directory git does not track is moved with `mv .ccpr-local .ccpr-custom`, and the message names both."
    )
    assert _says(
        "While `.ccpr-local/` exists, every command that loads the project's recipes, `ccpr check` and `ccpr init` "
        "stop with exit `1` and name this command, and `init` creates nothing."
    )
    project_root = make_project(tmp_path)
    _legacy_local(project_root)
    commit_all(project_root, "old layout")

    for command in (("status",), ("runs", "start", "bugfix"), ("check",), ("init", "--non-interactive")):
        result = run_ccpr(project_root, *command)

        assert result.returncode == 1, (command, result.stdout)
        assert f"`{GIT_MV}`" in result.stdout + result.stderr, command
    assert not (project_root / ".ccpr-custom").exists()
    assert git(project_root, "status", "--porcelain") == ""
    untracked_root = make_project(tmp_path / "untracked")
    _legacy_local(untracked_root)
    untracked = run_ccpr(untracked_root, "status")
    assert untracked.returncode == 1
    assert f"`{GIT_MV}`" in untracked.stderr
    assert "`mv .ccpr-local .ccpr-custom`" in untracked.stderr


def test_with_both_directories_the_message_asks_for_a_move_of_the_files_and_the_removal(tmp_path):
    assert _says(
        "If `.ccpr-custom/` exists as well, the message asks you to move the files of `.ccpr-local/` into it with "
        "`git mv` and to remove `.ccpr-local/`."
    )
    project_root = make_project(tmp_path)
    _legacy_local(project_root)
    _write(project_root, ".ccpr-custom/recipes/.gitkeep", "")

    result = run_ccpr(project_root, "status")

    assert result.returncode == 1
    assert "move the files of .ccpr-local into .ccpr-custom (git mv) and remove .ccpr-local" in result.stderr
    assert f"`{GIT_MV}`" not in result.stderr


def test_the_five_directories_of_the_handbook_are_the_ones_the_engine_checks():
    assert _says(
        "The output documents of the directories `project`, `reviews`, `retros`, `bugfix` and `releases` move to "
        "`.ccpr-docs/<dir>/`."
    )
    assert ("project", *RUN_OUTPUT_DIRS) == ("project", "reviews", "retros", "bugfix", "releases")


@pytest.mark.parametrize("tracked", [True, False])
def test_step_done_and_the_gate_stop_while_an_old_file_exists_and_give_the_command_of_the_handbook(tmp_path, tracked):
    assert _says(
        "`ccpr step done` and the gate stop with exit `1` while one of them is still under `docs/`; the message "
        "lists the files and gives one command per directory, for example `mkdir -p .ccpr-docs/reviews && git mv "
        "docs/reviews/<run id>-review.md .ccpr-docs/reviews/`, with `mv` instead of `git mv` for a file git does "
        "not track."
    )
    project_root, run_id = _started(tmp_path)
    old = f"docs/reviews/{run_id}-review.md"
    _write(project_root, old)
    if tracked:
        commit_all(project_root, "old review")
    mover = "git mv" if tracked else "mv"
    expected = f"`mkdir -p .ccpr-docs/reviews && {mover} {old} .ccpr-docs/reviews/`"

    step = run_ccpr(project_root, "step", "done", "investigate")

    assert step.returncode == 1
    assert old in step.stderr and expected in step.stderr
    if tracked:
        example = "mkdir -p .ccpr-docs/reviews && git mv docs/reviews/<run id>-review.md .ccpr-docs/reviews/"
        assert expected.strip("`").replace(run_id, "<run id>") == example


def test_the_gate_pass_stops_with_exit_1_naming_the_move(tmp_path):
    project_root, run_id = _started(tmp_path)
    assert run_ccpr(project_root, "step", "done", "investigate").returncode == 0
    assert run_ccpr(project_root, "outcome", "bug").returncode == 0
    old = f"docs/bugfix/{run_id}-triage.md"
    _write(project_root, old)

    refused = run_ccpr(project_root, "gate-manual", "--judge", "exit[0]=pass")

    assert refused.returncode == 1
    assert old in refused.stderr and "`mkdir -p .ccpr-docs/bugfix && mv " in refused.stderr


def test_the_artifact_criterion_and_the_own_recipe_sentences_are_pinned_in_the_legacy_outputs_tests():
    assert _says("An `artifact` criterion that checks such a file reports `error` with the same message.")
    assert _says("A recipe of your own that declares a path under the old `docs/` directories is not checked.")
    names = _test_names("test_legacy_outputs.py")
    assert "test_an_artifact_criterion_fails_naming_the_move_while_an_old_file_exists" in names
    assert "test_a_phase_that_declares_a_path_of_the_old_layout_is_not_checked" in names


def test_a_run_started_before_the_upgrade_needs_no_change_to_its_run_file_and_goes_on_after_the_move(tmp_path):
    assert _says(
        "A run started before the upgrade needs no change to its run file: it gets these refusals at its next "
        "command, you run the commands the message names, and it goes on."
    )
    project_root, run_id = _started(tmp_path)
    run_file = project_root / ".ccpr-state" / "runs" / f"{run_id}.md"
    before = run_file.read_bytes()
    _write(project_root, f"docs/reviews/{run_id}-review.md")
    _legacy_local(project_root)
    commit_all(project_root, "old layout")

    refused = run_ccpr(project_root, "step", "done", "investigate")
    for command in _commands_of(refused.stderr)[:1]:
        subprocess.run(command, shell=True, cwd=project_root, check=True)
    still_refused = run_ccpr(project_root, "step", "done", "investigate")
    for command in _commands_of(still_refused.stderr):
        subprocess.run(command, shell=True, cwd=project_root, check=True)
    assert run_file.read_bytes() == before
    went_on = run_ccpr(project_root, "step", "done", "investigate")

    assert refused.returncode == 1 and GIT_MV in refused.stderr
    assert still_refused.returncode == 1 and "docs/reviews" in still_refused.stderr
    assert went_on.returncode == 0, went_on.stderr
    assert (project_root / ".ccpr-docs" / "reviews" / f"{run_id}-review.md").is_file()


def test_inbox_entries_of_the_old_layout_load_as_they_are():
    assert _says("Inbox entries written before the upgrade load as they are.")
    assert "test_an_entry_located_in_the_old_docs_layout_ingests_and_loads_with_its_fingerprint" in _test_names(
        "test_engine_inbox.py"
    )


def test_only_the_files_ccpr_writes_count_and_any_other_file_under_docs_stays(tmp_path):
    assert _says(
        "Only ccpr's own files count: the project documents ccpr writes under `docs/project/`, and in the other "
        "four directories the files whose name starts with the id of a run in `.ccpr-state/runs/` followed by a "
        "dash. Any other file under `docs/` is yours and stays where it is."
    )
    assert "concept" in {name.removesuffix(".md") for name in PROJECT_DOCUMENTS}
    project_root, run_id = _started(tmp_path)
    _write(project_root, "docs/project/concept.md")
    _write(project_root, "docs/project/readme.md")
    _write(project_root, f"docs/reviews/{run_id}-review.md")
    _write(project_root, f"docs/reviews/{run_id}review.md")
    _write(project_root, "docs/reviews/notes.md")

    refused = run_ccpr(project_root, "step", "done", "investigate")
    for command in _commands_of(refused.stderr):
        subprocess.run(command, shell=True, cwd=project_root, check=True)

    assert refused.returncode == 1
    for kept in ("docs/project/readme.md", f"docs/reviews/{run_id}review.md", "docs/reviews/notes.md"):
        assert kept not in refused.stderr
        assert (project_root / kept).is_file()
    assert (project_root / ".ccpr-docs" / "project" / "concept.md").is_file()
    assert run_ccpr(project_root, "step", "done", "investigate").returncode == 0


def test_ccpr_leaves_the_rules_files_alone_and_a_rule_naming_an_old_path_refuses_nothing(tmp_path):
    assert _says("ccpr does not edit `.claude/rules/*.md`; change the lines there that name the old paths yourself.")
    project_root, run_id = _started(tmp_path)
    rules = "- 2026-01-01: write docs/reviews/<run>-review.md\n"
    _write(project_root, ".claude/rules/reviews.md", rules)
    _write(project_root, f"docs/reviews/{run_id}-review.md")

    refused = run_ccpr(project_root, "step", "done", "investigate")
    for command in _commands_of(refused.stderr):
        subprocess.run(command, shell=True, cwd=project_root, check=True)
    went_on = run_ccpr(project_root, "step", "done", "investigate")

    assert refused.returncode == 1 and went_on.returncode == 0
    assert (project_root / ".claude" / "rules" / "reviews.md").read_text(encoding="utf-8") == rules
