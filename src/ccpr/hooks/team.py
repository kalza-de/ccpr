"""Team guard: restricts which subagents may be started, based on the run bound
to the calling session and where it stands in its recipe.

All agents stay installed (`.claude/agents/*.md`); this guard only gates which
may be started right now. See docs/adr/0005-team-mcp-guards-and-context-hooks.md.

The subagent-launch tool is `Agent`, with the requested subagent in
`tool_input.subagent_type` (verified against
https://code.claude.com/docs/en/sub-agents and .../hooks). `src/ccpr/data/hooks/registry.yml`
registers the guard under `matcher: "Agent|Task"` because no doc shows a
concrete `Agent` payload; `decide()` allows any other tool untouched.

Allowed set (one function, `allowed_agents()`):

    core pack
    UNION the effective team of the run's current phase
    UNION that phase's judges (manifest `gate_by` + `by` of every `review`
          criterion of the phase's gate, as `engine.gate.phase_criteria()` lists
          them: the manifest `exit` criteria and the criteria of the
          `regulatory` packs of `ccpr.config.yml` whose tags match the phase)
    UNION, only when the definition of done is due (`flow.next_action()` returns
          `DodDue`), the DoD judges (`by` of every `review` dod criterion)

A bound run whose `ccpr.config.yml` is invalid, or one of whose `regulatory`
packs is unknown or invalid, blocks every subagent, core pack included, naming
the cause: the gate refuses the same state, so no judge could finish the phase.
The check comes before any allow; it does not hinder repairing the file.

No bound run: core pack only. A missing `subagent_type` and every inconsistency
in finding the bound run's phase (the full list is in `ccpr.hooks.bound_phase`)
is a blocking `Decision`; anything unanticipated is turned into a block by
`run_guard()`. The module only reads state, never writes.

Project root: `ccpr.hooks.payload.project_root_from_payload()` -- the main
checkout of the git repository containing `$CLAUDE_PROJECT_DIR`, else the
payload's `cwd`, so a subdirectory or a linked worktree finds the project's
bindings. When no root can be determined (nothing given, not a git repository,
a submodule) the guard blocks.

Trust model: the run file is trusted as read. A deny rule denies writes
to `.ccpr-state/runs/**`; `ccpr.engine.integrity` (called from
`runs.load_run()`) only warns about a hand-edited file.
`decide()` never reads the caller (`get_agent_type()`): the allowed set depends
only on session, run and phase, so the guard's value rests on the run file being
trustworthy.
"""

from ..engine import flow, gate
from ..schema.criteria import ReviewCriterion
from .bound_phase import BoundPhaseBlock, load_bound_phase
from .harness import Decision
from .payload import get_tool_input, get_tool_name
from ..text_safety import sanitize_for_terminal

# Agents every phase may start. `Explore` and `claude-code-guide` are Claude
# Code's read-only built-in agent types (case-sensitive, verified against
# https://code.claude.com/docs/en/sub-agents). No recipe can list another built-in
# (`general-purpose`, `Plan`, ...): the resolver refuses it as an unknown agent, so
# the guard blocks it; a new role comes through an own agent.
CORE_PACK = frozenset({"project-guide", "wingman", "Explore", "claude-code-guide"})

# Both matcher alternatives on this guard (see the module docstring).
SUBAGENT_TOOL_NAMES = frozenset({"Agent", "Task"})


def _review_judges(criteria):
    return {c.by for c in (criteria or []) if isinstance(c, ReviewCriterion)}


def allowed_agents(resolved_recipe, entry, *, dod_due, criteria):
    """The subagent names allowed to start right now in the phase `entry` of
    `resolved_recipe` (module docstring has the union rule). `criteria` is
    `gate.phase_criteria()` of the phase.
    """
    allowed = set(CORE_PACK)
    allowed.update(entry.team)
    if entry.gate_by:
        allowed.add(entry.gate_by)
    allowed.update(_review_judges([criterion for _, criterion, _ in criteria]))

    if dod_due:
        allowed.update(_review_judges(resolved_recipe.recipe.dod))

    return allowed


def _config_block(reason, way_out):
    return Decision.block(
        sanitize_for_terminal(f"{reason}; every subagent of the bound run is blocked until it is repaired: {way_out}")
    )


def _phase_criteria_or_block(bound):
    """`(criteria, None)` of the bound phase, or `(None, Decision)` when the config or a regulatory pack
    the gate would load is invalid (the engine refuses the same state).
    """
    config_load = bound.config_load
    if config_load.error:
        return None, _config_block(config_load.error, "repair or restore ccpr.config.yml")
    try:
        return gate.phase_criteria(bound.resolution, bound.entry, config_load.config), None
    except gate.UnknownRegulatoryPackError as exc:
        way_out = "repair the pack file or the `regulatory` list in ccpr.config.yml"
        return None, _config_block(str(exc), way_out)


def decide(payload, *, data_root, env):
    """The guard's `decide()`, closed over the caller's `data_root` and
    `env` (normally `os.environ`).
    """
    tool_name = get_tool_name(payload)
    if tool_name not in SUBAGENT_TOOL_NAMES:
        return Decision.allow(f"tool {tool_name!r} is not a subagent-launch call")

    subagent_type = get_tool_input(payload).get("subagent_type")
    if tool_name == "Task" and subagent_type is None:
        # `Task` is on the matcher but not confirmed as a subagent launcher and
        # can legitimately carry no `subagent_type`; blocking it would deny
        # ordinary Task usage. `Agent` requires it, so the carve-out is Task-only.
        return Decision.allow("tool_input has no subagent_type -- not a subagent launch")
    if not isinstance(subagent_type, str) or not subagent_type:
        return Decision.block(
            "tool_input.subagent_type is missing or not a non-empty string -- refusing to "
            "start an unidentified subagent"
        )

    try:
        bound = load_bound_phase(payload, data_root=data_root, env=env)
    except BoundPhaseBlock as exc:
        return Decision.block(str(exc))

    if bound is None:
        if subagent_type in CORE_PACK:
            return Decision.allow(f"{subagent_type!r} is in the core pack (no run bound to this session)")
        return Decision.block(
            f"{subagent_type!r} is not allowed: no run is bound to this session -- start or "
            f"select a run first (core pack only: {sorted(CORE_PACK)})"
        )

    criteria, config_block = _phase_criteria_or_block(bound)
    if config_block is not None:
        return config_block

    run_state = bound.run_state
    try:
        action = flow.next_action(bound.resolved, run_state)
    except flow.IllegalStateError as exc:
        return Decision.block(f"could not compute run {run_state.run!r}'s next action: {exc}")

    allowed = allowed_agents(bound.resolved, bound.entry, dod_due=isinstance(action, flow.DodDue), criteria=criteria)

    phase = run_state.phase
    if subagent_type in allowed:
        return Decision.allow(f"{subagent_type!r} is allowed in phase {phase!r} (allowed: {sorted(allowed)})")

    message = f"{subagent_type!r} is not allowed in phase {phase!r}; allowed subagents: {sorted(allowed)}"
    if not isinstance(action, flow.DodDue) and subagent_type in allowed_agents(
        bound.resolved, bound.entry, dod_due=True, criteria=criteria
    ):
        message += "; DoD judges are allowed only once the definition of done is due (`ccpr next` says so)"
    return Decision.block(message)
