"""A command criterion keeps the whole output of its command in a local-only file under the git common dir
and names the file in its detail, so a traceback that the 4000-character tail cut off can still be read.
"""

import os
import stat
import sys
from pathlib import Path

import pytest

from ccpr.engine import gate, gitops, runs, worktrees
from ccpr.engine.commandrun import run_command_line
from ccpr.engine.worktrees import WorktreeSetupError, run_setup
from ccpr.resolver import Resolution, ResolvedPhaseEntry, ResolvedRecipe, Source
from ccpr.schema.config import ProjectConfig, WorkItemsConfig
from ccpr.schema.criteria import CommandCriterion
from ccpr.schema.phase import PhaseManifest
from ccpr.schema.recipe import MilestonePolicy, PhaseEntry, Recipe, WorkItemPolicy

from _engine_test_helpers import commit_all, evaluate_report, init_repo, record_verdict

TRACEBACK_LINE = "KeyError: 'missing_key'"
FULL_OUTPUT_PREFIX = "full output: "


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "README.md").write_text("project\n")
    commit_all(root, "initial project state")
    return root


def _resolution(*, worktree=False, dod=None):
    manifest = PhaseManifest(
        id="build",
        title="Build",
        tags=[],
        team=[],
        inputs=[],
        outputs=[],
        steps=[],
        exit=[CommandCriterion(type="command", run="cmd")],
        read_only=False,
        may_change=[],
    )
    source = Source("ccpr", "ccpr", Path("/dev/null"))
    recipe = Recipe(
        id="pb",
        version=1,
        title="Pb",
        summary="test recipe",
        work_item=WorkItemPolicy(mode="none"),
        milestone=MilestonePolicy(mode="none"),
        phases=[PhaseEntry(use="build")],
        dod=dod,
        worktree=worktree,
    )
    entry = ResolvedPhaseEntry(
        use="build",
        manifest=manifest,
        steps=[],
        step_groups=[],
        team=[],
        gate_by=None,
        outcomes=None,
        repeat=None,
    )
    resolved = ResolvedRecipe(recipe=recipe, source=source, path=Path("/dev/null"), phases=[entry])
    return Resolution(sources=[source], recipes={"pb": resolved}, errors=[], warnings=[])


def _config(command):
    return ProjectConfig(
        version=1, work_items=WorkItemsConfig(provider="files"), companion_level="phase", commands={"cmd": command}
    )


def _first_result(project, command, *, worktree=False):
    resolution = _resolution(worktree=worktree)
    state = runs.start(resolution, "pb", project)
    report = evaluate_report(resolution, project, state.run, _config(command))
    return state, report.criteria[0]


def _named_file(result):
    lines = result.detail.splitlines()
    assert lines[1].startswith(FULL_OUTPUT_PREFIX), result.detail
    return Path(lines[1][len(FULL_OUTPUT_PREFIX) :])


def _write_script(tmp_path, body):
    script = tmp_path / "script.py"
    script.write_text(body)
    return f"{sys.executable} {script}"


@pytest.fixture
def noisy_failure(tmp_path):
    return _write_script(
        tmp_path,
        f"import sys\nprint({TRACEBACK_LINE!r})\nprint('warning line ' * 400)\nprint('x' * 5000)\nsys.exit(1)\n",
    )


def test_the_file_named_in_the_detail_holds_a_traceback_that_the_tail_cut_off(project, noisy_failure):
    _state, result = _first_result(project, noisy_failure)

    assert result.status == "fail"
    assert TRACEBACK_LINE not in result.detail
    assert TRACEBACK_LINE in _named_file(result).read_text()


def test_a_failing_criterion_names_the_file_under_the_run_directory_of_the_common_git_dir(project):
    state, result = _first_result(project, "false")

    assert result.detail.startswith("exit 1\nfull output: ")
    assert _named_file(result) == gitops.common_dir(project) / "ccpr" / "gate" / state.run / "exit_0_.log"


def test_a_passing_criterion_names_the_file_too(project):
    state, result = _first_result(project, f"{sys.executable} -c \"print('fine')\"")

    assert result.status == "pass"
    assert result.detail.startswith("exit 0\nfull output: ")
    assert result.detail.endswith("\nfine\n")
    assert _named_file(result).read_text() == "fine\n"


def test_the_detail_keeps_the_end_of_the_output_after_the_file_line(project, noisy_failure):
    _state, result = _first_result(project, noisy_failure)

    assert result.detail.endswith("x" * 100 + "\n")
    assert len(result.detail.splitlines()[2]) <= 4000


def test_a_second_evaluation_overwrites_the_file(project, tmp_path):
    marker = tmp_path / "count"
    command = _write_script(
        tmp_path,
        f"import pathlib\nm = pathlib.Path({str(marker)!r})\n"
        "n = int(m.read_text()) + 1 if m.exists() else 1\nm.write_text(str(n))\nprint('run', n)\n",
    )
    resolution = _resolution()
    state = runs.start(resolution, "pb", project)
    config = _config(command)

    first = evaluate_report(resolution, project, state.run, config).criteria[0]
    second = evaluate_report(resolution, project, state.run, config).criteria[0]

    assert _named_file(first) == _named_file(second)
    assert _named_file(second).read_text() == "run 2\n"


def test_a_criterion_id_with_brackets_and_a_colon_maps_to_a_sanitised_file_name(project):
    criterion = CommandCriterion(type="command", run="cmd")

    result = gate._evaluate_criterion("regulatory:pack[2]", criterion, project, _config("true"), None, run_state=None)

    assert _named_file(result).name == "regulatory_pack_2_.log"


def test_without_a_run_the_file_sits_directly_under_gate(project):
    criterion = CommandCriterion(type="command", run="cmd")

    result = gate._evaluate_criterion("exit[0]", criterion, project, _config("true"), None, run_state=None)

    assert _named_file(result) == gitops.common_dir(project) / "ccpr" / "gate" / "exit_0_.log"


def test_in_a_run_with_a_worktree_the_file_lands_in_the_common_dir_of_the_main_repository(project):
    state, result = _first_result(project, "true", worktree=True)

    named = _named_file(result)
    worktree = worktrees.run_worktree_path(project, state.run).resolve()
    assert named == gitops.common_dir(project) / "ccpr" / "gate" / state.run / "exit_0_.log"
    assert worktree not in named.parents


@pytest.mark.parametrize("command", ["true", "false"])
def test_a_failing_file_write_keeps_the_status_and_says_the_output_was_not_kept(project, command):
    gate_dir = gitops.common_dir(project) / "ccpr" / "gate"
    gate_dir.parent.mkdir(parents=True, exist_ok=True)
    gate_dir.write_text("in the way\n")

    _state, result = _first_result(project, command)

    assert result.status == ("pass" if command == "true" else "fail")
    assert result.detail.splitlines()[0] == f"exit {0 if command == 'true' else 1}"
    assert result.detail.splitlines()[1].startswith("full output not kept: ")
    assert FULL_OUTPUT_PREFIX not in result.detail


@pytest.mark.parametrize("command", ["true", "false"])
def test_a_git_error_naming_the_common_dir_keeps_the_status_and_says_the_output_was_not_kept(
    project, monkeypatch, command
):
    resolution = _resolution()
    state = runs.start(resolution, "pb", project)

    def _boom(*_args):
        raise gitops.GitError("git rev-parse --git-common-dir failed: boom")

    monkeypatch.setattr(gate, "_keep_full_output", _boom)
    report = evaluate_report(resolution, project, state.run, _config(command))

    result = report.criteria[0]
    assert result.status == ("pass" if command == "true" else "fail")
    assert result.detail.splitlines()[0] == f"exit {0 if command == 'true' else 1}"
    assert result.detail.splitlines()[1].startswith("full output not kept: ")
    assert FULL_OUTPUT_PREFIX not in result.detail


def test_a_command_that_cannot_run_writes_no_file_and_keeps_its_detail(project):
    _state, result = _first_result(project, "this-binary-does-not-exist-anywhere-really")

    assert result.status == "error"
    assert result.detail.startswith("cmd: ")
    assert FULL_OUTPUT_PREFIX not in result.detail
    assert not (gitops.common_dir(project) / "ccpr" / "gate").exists()


def test_the_command_outcome_carries_the_whole_output_next_to_the_tail(tmp_path):
    outcome = run_command_line(f"{sys.executable} -c \"print('a' * 5000)\"", tmp_path, 60)

    assert outcome.output == "a" * 5000 + "\n"
    assert outcome.output_tail == outcome.output[-4000:]


def test_the_worktree_setup_writes_no_gate_file_and_still_reports_the_tail(project):
    with pytest.raises(WorktreeSetupError, match="exit status 1\nsetup-failed"):
        run_setup(project, f"{sys.executable} -c \"import sys; print('setup-failed'); sys.exit(1)\"")

    assert not (gitops.common_dir(project) / "ccpr" / "gate").exists()


def test_the_files_stay_when_the_run_closes(project):
    resolution = _resolution(dod=[CommandCriterion(type="command", run="cmd")])
    state = runs.start(resolution, "pb", project)
    config = _config("true")

    record_verdict(resolution, project, state.run, config)
    record_verdict(resolution, project, state.run, config)

    assert runs.load_run(project, state.run).status == "closed"
    logs = gitops.common_dir(project) / "ccpr" / "gate" / state.run
    assert sorted(path.name for path in logs.iterdir()) == ["dod_0_.log", "exit_0_.log"]


@pytest.fixture
def umask_022():
    previous = os.umask(0o022)
    yield
    os.umask(previous)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file mode bits, not meaningful on Windows")
def test_the_file_is_readable_only_by_its_owner(project, umask_022):
    _state, result = _first_result(project, "true")

    assert stat.S_IMODE(_named_file(result).stat().st_mode) == 0o600


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file mode bits, not meaningful on Windows")
def test_a_file_replaced_by_a_second_evaluation_is_readable_only_by_its_owner(project, umask_022):
    resolution = _resolution()
    state = runs.start(resolution, "pb", project)
    config = _config("true")

    evaluate_report(resolution, project, state.run, config)
    second = evaluate_report(resolution, project, state.run, config).criteria[0]

    assert stat.S_IMODE(_named_file(second).stat().st_mode) == 0o600


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file mode bits, not meaningful on Windows")
def test_an_older_log_with_mode_0644_is_replaced_by_one_readable_only_by_its_owner(project, umask_022):
    resolution = _resolution()
    state = runs.start(resolution, "pb", project)
    log = gitops.common_dir(project) / "ccpr" / "gate" / state.run / "exit_0_.log"
    log.parent.mkdir(parents=True)
    log.write_text("old output\n")
    log.chmod(0o644)
    assert stat.S_IMODE(log.stat().st_mode) == 0o644

    result = evaluate_report(resolution, project, state.run, _config("echo new output")).criteria[0]

    assert _named_file(result) == log
    assert stat.S_IMODE(log.stat().st_mode) == 0o600
    assert log.read_text() == "new output\n"
