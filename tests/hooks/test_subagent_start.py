"""Tests for hooks/context/subagent_start.py and the logic behind it,
`ccpr.hooks.context.build_subagent_start_context()`.

The entry script runs as a real subprocess (see tests/hooks/context_helpers.py)
against a temp git project with a local recipe/phase/step; the finer output
cases call the builder directly.
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from context_helpers import run_context_hook_case  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from _engine_test_helpers import init_repo  # noqa: E402

from ccpr.engine import runs, session  # noqa: E402
from ccpr.hooks import context  # noqa: E402
from ccpr.resolver import resolve  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

CONTEXT_COVERAGE = {
    "entry_script": "subagent_start.py",
    "cases": {"normal", "degrades_gracefully"},
}

RECIPE_MD = """---
id: guard-test
version: 1
title: Guard Test
summary: fixture recipe for the subagent-start hook tests.
work_item:
  mode: none
phases:
  - use: impl-phase
---
Fixture recipe.
"""

PHASE_MANIFEST_MD = """---
id: impl-phase
title: Impl Phase
tags: []
team:
  - debugger
  - senior-developer
inputs: []
outputs: []
steps:
{steps}
exit:
  - type: manual
    check: "looks fine"
---
Fixture phase.
"""

STEP_MD = """---
id: {id}
agent: {agent}
outputs:
  - docs/note.md
constraints:
  - "Write the note yourself -- the only output."
  - "Do not implement a fix."
---
Do the step.
"""

STEP_WITHOUT_EXTRAS_MD = """---
id: plain
agent: debugger
---
Do the step.
"""


def _new_project(tmp_path, steps=(("draft", "debugger"),), *, plain=False, parallel=False):
    project = tmp_path / "project"
    init_repo(project)
    local = project / ".ccpr-local"
    phase_dir = local / "phases" / "impl-phase"
    phase_dir.mkdir(parents=True)
    (local / "recipes").mkdir(parents=True)
    (local / "recipes" / "guard-test.md").write_text(RECIPE_MD, encoding="utf-8")
    ids = [step_id for step_id, _agent in steps]
    if parallel:
        manifest_steps = "  - parallel:\n" + "".join(f"      - {step_id}\n" for step_id in ids)
    else:
        manifest_steps = "".join(f"  - {step_id}\n" for step_id in ids)
    (phase_dir / "manifest.md").write_text(
        PHASE_MANIFEST_MD.replace("{steps}\n", manifest_steps), encoding="utf-8"
    )
    for step_id, agent in steps:
        body = STEP_WITHOUT_EXTRAS_MD if plain else STEP_MD.format(id=step_id, agent=agent)
        (phase_dir / f"{step_id}.md").write_text(body.replace("id: plain", f"id: {step_id}"), encoding="utf-8")
    return project


def _start_bound_run(project, session_id="sess-1"):
    resolution = resolve(REPO_ROOT, project_root=project, config=None)
    run_state = runs.start(resolution, "guard-test", project, REPO_ROOT)
    session.bind(project, session_id, run_state.run)
    return run_state


def _payload(session_id="sess-1", **extra):
    return {
        "session_id": session_id,
        "hook_event_name": "SubagentStart",
        "agent_id": "a1",
        "agent_type": "debugger",
        **extra,
    }


def _build(project, payload=None):
    return context.build_subagent_start_context(
        payload or _payload(), ccpr_root=REPO_ROOT, env={"CLAUDE_PROJECT_DIR": str(project)}
    )


def _additional_context(result):
    envelope = json.loads(result)
    assert envelope["hookSpecificOutput"]["hookEventName"] == "SubagentStart"
    return envelope["hookSpecificOutput"]["additionalContext"]


def _run_entry_script(project, payload_text):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(project))
    return run_context_hook_case("subagent_start.py", payload_text, env=env)


def test_normal_payload_prints_the_hook_envelope_with_the_step_document(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_bound_run(project)

    result = _run_entry_script(project, json.dumps(_payload()))

    assert result.returncode == 0, result.stderr
    additional = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
    assert run_state.run in additional
    assert "impl-phase" in additional
    assert "draft" in additional
    assert ".ccpr-local/phases/impl-phase/draft.md" in additional


def test_context_tells_the_subagent_to_read_the_document_first_and_that_it_overrides(tmp_path):
    project = _new_project(tmp_path)
    _start_bound_run(project)

    additional = _additional_context(_build(project))

    assert (
        "Read the step document before anything else; its constraints take precedence over "
        "the orchestrator's briefing where they conflict."
    ) in additional


def test_context_labels_the_text_as_coming_from_the_project_recipe(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_bound_run(project)

    additional = _additional_context(_build(project))

    assert additional.splitlines()[0] == f"[ccpr] run {run_state.run}, phase impl-phase."
    assert "Project recipe step draft (debugger), from .ccpr-local/phases/impl-phase/draft.md:" in additional


def test_context_lists_outputs_and_constraints_the_step_declares(tmp_path):
    project = _new_project(tmp_path)
    _start_bound_run(project)

    additional = _additional_context(_build(project))

    assert "docs/note.md" in additional
    assert "Write the note yourself -- the only output." in additional
    assert "Do not implement a fix." in additional


def test_context_stays_short_for_a_single_step(tmp_path):
    project = _new_project(tmp_path)
    _start_bound_run(project)

    additional = _additional_context(_build(project))

    assert len(additional.splitlines()) <= 6


def test_context_does_not_invent_constraints_for_a_step_without_any(tmp_path):
    project = _new_project(tmp_path, plain=True)
    _start_bound_run(project)

    additional = _additional_context(_build(project))

    assert "onstraints:" not in additional
    assert "utputs:" not in additional
    assert ".ccpr-local/phases/impl-phase/draft.md" in additional


def test_context_is_empty_when_the_session_is_not_bound_to_a_run(tmp_path):
    project = _new_project(tmp_path)
    _start_bound_run(project, session_id="other-session")

    assert _build(project, _payload("sess-unbound")) == ""


def test_context_is_empty_once_the_run_is_closed(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_bound_run(project)
    runs.close(project, run_state.run, "done")

    assert _build(project) == ""


def test_context_is_empty_when_no_step_is_current(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_bound_run(project)
    runs.update(project, run_state.run, steps_done=["draft"])

    assert _build(project) == ""


def test_context_is_empty_for_an_unsafe_session_id(tmp_path):
    project = _new_project(tmp_path)
    _start_bound_run(project)

    assert _build(project, _payload("../evil")) == ""


def test_parallel_steps_are_narrowed_to_the_spawned_agents_type(tmp_path):
    project = _new_project(tmp_path, steps=(("write", "senior-developer"), ("triage", "debugger")), parallel=True)
    _start_bound_run(project)

    additional = _additional_context(_build(project, _payload(agent_type="debugger")))

    assert "impl-phase/triage.md" in additional
    assert "impl-phase/write.md" not in additional


def test_context_is_empty_when_no_current_step_names_the_agent_type(tmp_path):
    project = _new_project(tmp_path, steps=(("write", "senior-developer"), ("triage", "debugger")), parallel=True)
    _start_bound_run(project)

    assert _build(project, _payload(agent_type="Explore")) == ""


def test_context_is_empty_when_the_payload_has_no_agent_type(tmp_path):
    project = _new_project(tmp_path)
    _start_bound_run(project)
    payload = _payload()
    del payload["agent_type"]

    assert _build(project, payload) == ""


def test_a_long_path_is_passed_whole_not_truncated(tmp_path):
    project = _new_project(tmp_path)
    _start_bound_run(project)
    deep = project / ".ccpr-local" / "phases" / "impl-phase"
    long_name = "x" * 240
    (deep / "draft.md").rename(deep / f"{long_name}.md")

    additional = _additional_context(_build(project))

    assert f"{long_name}.md" in additional


def test_outputs_beyond_the_cap_are_summarised_as_a_count(tmp_path):
    project = _new_project(tmp_path)
    _start_bound_run(project)
    outputs = "".join(f"  - docs/o{i}.md\n" for i in range(9))
    (project / ".ccpr-local" / "phases" / "impl-phase" / "draft.md").write_text(
        f"---\nid: draft\nagent: debugger\noutputs:\n{outputs}---\nbody\n", encoding="utf-8"
    )

    additional = _additional_context(_build(project))

    assert "docs/o5.md" in additional
    assert "docs/o6.md" not in additional
    assert "(3 more -- see the step document)" in additional


def test_constraints_beyond_the_cap_are_summarised_as_a_count(tmp_path):
    project = _new_project(tmp_path)
    _start_bound_run(project)
    constraints = "".join(f"  - rule {i}\n" for i in range(8))
    (project / ".ccpr-local" / "phases" / "impl-phase" / "draft.md").write_text(
        f"---\nid: draft\nagent: debugger\nconstraints:\n{constraints}---\nbody\n", encoding="utf-8"
    )

    additional = _additional_context(_build(project))

    assert "rule 5" in additional
    assert "rule 6" not in additional
    assert "(2 more -- see the step document)" in additional


def test_invisible_and_direction_control_characters_in_the_document_path_are_removed(tmp_path):
    """The document loader already rejects them inside a step file; a file
    name is the remaining way for such characters to reach the output.
    """
    project = _new_project(tmp_path)
    _start_bound_run(project)
    phase_dir = project / ".ccpr-local" / "phases" / "impl-phase"
    (phase_dir / "draft.md").rename(phase_dir / "a\u009bb\u202ec\U000e0041d.md")

    additional = _additional_context(_build(project))

    for bad in ("\u009b", "\u202e", "\U000e0041"):
        assert bad not in additional
    assert "abcd.md" in additional


def test_text_from_step_files_is_sanitized(tmp_path):
    project = _new_project(tmp_path)
    _start_bound_run(project)
    step = project / ".ccpr-local" / "phases" / "impl-phase" / "draft.md"
    step.write_text(
        '---\nid: draft\nagent: debugger\nconstraints:\n  - "evil\\x1b[31m\\x07 line\\nbreak"\n---\nbody\n',
        encoding="utf-8",
    )

    additional = _additional_context(_build(project))

    assert "\x1b" not in additional
    assert "\x07" not in additional
    assert "evil" in additional


def test_broken_json_stdin_degrades_gracefully_without_touching_stdout(tmp_path):
    project = _new_project(tmp_path)

    result = _run_entry_script(project, "not json")

    assert result.returncode == 0
    assert result.stdout == ""
    assert "unavailable" in result.stderr


def test_missing_session_id_degrades_gracefully_without_touching_stdout(tmp_path):
    project = _new_project(tmp_path)

    result = _run_entry_script(project, json.dumps({"hook_event_name": "SubagentStart"}))

    assert result.returncode == 0
    assert result.stdout == ""


def test_an_unresolvable_project_degrades_to_no_context(tmp_path):
    result = _run_entry_script(tmp_path / "does-not-exist", json.dumps(_payload()))

    assert result.returncode == 0
    assert result.stdout == ""


def _project_with_referenced_step(tmp_path, *, agent="debugger"):
    """impl-phase's only step is a reference to `audit-phase/check`."""
    project = _new_project(tmp_path)
    local = project / ".ccpr-local" / "phases"
    (local / "impl-phase" / "draft.md").unlink()
    (local / "impl-phase" / "manifest.md").write_text(
        PHASE_MANIFEST_MD.replace("{steps}\n", "  - audit-phase/check\n"), encoding="utf-8"
    )
    (local / "audit-phase").mkdir()
    (local / "audit-phase" / "manifest.md").write_text(
        PHASE_MANIFEST_MD.replace("id: impl-phase", "id: audit-phase").replace("{steps}\n", "  - check\n"),
        encoding="utf-8",
    )
    (local / "audit-phase" / "check.md").write_text(STEP_MD.format(id="check", agent=agent), encoding="utf-8")
    return project


def test_context_hands_a_referenced_step_document_to_the_matching_agent(tmp_path):
    project = _project_with_referenced_step(tmp_path)
    _start_bound_run(project)

    additional = _additional_context(_build(project))

    assert (
        "Project recipe step audit-phase/check (debugger), from .ccpr-local/phases/audit-phase/check.md:"
    ) in additional


def test_context_skips_a_referenced_step_of_another_agent(tmp_path):
    project = _project_with_referenced_step(tmp_path, agent="senior-developer")
    _start_bound_run(project)

    assert _build(project) == ""
