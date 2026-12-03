"""`skip_unchanged_commands`: a command criterion of the definition of done that already passed in this run on the
same tree passes without running; a phase gate never skips. Counting commands show run versus skip."""

from pathlib import Path

import pytest
from _engine_test_helpers import commit_all, evaluate_report, git, init_repo

from ccpr.engine import commandskip, flow, gate, landing, readonly, runs, worktrees
from ccpr.resolver import Resolution, ResolvedPhaseEntry, ResolvedRecipe, Source
from ccpr.schema.config import ProjectConfig, WorkItemsConfig
from ccpr.schema.criteria import CommandCriterion
from ccpr.schema.phase import PhaseManifest
from ccpr.schema.run import CommandPass
from ccpr.schema.recipe import MilestonePolicy, PhaseEntry, Recipe, WorkItemPolicy

TESTS = CommandCriterion(type="command", run="tests")


@pytest.fixture
def project(tmp_path):
    root = init_repo(tmp_path / "project")
    (root / "README.md").write_text("project\n")
    (root / "ccpr.config.yml").write_text("version: 1\n")
    commit_all(root, "initial project state")
    return root


@pytest.fixture
def counter(tmp_path):
    """A command that appends a line to a log each time it runs: `(command line, runs so far)`."""
    log = tmp_path / "runs.log"
    script = tmp_path / "count.sh"
    script.write_text(f"#!/bin/sh\necho ran >> '{log}'\n")
    script.chmod(0o755)

    def runs_so_far():
        return len(log.read_text().splitlines()) if log.exists() else 0

    return str(script), runs_so_far


def _resolution(exit=(TESTS,)):
    manifest = PhaseManifest(
        id="build", title="Build", tags=[], team=[], inputs=[], outputs=[], steps=[], exit=list(exit)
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
        dod=[TESTS],
        worktree=True,
    )
    entry = ResolvedPhaseEntry(
        use="build", manifest=manifest, steps=[], step_groups=[], team=[], gate_by=None, outcomes=None, repeat=None
    )
    resolved = ResolvedRecipe(recipe=recipe, source=source, path=Path("/dev/null"), phases=[entry])
    return Resolution(sources=[source], recipes={"pb": resolved}, errors=[], warnings=[])


def _config(command_line, *, skip=("tests",), **more_commands):
    return ProjectConfig(
        version=1,
        work_items=WorkItemsConfig(provider="files"),
        companion_level="phase",
        commands={"tests": command_line, **more_commands},
        skip_unchanged_commands=None if skip is None else list(skip),
    )


def _worktree(project, run_id):
    return worktrees.run_worktree_path(project, run_id)


def _record_pass(project, run_id, command_line, *, name="tests"):
    """Record a pass of `name` on the run's worktree as it is now, as a passed build gate would."""
    tree_path = _worktree(project, run_id)
    record = commandskip.pass_record(tree_path, command_line, commandskip.tree_before(tree_path), "build", 2)
    earlier = runs.load_run(project, run_id).command_passes
    return runs.update(project, run_id, "test", command_passes={**earlier, name: record}), record


def _dod_run(project, command_line, *, record=True):
    resolution = _resolution()
    state = runs.start(resolution, "pb", project)
    recorded = None
    if record:
        _state, recorded = _record_pass(project, state.run, command_line)
    flow.gate_passed(resolution, project, state.run)
    return resolution, state, recorded


def _dod(resolution, project, state, config):
    report = evaluate_report(resolution, project, state.run, config)
    return report, next(c for c in report.criteria if c.id == "dod[0]")


def _commit_in_worktree(project, run_id, name, text):
    tree = _worktree(project, run_id)
    (tree / name).parent.mkdir(parents=True, exist_ok=True)
    (tree / name).write_text(text)
    git(tree, "add", "--", name)
    git(tree, "commit", "-q", "-m", f"add {name}")


def test_dod_tests_skip_when_the_tree_equals_the_recorded_pass(project, counter):
    command_line, runs_so_far = counter
    resolution, state, recorded = _dod_run(project, command_line)

    report, criterion = _dod(resolution, project, state, _config(command_line))

    assert (criterion.type, criterion.status) == ("command", "pass")
    assert criterion.detail == (
        f"skipped: `tests` already passed on this tree in phase build, gate attempt 2, commit {recorded.commit[:7]};"
        " run `ccpr gate --full` to run it anyway"
    )
    assert report.verdict == "passed"
    assert runs_so_far() == 0


def test_dod_runs_when_one_source_file_changed_since_the_pass(project, counter):
    command_line, runs_so_far = counter
    resolution, state, _recorded = _dod_run(project, command_line)
    _commit_in_worktree(project, state.run, "src.py", "changed = True\n")

    _report, criterion = _dod(resolution, project, state, _config(command_line))

    assert criterion.status == "pass"
    assert runs_so_far() == 1
    assert not criterion.detail.startswith("skipped")


@pytest.mark.parametrize("skip", [None, []], ids=["switch-absent", "switch-empty"])
def test_dod_runs_when_the_switch_is_off(project, counter, skip):
    command_line, runs_so_far = counter
    resolution, state, _recorded = _dod_run(project, command_line)

    _report, criterion = _dod(resolution, project, state, _config(command_line, skip=skip))

    assert criterion.status == "pass"
    assert runs_so_far() == 1


def test_dod_runs_a_command_the_list_does_not_name(project, counter):
    command_line, runs_so_far = counter
    resolution, state, _recorded = _dod_run(project, command_line)

    _report, _criterion = _dod(resolution, project, state, _config(command_line, skip=["lint"], lint="true"))

    assert runs_so_far() == 1


def test_a_phase_gate_never_skips(project, counter):
    command_line, runs_so_far = counter
    resolution = _resolution()
    state = runs.start(resolution, "pb", project)
    _record_pass(project, state.run, command_line)

    report = evaluate_report(resolution, project, state.run, _config(command_line))

    exit_criterion = next(c for c in report.criteria if c.id == "exit[0]")
    assert not exit_criterion.detail.startswith("skipped")
    assert runs_so_far() == 1


def test_dod_runs_when_the_command_line_changed_in_config(project, counter):
    command_line, runs_so_far = counter
    resolution, state, _recorded = _dod_run(project, "true")

    _report, criterion = _dod(resolution, project, state, _config(command_line))

    assert criterion.status == "pass"
    assert runs_so_far() == 1


def test_dod_runs_when_no_pass_was_recorded(project, counter):
    command_line, runs_so_far = counter
    resolution, state, _recorded = _dod_run(project, command_line, record=False)

    _report, criterion = _dod(resolution, project, state, _config(command_line))

    assert criterion.status == "pass"
    assert runs_so_far() == 1


def test_dod_runs_when_the_hash_fails(project, counter, monkeypatch):
    command_line, runs_so_far = counter
    resolution, state, _recorded = _dod_run(project, command_line)

    def fail(*args, **kwargs):
        raise OSError("git is gone")

    monkeypatch.setattr(readonly, "changed_path_ids", fail)

    _report, criterion = _dod(resolution, project, state, _config(command_line))

    assert criterion.status == "pass"
    assert runs_so_far() == 1


def test_dod_does_not_skip_when_landed_fails_and_still_reports_not_run(project, counter):
    command_line, runs_so_far = counter
    resolution, state, _recorded = _dod_run(project, command_line)
    (project / "other.txt").write_text("other\n")
    commit_all(project, "main moves in code")

    report, criterion = _dod(resolution, project, state, _config(command_line))

    assert [(c.id, c.status) for c in report.criteria] == [("landed", "fail"), ("dod[0]", "fail")]
    assert criterion.detail.startswith("not run: `landed` did not pass")
    assert runs_so_far() == 0


def test_dod_runs_after_a_landing_merge_brought_a_code_change(project, counter):
    command_line, runs_so_far = counter
    resolution, state, _recorded = _dod_run(project, command_line)
    (project / "other.txt").write_text("other\n")
    commit_all(project, "main moves in code")
    landing.land(project, runs.load_run(project, state.run))

    report, criterion = _dod(resolution, project, state, _config(command_line))

    assert report.verdict == "passed"
    assert not criterion.detail.startswith("skipped")
    assert runs_so_far() == 1


def test_dod_skips_after_a_landing_merge_that_brought_only_engine_outputs(project, counter):
    command_line, runs_so_far = counter
    resolution, state, _recorded = _dod_run(project, command_line)
    report_path = project / ".ccpr-docs" / "reviews" / "other-run-review.md"
    report_path.parent.mkdir(parents=True)
    report_path.write_text("report\n")
    commit_all(project, "another run's review report")
    assert landing.land(project, runs.load_run(project, state.run)).merged is True

    report, criterion = _dod(resolution, project, state, _config(command_line))

    assert report.verdict == "passed"
    assert criterion.detail.startswith("skipped: `tests` already passed")
    assert runs_so_far() == 0


# -- recording at a passed phase gate ----------------------------------------------------------------------------

LINT = CommandCriterion(type="command", run="lint")
DOCS = CommandCriterion(type="command", run="docs")


def _gate_phase(project, resolution, config):
    """Start a run and give its phase gate its verdict; returns the run id, the report and the run as recorded."""
    state = runs.start(resolution, "pb", project)
    report = gate.record(gate.evaluate(resolution, project, state.run, config), config)
    return state.run, report, runs.load_run(project, state.run)


def _run_file(project, run_id):
    return (project / ".ccpr-state" / "runs" / f"{run_id}.md").read_text(encoding="utf-8")


def test_a_passed_phase_gate_records_each_listed_passed_command(project, counter):
    command_line, _runs_so_far = counter
    resolution = _resolution(exit=(TESTS, LINT, DOCS))
    config = _config(command_line, skip=["tests", "lint"], lint="true", docs="true")
    state = runs.start(resolution, "pb", project)
    worktree = _worktree(project, state.run)
    tree_before = commandskip.tree_before(worktree)
    head = git(worktree, "rev-parse", "HEAD").strip()

    report = gate.record(gate.evaluate(resolution, project, state.run, config), config)

    assert report.verdict == "passed"
    assert runs.load_run(project, state.run).command_passes == {
        "tests": CommandPass(command_line, tree_before, head, "build", 1),
        "lint": CommandPass("true", tree_before, head, "build", 1),
    }


def test_a_failed_gate_records_nothing(project, counter):
    command_line, _runs_so_far = counter
    resolution = _resolution(exit=(TESTS, LINT))
    config = _config(command_line, skip=["tests", "lint"], lint="false")

    run_id, report, recorded = _gate_phase(project, resolution, config)

    assert report.verdict == "failed"
    assert recorded.command_passes == {}
    assert "command_passes" not in _run_file(project, run_id)


def test_a_later_pass_replaces_the_earlier_record(project, counter):
    command_line, _runs_so_far = counter
    resolution = _resolution()
    config = _config(command_line)
    state = runs.start(resolution, "pb", project)
    _state, earlier = _record_pass(project, state.run, "an older command line")
    _commit_in_worktree(project, state.run, "src.py", "changed = True\n")

    gate.record(gate.evaluate(resolution, project, state.run, config), config)

    later = runs.load_run(project, state.run).command_passes["tests"]
    assert later.command == command_line
    assert later.tree != earlier.tree
    assert later.commit == git(_worktree(project, state.run), "rev-parse", "HEAD").strip()


@pytest.mark.parametrize("skip", [None, []], ids=["switch-absent", "switch-empty"])
def test_nothing_is_recorded_while_the_switch_is_off(project, counter, skip):
    command_line, _runs_so_far = counter

    run_id, report, recorded = _gate_phase(project, _resolution(), _config(command_line, skip=skip))

    assert report.verdict == "passed"
    assert recorded.command_passes == {}
    assert "command_passes" not in _run_file(project, run_id)


def test_a_hash_failure_records_nothing_and_the_gate_still_passes(project, counter, monkeypatch):
    command_line, _runs_so_far = counter

    def fail(root):
        raise OSError("git is gone")

    monkeypatch.setattr(commandskip, "tree_before", fail)

    _run_id, report, recorded = _gate_phase(project, _resolution(), _config(command_line))

    assert report.verdict == "passed"
    assert recorded.command_passes == {}


def test_the_recorded_tree_is_the_one_before_the_command_ran(project, tmp_path):
    script = tmp_path / "leaves_a_file.sh"
    script.write_text("#!/bin/sh\necho output > side-effect.txt\n")
    script.chmod(0o755)
    resolution = _resolution()
    config = _config(str(script))
    state = runs.start(resolution, "pb", project)
    worktree = _worktree(project, state.run)
    tree_before = commandskip.tree_before(worktree)

    gate.record(gate.evaluate(resolution, project, state.run, config), config)

    assert (worktree / "side-effect.txt").exists()
    assert commandskip.tree_before(worktree) != tree_before
    assert runs.load_run(project, state.run).command_passes["tests"].tree == tree_before


def test_a_pass_of_another_command_stays_recorded_when_a_later_gate_records_one(project, counter):
    command_line, _runs_so_far = counter
    resolution = _resolution()
    state = runs.start(resolution, "pb", project)
    _state, lint_pass = _record_pass(project, state.run, "true", name="lint")
    config = _config(command_line)

    gate.record(gate.evaluate(resolution, project, state.run, config), config)

    assert runs.load_run(project, state.run).command_passes["lint"] == lint_pass
    assert "tests" in runs.load_run(project, state.run).command_passes


def test_the_dod_takes_no_tree_for_recording(project, counter, monkeypatch):
    command_line, runs_so_far = counter
    resolution, state, _recorded = _dod_run(project, "an older command line")
    taken = []
    monkeypatch.setattr(commandskip, "tree_before", lambda root: taken.append(root))

    _dod(resolution, project, state, _config(command_line))

    assert runs_so_far() == 1
    assert taken == []


def _failing_gate(project, resolution, config, run_id):
    return gate.record(gate.evaluate(resolution, project, run_id, config), config)


def test_a_failed_command_drops_only_its_own_record(project, counter):
    command_line, _runs_so_far = counter
    resolution = _resolution(exit=(TESTS, LINT))
    state = runs.start(resolution, "pb", project)
    _state, _tests_pass = _record_pass(project, state.run, command_line)
    _state, lint_pass = _record_pass(project, state.run, "true", name="lint")
    config = _config("false", skip=["tests", "lint"], lint="true")

    report = _failing_gate(project, resolution, config, state.run)

    assert report.verdict == "failed"
    assert runs.load_run(project, state.run).command_passes == {"lint": lint_pass}


def test_a_failing_gate_whose_command_passed_keeps_its_record(project, counter):
    command_line, _runs_so_far = counter
    resolution = _resolution(exit=(TESTS, DOCS))
    state = runs.start(resolution, "pb", project)
    _state, _record = _record_pass(project, state.run, command_line)
    config = _config(command_line, skip=["tests"], docs="false")

    report = _failing_gate(project, resolution, config, state.run)

    assert report.verdict == "failed"
    assert "tests" in runs.load_run(project, state.run).command_passes


def test_the_field_leaves_the_run_file_when_the_last_record_is_dropped(project, counter):
    command_line, _runs_so_far = counter
    resolution = _resolution()
    state = runs.start(resolution, "pb", project)
    _state, _record = _record_pass(project, state.run, command_line)
    assert "command_passes" in _run_file(project, state.run)

    _failing_gate(project, resolution, _config("false"), state.run)

    assert runs.load_run(project, state.run).command_passes == {}
    assert "command_passes" not in _run_file(project, state.run)


def test_a_failed_phase_gate_drops_the_record_of_its_failed_command(project, counter):
    command_line, _runs_so_far = counter
    resolution = _resolution()
    state = runs.start(resolution, "pb", project)
    _state, _record = _record_pass(project, state.run, command_line)

    report = _failing_gate(project, resolution, _config("false"), state.run)

    assert report.scope == "phase"
    assert runs.load_run(project, state.run).command_passes == {}


def test_a_failed_dod_command_drops_its_record(project, counter):
    resolution, state, _recorded = _dod_run(project, "an older command line")
    config = _config("false")

    report, criterion = _dod(resolution, project, state, config)
    assert (report.scope, criterion.status) == ("dod", "fail")
    gate.record(gate.evaluate(resolution, project, state.run, config), config)

    assert runs.load_run(project, state.run).command_passes == {}


def test_a_command_not_run_because_landed_failed_keeps_its_record(project, counter):
    command_line, _runs_so_far = counter
    resolution, state, _recorded = _dod_run(project, command_line)
    _commit_in_worktree(project, state.run, "src.py", "x = 1\n")
    (project / "stray.txt").write_text("stray\n")
    commit_all(project, "main moved")
    config = _config(command_line)

    report = gate.record(gate.evaluate(resolution, project, state.run, config), config)

    assert report.verdict == "failed"
    assert report.criteria[0].id == "landed"
    assert "tests" in runs.load_run(project, state.run).command_passes
