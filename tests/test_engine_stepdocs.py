"""Tests for `ccpr.engine.stepdocs`: what a subagent needs to find and follow
the current step's document."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ccpr.engine import flow, stepdocs  # noqa: E402
from ccpr.resolver import resolve  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures" / "resolver"


def _resolved():
    return resolve(FIXTURES / "happy").recipe("sample")


def test_current_steps_lists_every_step_of_a_run_steps_action_with_agent_and_document():
    action = flow.RunSteps(phase="build", steps=["review-a", "review-b"])

    infos = stepdocs.current_steps(_resolved(), action, FIXTURES)

    assert [i.id for i in infos] == ["review-a", "review-b"]
    assert infos[0].agent == "reviewer"
    assert infos[0].document == "happy/phases/build/review-a.md"


def test_document_path_is_relative_to_the_project_when_inside_it():
    action = flow.RunSteps(phase="build", steps=["implement"])

    infos = stepdocs.current_steps(_resolved(), action, FIXTURES / "happy")

    assert infos[0].document == "phases/build/implement.md"


def test_document_path_is_absolute_when_the_source_lies_outside_the_project(tmp_path):
    action = flow.RunSteps(phase="build", steps=["implement"])

    infos = stepdocs.current_steps(_resolved(), action, tmp_path)

    assert infos[0].document == str(FIXTURES / "happy" / "phases" / "build" / "implement.md")


def test_constraints_and_outputs_are_carried_when_the_step_declares_them(tmp_path):
    root = tmp_path / "src"
    (root / "phases" / "build").mkdir(parents=True)
    (root / "recipes").mkdir()
    (root / "agents").mkdir()
    (root / "recipes" / "r.md").write_text(
        "---\nid: r\nversion: 1\ntitle: R\nsummary: s\nwork_item:\n  mode: none\nphases:\n  - use: build\n---\nbody\n"
    )
    (root / "phases" / "build" / "manifest.md").write_text(
        "---\nid: build\ntitle: B\ntags: []\nteam: [dev]\ninputs: []\noutputs: []\nsteps: [one]\n"
        "exit:\n  - type: manual\n    check: ok\n---\nbody\n"
    )
    (root / "phases" / "build" / "one.md").write_text(
        "---\nid: one\nagent: orchestrator\noutputs: [docs/x.md]\nconstraints: [only write x]\n---\nbody\n"
    )
    resolved = resolve(root).recipe("r")

    infos = stepdocs.current_steps(resolved, flow.RunSteps(phase="build", steps=["one"]), root)

    assert infos[0].constraints == ["only write x"]
    assert infos[0].outputs == ["docs/x.md"]


def test_steps_without_constraints_or_outputs_carry_empty_lists():
    action = flow.RunSteps(phase="build", steps=["implement"])

    infos = stepdocs.current_steps(_resolved(), action, FIXTURES)

    assert infos[0].constraints == []
    assert infos[0].outputs == []


def test_unattended_is_carried_and_defaults_to_false(tmp_path):
    root = tmp_path / "src"
    (root / "phases" / "build").mkdir(parents=True)
    (root / "recipes").mkdir()
    (root / "agents").mkdir()
    (root / "recipes" / "r.md").write_text(
        "---\nid: r\nversion: 1\ntitle: R\nsummary: s\nwork_item:\n  mode: none\nphases:\n  - use: build\n---\nbody\n"
    )
    (root / "phases" / "build" / "manifest.md").write_text(
        "---\nid: build\ntitle: B\ntags: []\nteam: [dev]\ninputs: []\noutputs: []\nsteps: [one, two]\n"
        "exit:\n  - type: manual\n    check: ok\n---\nbody\n"
    )
    (root / "phases" / "build" / "one.md").write_text(
        "---\nid: one\nagent: orchestrator\nunattended: true\n---\nbody\n"
    )
    (root / "phases" / "build" / "two.md").write_text("---\nid: two\nagent: orchestrator\n---\nbody\n")
    resolved = resolve(root).recipe("r")

    infos = stepdocs.current_steps(resolved, flow.RunSteps(phase="build", steps=["one", "two"]), root)

    assert [i.unattended for i in infos] == [True, False]


def test_other_actions_have_no_current_steps():
    assert stepdocs.current_steps(_resolved(), flow.GateDue(phase="build"), FIXTURES) == []
