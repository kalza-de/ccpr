"""Tests for the team guard's pure allowed-set computation
(`ccpr.hooks.team.allowed_agents`) and its `decide()` orchestration
against real temp git projects. See tests/hooks/test_team_guard.py for
the subprocess-level GUARD_COVERAGE tests -- this module
exercises the same logic directly, without paying for a subprocess per
case, so the decision matrix itself is cheap to test exhaustively.
"""

from ccpr.paths import data_root
import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "hooks"))
from _engine_test_helpers import init_repo  # noqa: E402
from helpers import add_own_agents, new_project, start_run  # noqa: E402

from ccpr.engine import flow, gitops, session
from ccpr.engine.gate import phase_criteria
from ccpr.hooks.team import CORE_PACK, allowed_agents, decide
from ccpr.schema.agent import CLAUDE_CODE_BUILTIN_AGENTS
from ccpr.resolver import ResolvedPhaseEntry, ResolvedRecipe, Source
from ccpr.schema.criteria import ManualCriterion, ReviewCriterion
from ccpr.schema.phase import PhaseManifest
from ccpr.schema.recipe import PhaseEntry, Recipe, WorkItemPolicy
from ccpr.schema.run import RunState


def _phase_manifest(phase_id, *, team, gate_by=None, exit_criteria=None):
    return PhaseManifest(
        id=phase_id,
        title=phase_id.title(),
        tags=[],
        team=team,
        inputs=[],
        outputs=[],
        steps=[],
        exit=exit_criteria or [ManualCriterion(type="manual", check="done")],
        gate_by=gate_by,
    )


def _resolved_recipe(phase_id, *, team, gate_by=None, exit_criteria=None, dod=None):
    manifest = _phase_manifest(phase_id, team=team, gate_by=gate_by, exit_criteria=exit_criteria)
    recipe = Recipe(
        id="fixture-recipe",
        version=1,
        title="Fixture",
        summary="fixture recipe",
        work_item=WorkItemPolicy(mode="none"),
        phases=[PhaseEntry(use=phase_id)],
        dod=dod,
    )
    entry = ResolvedPhaseEntry(
        use=phase_id,
        manifest=manifest,
        steps=[],
        step_groups=[],
        team=team,
        gate_by=gate_by,
        outcomes=None,
        repeat=None,
    )
    return ResolvedRecipe(
        recipe=recipe, source=Source("ccpr", "ccpr", Path("/dev/null")), path=Path("/dev/null"), phases=[entry]
    )


def _allowed(resolved, phase_id, *, dod_due):
    entry = resolved.entry(phase_id)
    return allowed_agents(resolved, entry, dod_due=dod_due, criteria=phase_criteria(None, entry, None))


def _run_state(phase_id, *, gate_passed=False):
    return RunState(
        run="fixture-recipe-0001",
        status="open",
        recipe="fixture-recipe",
        recipe_version=1,
        ccpr_ref="deadbeef",
        phase=phase_id,
        iteration=0,
        gate_attempts=0,
        decisions=[],
        gate_passed=gate_passed,
    )


def test_core_pack_is_always_allowed_even_with_an_empty_team():
    resolved = _resolved_recipe("impl", team=[])
    run_state = _run_state("impl")

    allowed = _allowed(resolved, run_state.phase, dod_due=False)

    assert CORE_PACK <= allowed


def test_core_pack_includes_the_builtin_read_only_agents():
    """Explore and claude-code-guide (IC-20) are read-only Claude Code
    built-ins added to the core pack -- see ccpr.hooks.team's module
    docstring for the verified exact subagent_type strings. Other
    built-ins (general-purpose, Plan, statusline-setup, ...) stay out.
    """
    assert {"project-guide", "wingman", "Explore", "claude-code-guide"} <= CORE_PACK
    assert "general-purpose" not in CORE_PACK


def test_core_pack_builtins_are_all_in_the_project_agent_reserved_names():
    shipped_names = {"project-guide", "wingman"}

    assert CORE_PACK - shipped_names <= CLAUDE_CODE_BUILTIN_AGENTS


def test_effective_team_members_are_allowed():
    resolved = _resolved_recipe("impl", team=["debugger", "senior-developer"])
    run_state = _run_state("impl")

    allowed = _allowed(resolved, run_state.phase, dod_due=False)

    assert "debugger" in allowed
    assert "senior-developer" in allowed


def test_agent_outside_team_core_pack_and_judges_is_not_allowed():
    resolved = _resolved_recipe("impl", team=["debugger"])
    run_state = _run_state("impl")

    allowed = _allowed(resolved, run_state.phase, dod_due=False)

    assert "pentester" not in allowed


def test_phase_gate_by_judge_is_allowed_even_when_not_on_the_team():
    resolved = _resolved_recipe("impl", team=["debugger"], gate_by="code-reviewer")
    run_state = _run_state("impl")

    allowed = _allowed(resolved, run_state.phase, dod_due=False)

    assert "code-reviewer" in allowed


def test_phase_review_exit_criterion_judge_is_allowed_even_when_not_on_the_team():
    resolved = _resolved_recipe(
        "impl",
        team=["debugger"],
        exit_criteria=[ReviewCriterion(type="review", by="qa-tester", check="looks good")],
    )
    run_state = _run_state("impl")

    allowed = _allowed(resolved, run_state.phase, dod_due=False)

    assert "qa-tester" in allowed


def test_dod_judges_are_excluded_when_dod_is_not_due():
    resolved = _resolved_recipe(
        "impl",
        team=["debugger"],
        dod=[ReviewCriterion(type="review", by="security-master", check="dod check")],
    )
    run_state = _run_state("impl", gate_passed=False)

    allowed = _allowed(resolved, run_state.phase, dod_due=False)

    assert "security-master" not in allowed


def test_dod_judges_are_included_when_dod_is_due():
    resolved = _resolved_recipe(
        "impl",
        team=["debugger"],
        dod=[ReviewCriterion(type="review", by="security-master", check="dod check")],
    )
    run_state = _run_state("impl", gate_passed=True)

    allowed = _allowed(resolved, run_state.phase, dod_due=True)

    assert "security-master" in allowed


def test_dod_due_matches_flow_next_action_classification():
    """Sanity cross-check against the real flow engine (not
    reimplemented here): a gate-passed, last-phase, no-outcome run
    state is exactly what flow.next_action() reports as DodDue.
    """
    resolved = _resolved_recipe("impl", team=["debugger"])
    run_state = _run_state("impl", gate_passed=True)

    assert isinstance(flow.next_action(resolved, run_state), flow.DodDue)


# --- decide()'s project-root resolution: $CLAUDE_PROJECT_DIR, then payload.cwd ---


def test_decide_falls_back_to_payload_cwd_when_claude_project_dir_is_unset(tmp_path):
    """`project_root_from_payload()` prefers `$CLAUDE_PROJECT_DIR` but falls
    back to the payload's own `cwd` when that env var is absent -- the
    module docstring says this path "is not exercised during ordinary
    Claude Code operation", which is exactly why it needs a direct
    test: every other test in this module supplies `CLAUDE_PROJECT_DIR`
    explicitly. A core-pack subagent needs no bound run, so it's the
    cheapest way to reach this branch and observe its effect (a
    non-`None` project root that resolves to a real git repo).
    """
    project_root = init_repo(tmp_path / "project")
    payload = {
        "session_id": "sess-cwd-fallback",
        "hook_event_name": "PreToolUse",
        "tool_name": "Task",
        "tool_input": {"subagent_type": "project-guide"},
        "cwd": str(project_root),
    }

    result = decide(payload, data_root=data_root(), env={})

    assert result.allowed
    assert "core pack" in result.reason


def test_decide_denies_when_neither_claude_project_dir_nor_cwd_is_available():
    payload = {
        "session_id": "sess-no-root",
        "hook_event_name": "PreToolUse",
        "tool_name": "Task",
        "tool_input": {"subagent_type": "project-guide"},
    }

    result = decide(payload, data_root=data_root(), env={})

    assert not result.allowed
    assert "could not determine the project root" in result.reason


def _payload_for_stale_binding(project_root, subagent_type):
    sessions_dir = gitops.common_dir(project_root) / "ccpr" / "sessions"
    sessions_dir.mkdir(parents=True, exist_ok=True)
    (sessions_dir / "sess-stale").write_text("bugfix-abcd")
    return {
        "session_id": "sess-stale",
        "hook_event_name": "PreToolUse",
        "tool_name": "Task",
        "tool_input": {"subagent_type": subagent_type},
        "cwd": str(project_root),
    }


def test_decide_treats_a_binding_to_a_missing_run_file_as_unbound_for_a_non_core_agent(tmp_path):
    """A teammate closed the run and you pulled: same answer as with no binding."""
    project_root = init_repo(tmp_path / "project")
    payload = _payload_for_stale_binding(project_root, "senior-developer")

    result = decide(payload, data_root=data_root(), env={})

    assert not result.allowed
    assert "no run is bound to this session" in result.reason
    assert (gitops.common_dir(project_root) / "ccpr" / "sessions" / "sess-stale").exists()


def test_decide_allows_a_core_pack_agent_with_a_binding_to_a_missing_run_file(tmp_path):
    project_root = init_repo(tmp_path / "project")
    payload = _payload_for_stale_binding(project_root, "project-guide")

    assert decide(payload, data_root=data_root(), env={}).allowed


# --- own agents (`.ccpr-custom/agents/`) reach the guard through the resolver ---


def _bound_project_with_own_agents(tmp_path, *, in_team, unlisted):
    project = new_project(tmp_path)
    add_own_agents(project, in_team=in_team, unlisted=unlisted)
    run_state = start_run(project)
    session.bind(project, "sess-own", run_state.run)
    return project


def _agent_payload(project, subagent_type):
    return {
        "session_id": "sess-own",
        "hook_event_name": "PreToolUse",
        "tool_name": "Agent",
        "tool_input": {"subagent_type": subagent_type},
        "cwd": str(project),
    }


def test_decide_allows_a_project_agent_in_the_phase_team(tmp_path):
    project = _bound_project_with_own_agents(tmp_path, in_team=("mobile-dev",), unlisted=())

    result = decide(_agent_payload(project, "mobile-dev"), data_root=data_root(), env={})

    assert result.allowed, result.reason


def test_decide_blocks_a_project_agent_not_in_the_phase_team(tmp_path):
    project = _bound_project_with_own_agents(tmp_path, in_team=("mobile-dev",), unlisted=("tax-adviser",))

    result = decide(_agent_payload(project, "tax-adviser"), data_root=data_root(), env={})

    assert not result.allowed
    assert "'tax-adviser' is not allowed" in result.reason
