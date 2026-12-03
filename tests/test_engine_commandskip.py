"""`ccpr.engine.commandskip`: whether a command already passed in this run on the tree it would run on again."""

import dataclasses

import pytest
from _engine_test_helpers import commit_all, init_repo

from ccpr.engine import commandskip, gitops, readonly
from ccpr.schema.run import CommandPass, RunState

COMMAND_LINE = "pytest -q"


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "src.py").write_text("print('one')\n")
    commit_all(root, "initial project state")
    return root


def _run_state(**passes):
    return RunState(
        run="change-0001",
        status="open",
        recipe="change",
        recipe_version=1,
        phase="change-build",
        iteration=0,
        gate_attempts=1,
        decisions=[],
        ccpr_version="1.0.0",
        command_passes=passes,
    )


def _passed_on_this_tree(project, name="tests", command_line=COMMAND_LINE):
    tree = commandskip.tree_before(project)
    return _run_state(**{name: commandskip.pass_record(project, command_line, tree, "change-build", 1)})


def test_same_tree_is_an_earlier_pass(project):
    state = _passed_on_this_tree(project)

    found = commandskip.earlier_pass(state, "tests", COMMAND_LINE, project)

    assert found == state.command_passes["tests"]


def test_pass_record_names_the_command_the_phase_the_attempt_and_the_commit(project):
    tree = commandskip.tree_before(project)

    record = commandskip.pass_record(project, COMMAND_LINE, tree, "change-build", 3)

    head = gitops.run(project, ["rev-parse", "HEAD"]).strip()
    assert record == CommandPass(command=COMMAND_LINE, tree=tree, commit=head, phase="change-build", attempt=3)


def test_one_changed_source_file_is_no_earlier_pass(project):
    state = _passed_on_this_tree(project)
    (project / "src.py").write_text("print('two')\n")

    assert commandskip.earlier_pass(state, "tests", COMMAND_LINE, project) is None


def test_a_new_untracked_file_is_no_earlier_pass(project):
    state = _passed_on_this_tree(project)
    (project / "extra.py").write_text("x = 1\n")

    assert commandskip.earlier_pass(state, "tests", COMMAND_LINE, project) is None


ENGINE_OUTPUTS = [
    pytest.param(".ccpr-docs/reviews/change-0001-review.md", id="review-report"),
    pytest.param(".ccpr-docs/bugfix/bugfix-0001-triage.md", id="triage-note"),
    pytest.param(".ccpr-docs/retros/change-0001-retro-1.md", id="retro"),
    pytest.param(".ccpr-docs/test-env/change-0001-test-env.md", id="test-env-record"),
    pytest.param(".ccpr-state/runs/change-0001.md", id="state-file"),
    pytest.param(".claude/agent-memory/reviewer/MEMORY.md", id="agent-memory"),
]


@pytest.mark.parametrize("path", ENGINE_OUTPUTS)
def test_each_engine_output_path_is_ignored(project, path):
    state = _passed_on_this_tree(project)
    (project / path).parent.mkdir(parents=True, exist_ok=True)
    (project / path).write_text("output\n")
    commit_all(project, "engine output")

    assert commandskip.earlier_pass(state, "tests", COMMAND_LINE, project) is not None


LOOKALIKES = [
    pytest.param(".ccpr-docs/reviews/notes.md", id="other-file-in-the-reviews-directory"),
    pytest.param(".ccpr-docs/project/stack.md", id="project-document"),
    pytest.param(".claude/rules/constitution.md", id="rule-file"),
]


@pytest.mark.parametrize("path", LOOKALIKES)
def test_a_lookalike_path_is_not_ignored(project, path):
    state = _passed_on_this_tree(project)
    (project / path).parent.mkdir(parents=True, exist_ok=True)
    (project / path).write_text("document\n")
    commit_all(project, "a document")

    assert commandskip.earlier_pass(state, "tests", COMMAND_LINE, project) is None


def test_a_different_command_line_is_no_earlier_pass(project):
    state = _passed_on_this_tree(project)

    assert commandskip.earlier_pass(state, "tests", "pytest -q -n4", project) is None


def test_a_different_command_name_is_no_earlier_pass(project):
    state = _passed_on_this_tree(project, name="lint")

    assert commandskip.earlier_pass(state, "tests", COMMAND_LINE, project) is None


def test_no_record_is_no_earlier_pass(project):
    assert commandskip.earlier_pass(_run_state(), "tests", COMMAND_LINE, project) is None


def test_a_recorded_tree_that_is_gone_is_no_earlier_pass(project):
    state = _passed_on_this_tree(project)
    recorded = dataclasses.replace(state.command_passes["tests"], tree="1" * 40)
    state = dataclasses.replace(state, command_passes={"tests": recorded})

    assert commandskip.earlier_pass(state, "tests", COMMAND_LINE, project) is None


def test_a_git_failure_is_no_earlier_pass(project, monkeypatch):
    state = _passed_on_this_tree(project)

    def fail(*args, **kwargs):
        raise OSError("git is gone")

    monkeypatch.setattr(readonly, "changed_path_ids", fail)

    assert commandskip.earlier_pass(state, "tests", COMMAND_LINE, project) is None
