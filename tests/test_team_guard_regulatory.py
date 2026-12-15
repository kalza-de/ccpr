"""The team guard and the gate agree on who may judge a phase: the judges of the
regulatory pack criteria that `ccpr gate` adds to a phase may start while the phase
runs, and an invalid `ccpr.config.yml` or regulatory pack blocks every subagent of a
bound run, naming the cause.

Real shipped recipes, phases, agents and packs; the project is a throwaway one built
through the CLI, the run stands at the due `change-build` gate.
"""

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "hooks"))
from _cli_engine_test_helpers import SHIPPED_DATA_ROOT, make_project, run_ccpr, run_step_done  # noqa: E402
from helpers import run_guard_case  # noqa: E402

from ccpr.engine import gate, session  # noqa: E402
from ccpr.hooks import team  # noqa: E402
from ccpr.paths import data_root  # noqa: E402
from ccpr.resolver import resolve, resolve_project  # noqa: E402
from ccpr.schema.config import ProjectConfig, WorkItemsConfig  # noqa: E402
from ccpr.schema.criteria import ReviewCriterion  # noqa: E402

SESSION = "sess-regulatory"
CONFIG_PATH = "ccpr.config.yml"
BOTH_PACKS = ["gdpr", "accessibility"]
CORE_AGENT = "project-guide"
TEAM_AGENT = "senior-developer"

OWN_PACK = """\
---
id: own
title: Own pack
criteria:
  - tags: [implementation]
    criterion:
      type: review
      by: {judge}
      check: the own check
---
Own pack.
"""

OWN_AGENT = "---\nname: own-judge\ndescription: Own agent.\n---\nOwn prompt.\n"


def _config_text(regulatory):
    lines = [
        "version: 1",
        "work_items:",
        "  provider: files",
        "companion_level: step",
        "commands:",
        '  tests: "true"',
        '  lint: "true"',
    ]
    if regulatory:
        lines.append("regulatory:")
        lines.extend(f"  - {name}" for name in regulatory)
    return "\n".join(lines) + "\n"


def _write_config(project, regulatory):
    (project / CONFIG_PATH).write_text(_config_text(regulatory), encoding="utf-8")


def _project_at_change_build_gate(tmp_path, regulatory=BOTH_PACKS):
    """A project whose `change` run has its plan and build steps done: `change-build`'s gate is due. The
    session `SESSION` is bound to the run."""
    project = make_project(tmp_path, config=_config_text(regulatory), source_root=SHIPPED_DATA_ROOT)
    added = run_ccpr(project, "item", "add", "--title", "T", "--type", "task", "--priority", "low", "--json")
    assert added.returncode == 0, added.stderr
    item_id = json.loads(added.stdout)["fields"]["id"]
    started = run_ccpr(project, "runs", "start", "change", "--work-item", item_id, "--json")
    assert started.returncode == 0, started.stderr
    run_id = json.loads(started.stdout)["run"]
    for step in ("plan", "build"):
        done = run_step_done(project, step)
        assert done.returncode == 0, done.stderr
    session.bind(project, SESSION, run_id)
    return project


@pytest.fixture(scope="module")
def shared_project(tmp_path_factory):
    return _project_at_change_build_gate(tmp_path_factory.mktemp("regulatory-shared"))


@pytest.fixture
def project(shared_project):
    """The shared project with a clean config (both packs) and no own pack or agent; tests change the files."""
    _write_config(shared_project, BOTH_PACKS)
    for rel in (".ccpr-custom/regulatory/own.md", ".ccpr-custom/agents/own-judge.md"):
        (shared_project / rel).unlink(missing_ok=True)
    return shared_project


def _payload(agent, *, session_id=SESSION, tool_name="Agent"):
    return json.dumps(
        {
            "session_id": session_id,
            "hook_event_name": "PreToolUse",
            "tool_name": tool_name,
            "tool_input": {"subagent_type": agent},
        }
    )


def _hook(project, agent, **kwargs):
    env = dict(os.environ)
    env["CLAUDE_PROJECT_DIR"] = str(project)
    return run_guard_case("team-guard", _payload(agent, **kwargs), env=env)


def _decide(project, agent, **kwargs):
    payload = json.loads(_payload(agent, **kwargs))
    payload["cwd"] = str(project)
    return team.decide(payload, data_root=data_root(), env={})


def _write_own_pack(project, judge):
    pack = project / ".ccpr-custom" / "regulatory" / "own.md"
    pack.parent.mkdir(parents=True, exist_ok=True)
    pack.write_text(OWN_PACK.format(judge=judge), encoding="utf-8")


# --- the regression: the judges the gate asks for may start ---------------------------------------------


@pytest.mark.parametrize("judge", ["qa-tester", "security-master", "ux-designer"])
def test_the_judges_of_the_due_change_build_gate_may_start_through_the_hook(project, judge):
    result = _hook(project, judge)

    assert result.returncode == 0, result.stderr
    assert f"{judge!r} is allowed in phase 'change-build'" in result.stdout


def test_the_gate_lists_the_regulatory_criteria_the_guard_takes_its_judges_from(project):
    listed = run_ccpr(project, "gate", "--list")

    assert listed.returncode == 0, listed.stderr
    ids = [line.split()[0] for line in listed.stdout.splitlines() if line.strip()]
    assert ids == ["exit[0]", "exit[1]", "exit[2]", "regulatory:gdpr[2]", "regulatory:accessibility[1]", "unchanged"]


# --- which judges, depending on the config and the phase tags ---------------------------------------------


@pytest.mark.parametrize(
    ("regulatory", "allowed", "blocked"),
    [
        pytest.param([], [], ["security-master", "ux-designer"], id="no-regulatory"),
        pytest.param(["gdpr"], ["security-master"], ["ux-designer"], id="gdpr-only"),
        pytest.param(["accessibility"], ["ux-designer"], ["security-master"], id="accessibility-only"),
    ],
)
def test_only_the_judges_of_the_packs_in_the_config_may_start(project, regulatory, allowed, blocked):
    _write_config(project, regulatory)

    for judge in allowed:
        assert _decide(project, judge).allowed, judge
    for judge in blocked:
        decision = _decide(project, judge)
        assert not decision.allowed, judge
        assert f"{judge!r} is not allowed in phase 'change-build'" in decision.reason


def test_a_pack_judge_of_a_criterion_whose_tags_do_not_match_the_phase_stays_blocked():
    resolution = resolve(data_root())
    resolved = resolution.recipes["bugfix"]
    entry = resolved.entry("fix")
    config = ProjectConfig(
        version=1, work_items=WorkItemsConfig(provider="files"), companion_level="phase", regulatory=BOTH_PACKS
    )

    criteria = gate.phase_criteria(resolution, entry, config)
    allowed = team.allowed_agents(resolved, entry, dod_due=False, criteria=criteria)

    assert "ux-designer" not in allowed
    assert "security-master" not in allowed


def test_a_shipped_agent_outside_the_team_as_judge_of_an_own_pack_may_start(project):
    _write_own_pack(project, "pentester")
    _write_config(project, ["own"])

    assert _hook(project, "pentester").returncode == 0
    assert not _decide(project, "ux-designer").allowed


def test_an_own_agent_as_judge_of_an_own_pack_is_refused_by_the_loader_and_the_guard_blocks_with_that_cause(project):
    agent = project / ".ccpr-custom" / "agents" / "own-judge.md"
    agent.parent.mkdir(parents=True, exist_ok=True)
    agent.write_text(OWN_AGENT, encoding="utf-8")
    _write_own_pack(project, "own-judge")
    _write_config(project, ["own"])

    result = _hook(project, CORE_AGENT)

    assert result.returncode == 2
    assert "regulatory pack 'own' is invalid" in result.stderr
    assert "review judge 'own-judge' is not a shipped agent" in result.stderr


# --- an invalid config or pack blocks every subagent of a bound run -------------------------------------


def _own_pack_with_invalid_criteria(project):
    pack = project / ".ccpr-custom" / "regulatory" / "own.md"
    pack.parent.mkdir(parents=True, exist_ok=True)
    pack.write_text("---\nid: own\ntitle: Own\ncriteria: nonsense\n---\nBody.\n", encoding="utf-8")
    _write_config(project, ["own"])


def _broken_yaml(project):
    (project / CONFIG_PATH).write_text("version: 1\nwork_items: [\n", encoding="utf-8")


def _schema_invalid(project):
    (project / CONFIG_PATH).write_text("version: 1\nbogus_field: true\n", encoding="utf-8")


def _unknown_pack(project):
    _write_config(project, ["nosuch"])


INVALID_STATES = [
    pytest.param(_broken_yaml, "ccpr.config.yml is invalid", id="broken-yaml"),
    pytest.param(_schema_invalid, "bogus_field", id="schema-invalid-config"),
    pytest.param(_unknown_pack, "unknown regulatory pack 'nosuch'", id="unknown-pack"),
    pytest.param(_own_pack_with_invalid_criteria, "regulatory pack 'own' is invalid", id="invalid-pack"),
]


@pytest.mark.parametrize("agent", [CORE_AGENT, TEAM_AGENT])
@pytest.mark.parametrize(("break_it", "cause"), INVALID_STATES)
def test_an_invalid_config_or_pack_blocks_every_agent_of_a_bound_run_naming_the_cause(project, break_it, cause, agent):
    break_it(project)

    result = _hook(project, agent)

    assert result.returncode == 2
    assert cause in result.stderr
    assert "repair" in result.stderr
    assert "allowed subagents" not in result.stderr  # the block is about the file, not about the agent


@pytest.mark.parametrize(("break_it", "cause"), INVALID_STATES)
def test_the_same_invalid_state_without_a_bound_run_behaves_as_before(project, break_it, cause):
    break_it(project)

    core = _decide(project, CORE_AGENT, session_id="sess-unbound")
    member = _decide(project, TEAM_AGENT, session_id="sess-unbound")
    other_tool = _decide(project, CORE_AGENT, tool_name="Bash")

    assert core.allowed
    assert not member.allowed
    assert "no run is bound to this session" in member.reason
    assert other_tool.allowed


def test_a_project_without_a_config_file_stays_allowed_for_the_team(project):
    (project / CONFIG_PATH).unlink()
    try:
        assert _decide(project, TEAM_AGENT).allowed
        assert not _decide(project, "ux-designer").allowed
    finally:
        _write_config(project, BOTH_PACKS)


def test_a_control_character_from_the_config_file_does_not_reach_the_message(project):
    (project / CONFIG_PATH).write_text('version: 1\n"bogus\\e[2Kfield": true\n', encoding="utf-8")

    decision = _decide(project, CORE_AGENT)

    assert not decision.allowed
    assert "bogus" in decision.reason
    assert "\x1b" not in decision.reason


def test_the_way_out_the_message_names_works_while_the_guard_blocks(project):
    _schema_invalid(project)
    assert not _decide(project, CORE_AGENT).allowed

    _write_config(project, BOTH_PACKS)  # the repair the message asks for

    assert _decide(project, CORE_AGENT).allowed


# --- the sweep over every shipped recipe and phase ---------------------------------------------------------


def _core_and_team_judges_without_the_packs(entry):
    allowed = set(team.CORE_PACK) | set(entry.team)
    if entry.gate_by:
        allowed.add(entry.gate_by)
    allowed.update(c.by for c in entry.manifest.exit if isinstance(c, ReviewCriterion))
    return allowed


def test_every_review_judge_the_gate_asks_for_may_start_in_every_shipped_recipe_phase():
    resolution = resolve(data_root())
    assert not resolution.errors
    config = ProjectConfig(
        version=1, work_items=WorkItemsConfig(provider="files"), companion_level="phase", regulatory=BOTH_PACKS
    )
    previously_blocked = []
    for recipe_id, resolved in sorted(resolution.recipes.items()):
        for entry in resolved.phases:
            criteria = gate.phase_criteria(resolution, entry, config)
            allowed = team.allowed_agents(resolved, entry, dod_due=False, criteria=criteria)
            for criterion_id, criterion, criterion_team in criteria:
                if not isinstance(criterion, ReviewCriterion):
                    continue
                where = f"{recipe_id}/{entry.use} {criterion_id}"
                assert criterion.by in allowed, where
                assert criterion_team == (entry.team if criterion_id.startswith("regulatory:") else None), where
                if criterion_team is not None:
                    assert criterion.fresh or criterion.by not in criterion_team, where
                if criterion.by not in _core_and_team_judges_without_the_packs(entry):
                    previously_blocked.append((recipe_id, entry.use, criterion_id))

    assert len(previously_blocked) == 10, previously_blocked
    assert {(recipe_id, phase) for recipe_id, phase, _ in previously_blocked} == {
        ("bugfix", "review"),
        ("change", "change-build"),
        ("change", "review"),
        ("software-project", "p3-ux"),
        ("software-project", "p5-sprint"),
        ("software-project", "p6-qa"),
    }


# --- guard and gate share one function ---------------------------------------------------------------------


def test_a_criterion_added_to_the_shared_function_reaches_the_gate_and_the_guard(project, monkeypatch):
    real = gate.phase_criteria
    extra = ReviewCriterion(type="review", by="pentester", check="extra")

    def with_extra(resolution, entry, config):
        return [*real(resolution, entry, config), ("regulatory:extra[0]", extra, entry.team)]

    monkeypatch.setattr(gate, "phase_criteria", with_extra)
    config_load, resolution = resolve_project(data_root(), project)
    run_id = session.bound_open_run(project, SESSION).run

    ids = [ref.id for ref in gate.list_criteria(resolution, project, run_id, config_load.config)]

    assert "regulatory:extra[0]" in ids
    assert _decide(project, "pentester").allowed


# --- end to end: the stuck run goes on ---------------------------------------------------------------------


JUDGES = ("qa-tester", "security-master", "ux-designer")
CRITERIA = ("exit[2]", "regulatory:gdpr[2]", "regulatory:accessibility[1]")


def _judge_args(verdicts):
    return [arg for criterion, verdict in zip(CRITERIA, verdicts) for arg in ("--judge", f"{criterion}={verdict}")]


def test_a_run_stuck_at_the_change_build_gate_goes_on_when_the_three_judges_pass(tmp_path):
    project = _project_at_change_build_gate(tmp_path)
    for judge in JUDGES:
        assert _hook(project, judge).returncode == 0, judge

    result = run_ccpr(project, "gate", *_judge_args(["pass"] * 3), "--non-interactive", "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["verdict"] == "passed"
    status = json.loads(run_ccpr(project, "status", "--json").stdout)
    assert status["phase"] == "review"


def test_a_run_stuck_at_the_change_build_gate_records_a_failing_verdict_of_a_regulatory_judge(tmp_path):
    project = _project_at_change_build_gate(tmp_path)
    for judge in JUDGES:
        assert _hook(project, judge).returncode == 0, judge

    result = run_ccpr(
        project, "gate", *_judge_args(["pass", "fail:no data inventory", "pass"]), "--non-interactive", "--json"
    )

    assert result.returncode == 1, result.stderr
    report = json.loads(result.stdout)
    assert report["verdict"] == "failed"
    failed = [c["id"] for c in report["criteria"] if c["status"] == "fail"]
    assert failed == ["regulatory:gdpr[2]"]
    status = json.loads(run_ccpr(project, "status", "--json").stdout)
    assert status["phase"] == "change-build"
