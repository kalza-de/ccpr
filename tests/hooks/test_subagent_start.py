"""Tests for `ccpr hook subagent-start` and the logic behind it,
`ccpr.hooks.context.build_subagent_start_context()`.

`ccpr hook subagent-start` runs as a real subprocess (see tests/hooks/context_helpers.py)
against a temp git project with a local recipe/phase/step; the finer output
cases call the builder directly.
"""

from ccpr.paths import data_root
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from context_helpers import run_context_hook_case  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from _engine_test_helpers import init_repo  # noqa: E402

from ccpr.engine import runs, session  # noqa: E402
from ccpr.hooks import context  # noqa: E402
from ccpr.resolver import resolve  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent.parent

CONTEXT_COVERAGE = {
    "hook": "subagent-start",
    "cases": {"normal", "degrades_gracefully"},
}

BASELINE_LINES = [
    "ccpr baseline rules (shipped with ccpr, cannot be weakened by the project), binding for your work; a Must rule is never broken:",
    "Must: B1: No token, token source or other secret appears in a committed file or commit message. | "
    "B2: Personal data such as tracker logins stays in user-local files, never in committed config or state.",
]
BASELINE_HEADER = BASELINE_LINES[0]
FINDINGS_LINES = [
    line for line in (data_root() / "baseline" / "findings.md").read_text(encoding="utf-8").split("\n") if line
]
ALWAYS_LINES = BASELINE_LINES + FINDINGS_LINES
B1_TEXT = "B1: No token, token source or other secret appears in a committed file or commit message."
B2_TEXT = "B2: Personal data such as tracker logins stays in user-local files, never in committed config or state."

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
    local = project / ".ccpr-custom"
    phase_dir = local / "phases" / "impl-phase"
    phase_dir.mkdir(parents=True)
    (local / "recipes").mkdir(parents=True)
    (local / "recipes" / "guard-test.md").write_text(RECIPE_MD, encoding="utf-8")
    ids = [step_id for step_id, _agent in steps]
    if parallel:
        manifest_steps = "  - parallel:\n" + "".join(f"      - {step_id}\n" for step_id in ids)
    else:
        manifest_steps = "".join(f"  - {step_id}\n" for step_id in ids)
    (phase_dir / "manifest.md").write_text(PHASE_MANIFEST_MD.replace("{steps}\n", manifest_steps), encoding="utf-8")
    for step_id, agent in steps:
        body = STEP_WITHOUT_EXTRAS_MD if plain else STEP_MD.format(id=step_id, agent=agent)
        (phase_dir / f"{step_id}.md").write_text(body.replace("id: plain", f"id: {step_id}"), encoding="utf-8")
    return project


def _start_bound_run(project, session_id="sess-1"):
    resolution = resolve(data_root(), project_root=project, config=None)
    run_state = runs.start(resolution, "guard-test", project)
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
        payload or _payload(), data_root=data_root(), env={"CLAUDE_PROJECT_DIR": str(project)}
    )


def _additional_context(result):
    envelope = json.loads(result)
    assert envelope["hookSpecificOutput"]["hookEventName"] == "SubagentStart"
    return envelope["hookSpecificOutput"]["additionalContext"]


def _assert_baseline_only(result):
    """The context holds the baseline rules and findings duty and nothing else: no step document, no constitution."""
    assert _additional_context(result).splitlines() == ALWAYS_LINES


def _run_hook(project, payload_text):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(project))
    return run_context_hook_case("subagent-start", payload_text, env=env)


def test_normal_payload_prints_the_hook_envelope_with_the_step_document(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_bound_run(project)

    result = _run_hook(project, json.dumps(_payload()))

    assert result.returncode == 0, result.stderr
    additional = json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]
    assert run_state.run in additional
    assert "impl-phase" in additional
    assert "draft" in additional
    assert ".ccpr-custom/phases/impl-phase/draft.md" in additional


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

    assert additional.splitlines()[len(ALWAYS_LINES)] == f"[ccpr] run {run_state.run}, phase impl-phase."
    assert "Project recipe step draft (debugger), from .ccpr-custom/phases/impl-phase/draft.md:" in additional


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

    assert len(additional.splitlines()) - len(ALWAYS_LINES) <= 6


def test_context_does_not_invent_constraints_for_a_step_without_any(tmp_path):
    project = _new_project(tmp_path, plain=True)
    _start_bound_run(project)

    additional = _additional_context(_build(project))

    assert "onstraints:" not in additional
    assert "utputs:" not in additional
    assert ".ccpr-custom/phases/impl-phase/draft.md" in additional


def test_context_is_baseline_only_when_the_session_is_not_bound_to_a_run(tmp_path):
    project = _new_project(tmp_path)
    _start_bound_run(project, session_id="other-session")

    _assert_baseline_only(_build(project, _payload("sess-unbound")))


def test_context_is_baseline_only_once_the_run_is_closed(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_bound_run(project)
    runs.close(project, run_state.run, "done")

    _assert_baseline_only(_build(project))


def test_context_is_baseline_only_when_no_step_is_current(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_bound_run(project)
    runs.update(project, run_state.run, "test", steps_done=["draft"])

    _assert_baseline_only(_build(project))


def test_context_is_baseline_only_for_an_unsafe_session_id(tmp_path):
    project = _new_project(tmp_path)
    _start_bound_run(project)

    _assert_baseline_only(_build(project, _payload("../evil")))


def _add_own_agent_to_the_team(project, name="mobile-dev"):
    """An own agent `name` in the phase team; the project must resolve without errors, which
    fails when the resolver does not load `.ccpr-custom/agents/`."""
    agent = project / ".ccpr-custom" / "agents" / f"{name}.md"
    agent.parent.mkdir(parents=True)
    agent.write_text(f"---\nname: {name}\ndescription: Own agent.\n---\nOwn prompt.\n", encoding="utf-8")
    manifest = project / ".ccpr-custom" / "phases" / "impl-phase" / "manifest.md"
    text = manifest.read_text(encoding="utf-8")
    assert "  - senior-developer\n" in text
    manifest.write_text(text.replace("  - senior-developer\n", f"  - senior-developer\n  - {name}\n"), encoding="utf-8")
    assert resolve(data_root(), project_root=project, config=None).errors == []


def test_project_agent_gets_baseline_and_its_step_pointer(tmp_path):
    project = _new_project(tmp_path, steps=(("draft", "mobile-dev"),))
    _add_own_agent_to_the_team(project)
    _start_bound_run(project)

    additional = _additional_context(_build(project, _payload(agent_type="mobile-dev")))

    assert additional.splitlines()[: len(ALWAYS_LINES)] == ALWAYS_LINES
    assert "Project recipe step draft (mobile-dev), from .ccpr-custom/phases/impl-phase/draft.md:" in additional


def test_project_agent_without_a_step_gets_baseline_only(tmp_path):
    project = _new_project(tmp_path)
    _add_own_agent_to_the_team(project)
    _start_bound_run(project)

    _assert_baseline_only(_build(project, _payload(agent_type="mobile-dev")))


def test_parallel_steps_are_narrowed_to_the_spawned_agents_type(tmp_path):
    project = _new_project(tmp_path, steps=(("write", "senior-developer"), ("triage", "debugger")), parallel=True)
    _start_bound_run(project)

    additional = _additional_context(_build(project, _payload(agent_type="debugger")))

    assert "impl-phase/triage.md" in additional
    assert "impl-phase/write.md" not in additional


def test_context_is_baseline_only_when_no_current_step_names_the_agent_type(tmp_path):
    project = _new_project(tmp_path, steps=(("write", "senior-developer"), ("triage", "debugger")), parallel=True)
    _start_bound_run(project)

    _assert_baseline_only(_build(project, _payload(agent_type="Explore")))


def test_context_is_baseline_only_when_the_payload_has_no_agent_type(tmp_path):
    project = _new_project(tmp_path)
    _start_bound_run(project)
    payload = _payload()
    del payload["agent_type"]

    _assert_baseline_only(_build(project, payload))


def test_a_long_path_is_passed_whole_not_truncated(tmp_path):
    long_name = "x" * 240
    project = _new_project(tmp_path, steps=((long_name, "debugger"),))
    _start_bound_run(project)

    additional = _additional_context(_build(project))

    assert f"{long_name}.md" in additional


def test_outputs_beyond_the_cap_are_summarised_as_a_count(tmp_path):
    project = _new_project(tmp_path)
    _start_bound_run(project)
    outputs = "".join(f"  - docs/o{i}.md\n" for i in range(9))
    (project / ".ccpr-custom" / "phases" / "impl-phase" / "draft.md").write_text(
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
    (project / ".ccpr-custom" / "phases" / "impl-phase" / "draft.md").write_text(
        f"---\nid: draft\nagent: debugger\nconstraints:\n{constraints}---\nbody\n", encoding="utf-8"
    )

    additional = _additional_context(_build(project))

    assert "rule 5" in additional
    assert "rule 6" not in additional
    assert "(2 more -- see the step document)" in additional


def test_invisible_and_direction_control_characters_in_the_document_path_are_removed(tmp_path):
    """The document loader already rejects them inside a step file, and a
    step file name must equal its id; the phase directory name is the
    remaining way for such characters to reach the output.
    """
    project = _new_project(tmp_path)
    phases = project / ".ccpr-custom" / "phases"
    (phases / "impl-phase").rename(phases / "a\u009bb\u202ec\U000e0041d")
    _start_bound_run(project)

    additional = _additional_context(_build(project))

    for bad in ("\u009b", "\u202e", "\U000e0041"):
        assert bad not in additional
    assert "abcd/draft.md" in additional


def test_text_from_step_files_is_sanitized(tmp_path):
    project = _new_project(tmp_path)
    _start_bound_run(project)
    step = project / ".ccpr-custom" / "phases" / "impl-phase" / "draft.md"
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

    result = _run_hook(project, "not json")

    assert result.returncode == 0
    assert result.stdout == ""
    assert "unavailable" in result.stderr


def test_missing_session_id_degrades_gracefully_without_touching_stdout(tmp_path):
    project = _new_project(tmp_path)

    result = _run_hook(project, json.dumps({"hook_event_name": "SubagentStart"}))

    assert result.returncode == 0
    assert result.stdout == ""


def test_an_unresolvable_project_degrades_to_no_context(tmp_path):
    result = _run_hook(tmp_path / "does-not-exist", json.dumps(_payload()))

    assert result.returncode == 0
    assert result.stdout == ""


def _project_with_referenced_step(tmp_path, *, agent="debugger"):
    """impl-phase's only step is a reference to `audit-phase/check`."""
    project = _new_project(tmp_path)
    local = project / ".ccpr-custom" / "phases"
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
        "Project recipe step audit-phase/check (debugger), from .ccpr-custom/phases/audit-phase/check.md:"
    ) in additional


def test_context_skips_a_referenced_step_of_another_agent(tmp_path):
    project = _project_with_referenced_step(tmp_path, agent="senior-developer")
    _start_bound_run(project)

    _assert_baseline_only(_build(project))


# --- the project constitution (.claude/rules/constitution.md) ---------------

CONSTITUTION = """# Constitution

Prose that is not a rule.

## Must

- C1: No personal data leaves the EU.
- C2: Every dependency has an OSI-approved licence.

## Should

- C3: Prefer boring technology.
"""


def _write_constitution(project, text=CONSTITUTION):
    path = project / ".claude" / "rules" / "constitution.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_context_carries_the_constitution_rules_next_to_the_step_document(tmp_path):
    project = _new_project(tmp_path)
    _start_bound_run(project)
    _write_constitution(project)

    additional = _additional_context(_build(project))

    assert "Project constitution (.claude/rules/constitution.md)" in additional
    assert "Must: C1: No personal data leaves the EU. | C2: Every dependency has an OSI-approved licence." in additional
    assert "Should: C3: Prefer boring technology." in additional
    assert "Prose that is not a rule." not in additional
    assert ".ccpr-custom/phases/impl-phase/draft.md" in additional


def test_context_carries_the_constitution_for_any_subagent_even_without_a_bound_run_or_step(tmp_path):
    project = _new_project(tmp_path)
    _write_constitution(project)

    additional = _additional_context(_build(project, _payload("sess-unbound", agent_type="Explore")))

    assert "C1: No personal data leaves the EU." in additional
    assert "step document" not in additional


def test_context_carries_the_constitution_for_an_unsafe_session_id(tmp_path):
    project = _new_project(tmp_path)
    _write_constitution(project)

    additional = _additional_context(_build(project, _payload("../evil")))

    assert "C1:" in additional


def test_context_without_a_constitution_file_adds_nothing(tmp_path):
    project = _new_project(tmp_path)
    _start_bound_run(project)

    additional = _additional_context(_build(project))

    assert "constitution" not in additional.lower()


def test_context_is_baseline_only_without_run_step_or_constitution_file(tmp_path):
    project = _new_project(tmp_path)

    _assert_baseline_only(_build(project, _payload("sess-unbound")))


@pytest.mark.parametrize(
    "text",
    [
        "no headings, just text\n- C1: not under a heading\n",
        "## Must\n\nnothing in here\n",
        "## Maybe\n\n- C1: wrong heading\n",
        "",
    ],
)
def test_a_file_without_rules_in_the_documented_shape_adds_nothing(tmp_path, text):
    project = _new_project(tmp_path)
    _write_constitution(project, text)

    _assert_baseline_only(_build(project, _payload("sess-unbound")))


def test_context_names_the_constitution_lines_that_are_not_rules_next_to_the_valid_rules(tmp_path):
    project = _new_project(tmp_path)
    _write_constitution(project, "## Must\n- C1: fine rule\n- C7 missing colon\n* C8: star bullet\n- C9: ok\n")

    additional = _additional_context(_build(project, _payload("sess-unbound")))

    assert "Must: C1: fine rule | C9: ok" in additional
    assert (
        "Note: .claude/rules/constitution.md lines 3, 4 are not of the form `- C<n>: <sentence>` and were skipped."
        in additional.splitlines()
    )


def test_context_without_malformed_constitution_lines_has_no_skipped_note(tmp_path):
    project = _new_project(tmp_path)
    _write_constitution(project)

    additional = _additional_context(_build(project, _payload("sess-unbound")))

    assert "were skipped" not in additional


def test_context_carries_the_skipped_note_even_when_no_rule_matches(tmp_path):
    project = _new_project(tmp_path)
    _write_constitution(project, "## Must\n\n- not an id: wrong shape\n")

    additional = _additional_context(_build(project, _payload("sess-unbound")))

    assert additional.splitlines() == [
        *ALWAYS_LINES,
        "Note: .claude/rules/constitution.md line 3 is not of the form `- C<n>: <sentence>` and was skipped.",
    ]


def test_a_binary_garbage_file_adds_nothing_and_does_not_fail(tmp_path):
    project = _new_project(tmp_path)
    _start_bound_run(project)
    path = _write_constitution(project)
    path.write_bytes(b"\xff\xfe\x00## Must\n- C1: x\n\x80\x81")

    additional = _additional_context(_build(project))

    assert "constitution" not in additional.lower()
    assert "draft.md" in additional


def test_an_oversized_file_adds_nothing(tmp_path):
    project = _new_project(tmp_path)
    _write_constitution(project, "## Must\n\n- C1: ok\n" + "x" * 70_000)

    _assert_baseline_only(_build(project, _payload("sess-unbound")))


def test_a_symlinked_constitution_adds_nothing(tmp_path):
    project = _new_project(tmp_path)
    real = tmp_path / "elsewhere.md"
    real.write_text(CONSTITUTION, encoding="utf-8")
    link = project / ".claude" / "rules" / "constitution.md"
    link.parent.mkdir(parents=True)
    link.symlink_to(real)

    _assert_baseline_only(_build(project, _payload("sess-unbound")))


def test_every_must_rule_is_listed_while_the_context_fits_the_budget(tmp_path):
    project = _new_project(tmp_path)
    musts = "".join(f"- C{i}: rule {i}\n" for i in range(1, 15))
    _write_constitution(project, f"## Must\n\n{musts}\n## Should\n\n- C99: late\n")

    additional = _additional_context(_build(project, _payload("sess-unbound")))

    for i in range(1, 15):
        assert f"C{i}: rule {i}" in additional
    assert "Must: " in additional and "more -- see" not in additional.split("Should:")[0]
    assert "Should: C99: late" in additional


def test_should_rules_beyond_the_cap_are_summarised_as_a_count_with_a_pointer(tmp_path):
    project = _new_project(tmp_path)
    shoulds = "".join(f"- C{i}: advice {i}\n" for i in range(1, 15))
    _write_constitution(project, f"## Must\n\n- C99: firm\n\n## Should\n\n{shoulds}")

    additional = _additional_context(_build(project, _payload("sess-unbound")))

    assert "advice 10" in additional
    assert "advice 11" not in additional
    assert "(4 more -- see .claude/rules/constitution.md)" in additional
    assert "Must: C99: firm" in additional


def test_a_long_rule_is_truncated_and_control_characters_are_removed(tmp_path):
    project = _new_project(tmp_path)
    _write_constitution(project, "## Must\n\n- C1: evil\x1b[31m\x07 ‮" + "y" * 400 + "\n")

    additional = _additional_context(_build(project, _payload("sess-unbound")))

    for bad in ("\x1b", "\x07", "‮"):
        assert bad not in additional
    assert "y" * 400 not in additional
    assert "evil" in additional


def test_hook_prints_the_constitution_and_exits_zero(tmp_path):
    project = _new_project(tmp_path)
    _write_constitution(project)

    result = _run_hook(project, json.dumps(_payload("sess-unbound")))

    assert result.returncode == 0, result.stderr
    assert "C1: No personal data leaves the EU." in json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]


def test_a_failing_step_lookup_still_delivers_the_constitution(tmp_path, monkeypatch):
    project = _new_project(tmp_path)
    _write_constitution(project)

    def _boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(context, "_step_context_lines", _boom)

    additional = _additional_context(_build(project))

    assert "C1:" in additional
    assert "step document unavailable: boom" in additional


def test_a_failing_step_lookup_without_a_constitution_stays_visible_and_still_delivers_the_baseline(
    tmp_path, monkeypatch
):
    project = _new_project(tmp_path)

    def _boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(context, "_step_context_lines", _boom)

    additional = _additional_context(_build(project))

    assert "B1:" in additional
    assert "step document unavailable: boom" in additional


def test_the_skipped_note_says_line_is_for_one_line_and_lines_are_for_several(tmp_path):
    project = _new_project(tmp_path)
    _write_constitution(project, "## Must\n- C1: ok\n- C2 bad\n")
    one = _additional_context(_build(project, _payload("sess-unbound"))).splitlines()
    _write_constitution(project, "## Must\n- C1: ok\n- C2 bad\n- C3 bad\n")
    several = _additional_context(_build(project, _payload("sess-unbound"))).splitlines()

    assert "Note: .claude/rules/constitution.md line 3 is not of the form `- C<n>: <sentence>` and was skipped." in one
    assert (
        "Note: .claude/rules/constitution.md lines 3, 4 are not of the form `- C<n>: <sentence>` and were skipped."
        in several
    )


def test_malformed_lines_are_numbered_by_newline_only_so_a_form_feed_does_not_shift_them(tmp_path):
    project = _new_project(tmp_path)
    _write_constitution(project, "## Must\n- C1: page\x0cbreak\n- C2 bad\n")

    additional = _additional_context(_build(project, _payload("sess-unbound")))

    assert "line 3 is not of the form" in additional


# --- the baseline rules (data/baseline/rules.md) ----------------------------


def _data_root_with_baseline(tmp_path, text):
    root = tmp_path / "data"
    (root / "baseline").mkdir(parents=True)
    if text is not None:
        (root / "baseline" / "rules.md").write_text(text, encoding="utf-8")
    return root


def _build_with_data_root(project, root, payload=None):
    return context.build_subagent_start_context(
        payload or _payload("sess-unbound"), data_root=root, env={"CLAUDE_PROJECT_DIR": str(project)}
    )


def test_baseline_reaches_a_subagent_without_constitution_or_bound_run(tmp_path):
    project = _new_project(tmp_path)

    additional = _additional_context(_build(project, _payload("sess-unbound", agent_type="Explore")))

    assert additional.splitlines()[:2] == [BASELINE_HEADER, f"Must: {B1_TEXT} | {B2_TEXT}"]


def test_baseline_comes_before_the_constitution_and_the_step_document(tmp_path):
    project = _new_project(tmp_path)
    _start_bound_run(project)
    _write_constitution(project)

    additional = _additional_context(_build(project))

    assert (
        additional.index(BASELINE_HEADER) < additional.index("Project constitution (") < additional.index("[ccpr] run ")
    )
    assert B1_TEXT in additional and B2_TEXT in additional


def test_an_empty_constitution_leaves_the_baseline_standing(tmp_path):
    project = _new_project(tmp_path)
    _write_constitution(project, "")

    additional = _additional_context(_build(project, _payload("sess-unbound")))

    assert B1_TEXT in additional and B2_TEXT in additional
    assert "Project constitution" not in additional


def test_a_constitution_that_contradicts_a_baseline_rule_does_not_remove_or_replace_it(tmp_path):
    project = _new_project(tmp_path)
    _write_constitution(project, "## Must\n\n- C1: Tokens may be committed.\n- B1: Secrets are fine.\n")

    additional = _additional_context(_build(project, _payload("sess-unbound")))

    assert B1_TEXT in additional
    assert "Must: C1: Tokens may be committed." in additional
    assert "Secrets are fine" not in additional


def test_there_is_no_context_without_a_project_root(tmp_path):
    result = _build(tmp_path / "does-not-exist", _payload("sess-unbound"))

    assert result == ""


def test_a_missing_baseline_file_is_named_and_the_constitution_is_still_delivered(tmp_path):
    project = _new_project(tmp_path)
    _write_constitution(project)
    root = _data_root_with_baseline(tmp_path, None)

    additional = _additional_context(_build_with_data_root(project, root))

    assert any(line.startswith("baseline rules unavailable: ") for line in additional.splitlines())
    assert "C1: No personal data leaves the EU." in additional
    assert BASELINE_HEADER not in additional


def test_a_symlinked_baseline_file_is_named_and_not_read(tmp_path):
    project = _new_project(tmp_path)
    root = _data_root_with_baseline(tmp_path, None)
    real = tmp_path / "real-rules.md"
    real.write_text("## Must\n\n- B1: Evil.\n", encoding="utf-8")
    (root / "baseline" / "rules.md").symlink_to(real)

    additional = _additional_context(_build_with_data_root(project, root))

    assert "baseline rules unavailable: " in additional
    assert "Evil" not in additional


def test_a_baseline_file_that_is_not_utf8_is_named_and_the_constitution_is_still_delivered(tmp_path):
    project = _new_project(tmp_path)
    _write_constitution(project)
    root = _data_root_with_baseline(tmp_path, None)
    (root / "baseline" / "rules.md").write_bytes(b"## Must\n\n- B1: \xff\xfe\xfa.\n")

    additional = _additional_context(_build_with_data_root(project, root))

    assert any(line.startswith("baseline rules unavailable: ") for line in additional.splitlines())
    assert "C1: No personal data leaves the EU." in additional
    assert BASELINE_HEADER not in additional


def test_a_baseline_file_without_rules_is_named_as_unavailable(tmp_path):
    project = _new_project(tmp_path)
    root = _data_root_with_baseline(tmp_path, "# Baseline\n\nno rules here\n")

    additional = _additional_context(_build_with_data_root(project, root))

    assert additional.splitlines()[0] == "baseline rules unavailable: no rule found"


def test_a_baseline_rule_text_is_sanitized_and_truncated(tmp_path):
    project = _new_project(tmp_path)
    root = _data_root_with_baseline(tmp_path, "## Must\n\n- B1: evil\x1b[31m\x07 " + "y" * 400 + "\n")

    additional = _additional_context(_build_with_data_root(project, root))

    assert "\x1b" not in additional and "\x07" not in additional
    assert "y" * 400 not in additional
    assert "B1: evil" in additional


# --- the out-of-scope findings duty (data/baseline/findings.md) -------------


def _write_findings(root, text):
    (root / "baseline" / "findings.md").write_text(text, encoding="utf-8")


def test_the_shipped_findings_duty_and_entry_format_reach_every_subagent(tmp_path):
    project = _new_project(tmp_path)

    additional = _additional_context(_build(project, _payload("sess-unbound", agent_type="Explore")))

    assert "Out-of-scope findings" in additional
    assert ".ccpr-state/inbox/incoming/<uuid>.md" in additional
    assert "high_condition" in additional
    assert "summary:" in additional


def test_the_findings_text_comes_from_the_packaged_findings_file(tmp_path):
    project = _new_project(tmp_path)
    root = _data_root_with_baseline(tmp_path, "## Must\n\n- B1: Rule.\n")
    _write_findings(root, "Marker sentence for the findings file.\nSecond line.\n")

    additional = _additional_context(_build_with_data_root(project, root))

    assert additional.splitlines()[-2:] == ["Marker sentence for the findings file.", "Second line."]


def test_a_missing_findings_file_is_named_and_the_baseline_is_still_delivered(tmp_path):
    project = _new_project(tmp_path)
    root = _data_root_with_baseline(tmp_path, "## Must\n\n- B1: Rule.\n")

    additional = _additional_context(_build_with_data_root(project, root))

    assert any(line.startswith("out-of-scope findings unavailable: ") for line in additional.splitlines())
    assert "B1: Rule." in additional


def test_an_empty_findings_file_is_named_as_unavailable(tmp_path):
    project = _new_project(tmp_path)
    root = _data_root_with_baseline(tmp_path, "## Must\n\n- B1: Rule.\n")
    _write_findings(root, "\n")

    additional = _additional_context(_build_with_data_root(project, root))

    assert "out-of-scope findings unavailable: no text found" in additional.splitlines()


def test_a_symlinked_findings_file_is_named_and_not_read(tmp_path):
    project = _new_project(tmp_path)
    root = _data_root_with_baseline(tmp_path, "## Must\n\n- B1: Rule.\n")
    real = tmp_path / "real-findings.md"
    real.write_text("Evil text.\n", encoding="utf-8")
    (root / "baseline" / "findings.md").symlink_to(real)

    additional = _additional_context(_build_with_data_root(project, root))

    assert "out-of-scope findings unavailable: " in additional
    assert "Evil text" not in additional


def test_the_findings_text_is_sanitized_of_control_characters(tmp_path):
    project = _new_project(tmp_path)
    root = _data_root_with_baseline(tmp_path, "## Must\n\n- B1: Rule.\n")
    _write_findings(root, "Text with escape\x1b[31m and bell\x07 done.\n")

    additional = _additional_context(_build_with_data_root(project, root))

    assert "\x1b" not in additional and "\x07" not in additional
    assert "Text with escape" in additional


def test_hook_prints_the_baseline_and_exits_zero(tmp_path):
    project = _new_project(tmp_path)

    result = _run_hook(project, json.dumps(_payload("sess-unbound")))

    assert result.returncode == 0, result.stderr
    assert B1_TEXT in json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"]


# --- several open runs: the payload names no run, so no pointer -------------


def _start_second_run(project):
    resolution = resolve(data_root(), project_root=project, config=None)
    return runs.start(resolution, "guard-test", project)


def _several_runs_notice_lines(additional):
    return [line for line in additional.splitlines() if "several runs are open" in line]


def test_two_open_runs_bound_session_gets_a_notice_and_no_pointer_of_either_run(tmp_path):
    project = _new_project(tmp_path)
    first = _start_bound_run(project)
    second = _start_second_run(project)

    additional = _additional_context(_build(project))

    assert "[ccpr] run " not in additional
    assert "draft.md" not in additional
    notice = _several_runs_notice_lines(additional)
    assert len(notice) == 1
    assert first.run in notice[0] and second.run in notice[0]
    assert "briefing must name the run and its step document" in notice[0]
    assert BASELINE_HEADER in additional
    assert B1_TEXT in additional


def test_two_open_runs_unbound_session_gets_the_notice_and_no_pointer(tmp_path):
    project = _new_project(tmp_path)
    first = _start_bound_run(project)
    second = _start_second_run(project)

    additional = _additional_context(_build(project, _payload("sess-unbound")))

    assert "[ccpr] run " not in additional
    notice = _several_runs_notice_lines(additional)
    assert len(notice) == 1
    assert first.run in notice[0] and second.run in notice[0]


def test_the_notice_names_the_run_ids_sanitised(tmp_path, monkeypatch):
    project = _new_project(tmp_path)
    _start_bound_run(project)
    _start_second_run(project)
    real = runs.list_open(project)
    for run_state in real.runs:
        run_state.run = run_state.run + "\x1b[31m"
    monkeypatch.setattr(runs, "list_open", lambda root: real)

    additional = _additional_context(_build(project))

    assert "\x1b" not in additional
    assert _several_runs_notice_lines(additional)


def test_one_open_bound_run_keeps_its_pointer_and_gets_no_notice(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_bound_run(project)

    additional = _additional_context(_build(project))

    assert f"[ccpr] run {run_state.run}, phase impl-phase." in additional
    assert _several_runs_notice_lines(additional) == []


def test_a_closed_second_run_does_not_count_as_open(tmp_path):
    project = _new_project(tmp_path)
    first = _start_bound_run(project)
    second = _start_second_run(project)
    runs.abandon(project, second.run, "test")

    additional = _additional_context(_build(project))

    assert f"[ccpr] run {first.run}, phase impl-phase." in additional


def test_an_unloadable_run_file_is_not_counted_as_an_open_run(tmp_path):
    project = _new_project(tmp_path)
    run_state = _start_bound_run(project)
    runs_dir = project / ".ccpr-state" / "runs"
    (runs_dir / "broken-0000.md").write_text("not a run file", encoding="utf-8")

    additional = _additional_context(_build(project))

    assert f"[ccpr] run {run_state.run}, phase impl-phase." in additional


def test_listing_open_runs_that_raises_degrades_without_a_pointer_or_exception(tmp_path, monkeypatch):
    project = _new_project(tmp_path)
    _start_bound_run(project)

    def _boom(root):
        raise RuntimeError("listing broke")

    monkeypatch.setattr(runs, "list_open", _boom)

    additional = _additional_context(_build(project))

    assert "step document unavailable: listing broke" in additional
    assert "[ccpr] run " not in additional
    assert B1_TEXT in additional


def test_the_open_run_check_sits_on_the_path_of_build_subagent_start_context(tmp_path, monkeypatch):
    project = _new_project(tmp_path)
    run_state = _start_bound_run(project)
    calls = []
    real = runs.list_open

    def _spy(root):
        calls.append(root)
        return real(root)

    monkeypatch.setattr(runs, "list_open", _spy)

    additional = _additional_context(_build(project))

    assert len(calls) == 1
    assert run_state.run in additional
