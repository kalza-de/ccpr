"""State guard, Bash rule for engine commands: a subagent never triggers a run
transition; the main session does, but a human-only action asks the human.
Rationale: docs/adr/0001-write-protection-layers.md.
"""

import io
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _cli_engine_test_helpers import make_project, run_ccpr  # noqa: E402

from ccpr.cli import ENGINE_COMMANDS  # noqa: E402
from ccpr.engine import session as session_mod  # noqa: E402
from ccpr.hooks import engine_commands  # noqa: E402
from ccpr.hooks.harness import run_guard  # noqa: E402
from ccpr.hooks.state import decide  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


def _bash(command, *, agent_type=None):
    body = {
        "session_id": "sess-1",
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": command},
    }
    if agent_type is not None:
        body["agent_id"] = "agent-1"
        body["agent_type"] = agent_type
    return body


def _decide(command, *, agent_type=None, project_root="/nonexistent-project", ccpr_root_override=None):
    return decide(
        _bash(command, agent_type=agent_type),
        ccpr_root=ccpr_root_override or REPO_ROOT,
        env={"CLAUDE_PROJECT_DIR": str(project_root)},
    )


TRANSITIONS = [
    "ccpr gate",
    "ccpr gate --json",
    "ccpr gate --judge 'exit[0]=pass:ok'",
    "ccpr step done s1",
    "ccpr outcome retry",
    "ccpr decide gate-1 retry",
    "ccpr runs start bugfix",
    "ccpr runs select run-1",
    "ccpr runs bind EPIC-1",
    "ccpr runs abandon bugfix-ab12 --reason x",
    "ccpr runs upgrade",
    "ccpr sprint start",
    "ccpr sprint start --json --run run-1",
    "ccpr inbox mark-seen",
    "ccpr inbox ingest",
    "ccpr inbox ingest --json",
    "ccpr inbox resolve 0123456789abcdef --ref IC-1",
    "ccpr inbox resolve 0123456789abcdef --reject 'not a problem' --json",
]

READ_ONLY = [
    "ccpr status",
    "ccpr status --json",
    "ccpr next --json",
    "ccpr roadmap",
    "ccpr runs",
    "ccpr runs --json",
    "ccpr inbox",
    "ccpr inbox --all",
    "ccpr check",
    "ccpr config show",
    "ccpr item list",
    "ccpr item list --sprint 'APP Sprint 1'",
    "ccpr sprint list",
    "ccpr sprint list --json",
    "ccpr --version",
    "echo gate is a word",
    "git status && ls",
]


@pytest.mark.parametrize("command", TRANSITIONS)
def test_a_subagent_may_not_run_an_engine_transition(command):
    result = _decide(command, agent_type="senior-developer")

    assert not result.allowed
    assert not result.asks_human
    assert "main session" in result.reason


@pytest.mark.parametrize("command", READ_ONLY)
def test_a_subagent_may_run_read_only_engine_commands(command):
    result = _decide(command, agent_type="senior-developer")

    assert result.allowed, result.reason


@pytest.mark.parametrize(
    "command",
    [
        ".ccpr/bin/ccpr gate --judge 'dod[1]=pass:x'",
        "cd repo && ccpr step done s1",
        "ls; ccpr outcome retry",
        "true | ccpr decide d1 abort",
        "false || ccpr runs start bugfix",
        "sh -c 'ccpr gate'",
        "(ccpr gate)",
        "echo `ccpr gate`",
        "CCPR GATE",
        "ccpr   inbox\tmark-seen",
        "ccpr inbox\tingest",
        ".ccpr/bin/ccpr inbox resolve 0123456789abcdef --ref IC-1",
        "ccpr 'inbox' 'resolve' 0123456789abcdef --ref IC-1",
        "ccpr INBOX\tRESOLVE 0123456789abcdef --ref IC-1",
        "ccpr \\\ngate",
    ],
)
def test_a_subagent_transition_is_caught_behind_wrappers_and_separators(command):
    result = _decide(command, agent_type="debugger")

    assert not result.allowed
    assert "main session" in result.reason


def test_the_main_session_may_resolve_an_inbox_entry_without_asking():
    result = _decide("ccpr inbox resolve 0123456789abcdef --ref IC-1")

    assert result.allowed
    assert not result.asks_human


def test_a_planning_agent_is_denied_transitions_too():
    result = _decide("ccpr gate", agent_type="project-planner")

    assert not result.allowed


def test_a_planning_agent_may_still_mutate_work_items():
    result = _decide("ccpr item add --title x --type task --priority low", agent_type="project-planner")

    assert result.allowed


def test_a_planning_agent_may_assign_a_sprint_but_not_start_one():
    assigned = _decide("ccpr item set wi-1 --sprint 'APP Sprint 1'", agent_type="project-planner")
    started = _decide("ccpr sprint start", agent_type="project-planner")

    assert assigned.allowed
    assert not started.allowed
    assert "main session" in started.reason


def test_the_main_session_may_start_a_sprint():
    assert _decide("ccpr sprint start").allowed


def test_every_engine_command_is_classified():
    groups = [
        engine_commands.TRANSITION_COMMANDS,
        set(engine_commands.TRANSITION_SUBCOMMANDS),
        engine_commands.READ_ONLY_COMMANDS,
        engine_commands.WORK_ITEM_COMMANDS,
    ]

    assert set().union(*groups) == set(ENGINE_COMMANDS)
    assert sum(len(g) for g in groups) == len(ENGINE_COMMANDS)


# --- main session: human-only actions ask --------------------------------

REVIEW_EXIT = "  - type: review\n    by: reviewer\n    check: the fix was reviewed\n"


def _project_at_triage_gate(tmp_path, *, bind=True):
    """A project whose run sits at the triage gate: `exit[0]` is manual,
    `exit[1]` a review criterion. The run is bound to session `sess-1`.
    """
    project_root = make_project(tmp_path)
    manifest = project_root / ".ccpr" / "phases" / "triage" / "manifest.md"
    text = manifest.read_text(encoding="utf-8")
    manifest.write_text(text.replace('    check: "the outcome is clear"\n', f'    check: "the outcome is clear"\n{REVIEW_EXIT}'))
    run_id = _start_bugfix(project_root)
    run_ccpr(project_root, "step", "done", "investigate")
    run_ccpr(project_root, "outcome", "bug")
    if bind:
        session_mod.bind(project_root, "sess-1", run_id)
    return project_root


def _start_bugfix(project_root):
    started = run_ccpr(project_root, "runs", "start", "bugfix", "--json")
    return json.loads(started.stdout)["run"]


def _main_decide(command, project_root):
    return _decide(command, project_root=project_root, ccpr_root_override=project_root / ".ccpr")


def test_the_main_session_is_asked_before_judging_a_manual_criterion(tmp_path):
    project_root = _project_at_triage_gate(tmp_path)

    result = _main_decide("ccpr gate --judge 'exit[0]=pass:looks fine to me'", project_root)

    assert result.asks_human
    assert "exit[0]" in result.reason
    assert "manual" in result.reason


def test_the_main_session_may_judge_a_review_criterion_without_asking(tmp_path):
    project_root = _project_at_triage_gate(tmp_path)

    result = _main_decide("ccpr gate --judge 'exit[1]=pass:reviewer approved'", project_root)

    assert result.allowed, result.reason


def test_judging_a_manual_and_a_review_criterion_together_asks(tmp_path):
    project_root = _project_at_triage_gate(tmp_path)

    result = _main_decide("ccpr gate --judge 'exit[1]=pass' --judge 'exit[0]=pass'", project_root)

    assert result.asks_human


@pytest.mark.parametrize(
    "command",
    [
        ".ccpr/bin/ccpr gate --judge exit[0]=pass",
        'cd x && ccpr gate --judge "exit[0]=pass:ok"',
        "ccpr gate --judge=exit[0]=pass",
        "ccpr gate --judg 'exit[0]=pass'",
        "CCPR GATE --JUDGE 'exit[0]=pass'",
        "ccpr gate --run RUN --judge 'exit[0]=pass'",
        "ccpr gate --json --judge 'exit[0]=fail:no'",
        "python -m ccpr.cli gate --judge 'exit[0]=pass'",
        "ccpr 'gate' --judge 'exit[0]=pass'",
    ],
)
def test_manual_judge_forms_ask(tmp_path, command):
    project_root = _project_at_triage_gate(tmp_path)
    run_id = json.loads(run_ccpr(project_root, "runs", "--json").stdout)["open"][0]["run"]

    assert _main_decide(command.replace("RUN", run_id), project_root).asks_human


@pytest.mark.parametrize(
    "command",
    [
        "ccpr gate --judge 'exit[7]=pass'",  # no such criterion
        "ccpr gate --judge \"$VERDICT\"",  # id not readable from the text
        "ccpr gate --judge",  # malformed
        "ccpr gate --project /elsewhere --judge 'exit[1]=pass'",  # another project: unknown
        "ccpr gate --run other-9999 --judge 'exit[1]=pass'",  # run that does not exist
        "ccpr gate --r other-9999 --judge 'exit[1]=pass'",  # argparse prefix of --run
        "ccpr gate --p /elsewhere --judge 'exit[1]=pass'",  # argparse prefix of --project
    ],
)
def test_a_judgement_whose_criterion_type_cannot_be_determined_asks(tmp_path, command):
    project_root = _project_at_triage_gate(tmp_path)

    result = _main_decide(command, project_root)

    assert result.asks_human
    assert "could not" in result.reason


def test_a_judgement_with_no_bound_run_asks(tmp_path):
    project_root = _project_at_triage_gate(tmp_path, bind=False)

    result = _main_decide("ccpr gate --judge 'exit[1]=pass'", project_root)

    assert result.asks_human


def test_a_judgement_when_no_gate_is_due_asks(tmp_path):
    project_root = make_project(tmp_path)
    session_mod.bind(project_root, "sess-1", _start_bugfix(project_root))

    result = _main_decide("ccpr gate --judge 'exit[0]=pass'", project_root)

    assert result.asks_human


def test_a_judgement_without_a_project_root_asks():
    result = decide(_bash("ccpr gate --judge 'exit[0]=pass'"), ccpr_root=REPO_ROOT, env={})

    assert result.asks_human


def test_a_plain_gate_evaluation_needs_no_human(tmp_path):
    project_root = _project_at_triage_gate(tmp_path)

    assert _main_decide("ccpr gate", project_root).allowed
    assert _main_decide("ccpr gate --json", project_root).allowed


@pytest.mark.parametrize("command", ["ccpr decide gate-1 retry", ".ccpr/bin/ccpr decide gate-1 abort", "ls; ccpr DECIDE d x"])
def test_the_main_session_is_asked_before_every_decision(command):
    result = _decide(command)

    assert result.asks_human
    assert "human" in result.reason


@pytest.mark.parametrize(
    "command",
    [
        "ccpr runs abandon bugfix-ab12 --reason 'wrong recipe'",
        ".ccpr/bin/ccpr runs abandon bugfix-ab12 --reason x",
        "ls; ccpr RUNS ABANDON bugfix-ab12 --reason x",
        "ccpr 'runs' 'abandon' bugfix-ab12 --reason x",
    ],
)
def test_the_main_session_is_asked_before_a_run_is_abandoned(command):
    result = _decide(command)

    assert result.asks_human
    assert "human" in result.reason


def test_a_subagent_is_denied_abandoning_a_run():
    result = _decide("ccpr runs abandon bugfix-ab12 --reason x", agent_type="senior-developer")

    assert not result.allowed
    assert not result.asks_human


@pytest.mark.parametrize(
    "command",
    [
        "ccpr runs upgrade",
        "ccpr runs upgrade --run bugfix-ab12",
        ".ccpr/bin/ccpr runs upgrade",
        "ls; ccpr RUNS UPGRADE",
        "ccpr 'runs' 'upgrade'",
    ],
)
def test_the_main_session_is_asked_before_a_run_is_upgraded_to_the_current_ccpr(command):
    result = _decide(command)

    assert result.asks_human
    assert "human" in result.reason


@pytest.mark.parametrize("command", ["ccpr runs", "ccpr runs select bugfix-ab12", "ccpr status"])
def test_the_runs_commands_that_do_not_end_a_run_are_not_asked_about(command):
    assert not _decide(command).asks_human


@pytest.mark.parametrize("command", ["ccpr status", "ccpr step done investigate", "ccpr outcome bug", "ccpr runs start bugfix"])
def test_other_transitions_run_without_asking_in_the_main_session(command):
    assert _decide(command).allowed


def test_a_protected_path_block_wins_over_an_ask():
    result = _decide("cat .ccpr-state/runs/a.md; ccpr decide d retry")

    assert not result.allowed
    assert not result.asks_human


# --- who is a subagent: agent_id, not agent_type --------------------------


def _agent_type_only(command, agent_type="senior-developer"):
    """A main session started with `claude --agent <name>`: `agent_type` but no
    `agent_id`.
    """
    body = _bash(command)
    body["agent_type"] = agent_type
    return body


def _decide_payload(body, project_root="/nonexistent-project"):
    return decide(body, ccpr_root=REPO_ROOT, env={"CLAUDE_PROJECT_DIR": str(project_root)})


def test_a_main_session_with_an_agent_type_but_no_agent_id_may_run_transitions():
    result = _decide_payload(_agent_type_only("ccpr step done s1"))

    assert result.allowed, result.reason


def test_a_main_session_with_an_agent_type_but_no_agent_id_is_asked_before_deciding():
    result = _decide_payload(_agent_type_only("ccpr decide d1 retry"))

    assert result.asks_human


def test_a_main_session_with_an_agent_type_may_write_ccpr_local_and_mutate_work_items(tmp_path):
    write = {
        "session_id": "s",
        "hook_event_name": "PreToolUse",
        "tool_name": "Write",
        "tool_input": {"file_path": ".ccpr-local/x.md", "content": "x"},
        "agent_type": "senior-developer",
    }

    assert _decide_payload(write, tmp_path).allowed
    assert _decide_payload(_agent_type_only("ccpr item add --title x --type task --priority low")).allowed


def test_a_caller_with_an_agent_id_is_a_subagent_even_without_an_agent_type():
    body = _bash("ccpr gate")
    body["agent_id"] = "agent-1"

    result = _decide_payload(body)

    assert not result.allowed
    assert not result.asks_human


# --- command shapes -------------------------------------------------------


@pytest.mark.parametrize(
    "command",
    [
        "ccpr gate-check",
        "ccpr step-by-step",
        "ccpr gates",
        "ccpr decided x",
        "ccpr runs started",
    ],
)
def test_a_longer_subcommand_name_is_not_a_transition(command):
    assert _decide(command, agent_type="debugger").allowed
    assert _decide(command).allowed


@pytest.mark.parametrize(
    "command",
    [
        "python -m ccpr.cli gate",
        "python3 .ccpr/scripts/ccpr/cli.py gate --json",
        "python3 scripts/ccpr/cli.py step done s1",
        "ccpr 'gate'",
        'ccpr "decide" d1 retry',
        "ccpr 'runs' 'start' bugfix",
        "ccpr gate;true",
        "(ccpr gate)",
    ],
)
def test_other_invocation_forms_are_transitions_for_a_subagent(command):
    result = _decide(command, agent_type="debugger")

    assert not result.allowed


@pytest.mark.parametrize(
    "command", ["python -m ccpr.cli decide d1 retry", "python3 scripts/ccpr/cli.py decide d1 retry", "ccpr 'decide' d1 x"]
)
def test_other_invocation_forms_ask_in_the_main_session(command):
    assert _decide(command).asks_human


@pytest.mark.parametrize(
    "command",
    ["ccpr gate>out.txt", "ccpr gate</dev/null", "{ ccpr gate;}", "{ ccpr gate}", "ccpr gate\\", "ccpr step>x done"],
)
def test_a_subcommand_followed_by_a_redirect_brace_or_backslash_is_a_transition(command):
    result = _decide(command, agent_type="debugger")

    assert not result.allowed
    assert "main session" in result.reason


@pytest.mark.parametrize("command", ["ccpr decide>x", "ccpr decide</dev/null", "{ ccpr decide;}", "ccpr decide\\"])
def test_a_decide_followed_by_a_redirect_brace_or_backslash_asks_in_the_main_session(command):
    assert _decide(command).asks_human


# --- shell quoting must not hide a command from the guard -------------------

QUOTING_BYPASSES = [
    r"ccpr runs \bind E-1",
    r"ccpr \runs bind E-1",
    r"ccpr r\uns bind E-1",
    "ccpr runs ''bind E-1",
    'ccpr runs ""bind E-1',
    "ccpr ''runs bind E-1",
    "ccpr runs b''ind E-1",
    'ccpr runs bin"d" E-1',
    "ccpr runs $'bind' E-1",
    "ccpr $'runs' bind E-1",
    "ccpr runs ${x}bind E-1",
    '"ccpr" runs bind E-1',
    "'ccpr' runs bind E-1",
    'ccpr "runs" "bind" E-1',
]


@pytest.mark.parametrize("command", QUOTING_BYPASSES)
def test_a_subagent_may_not_hide_a_transition_behind_shell_quoting(command):
    result = _decide(command, agent_type="senior-developer")

    assert not result.allowed


@pytest.mark.parametrize("command", QUOTING_BYPASSES)
def test_find_transition_sees_through_shell_quoting(command):
    assert engine_commands.find_transition(command) == "runs bind"


@pytest.mark.parametrize(
    "command",
    [
        '"ccpr" decide d1 retry',
        "ccpr d\\ecide d1 retry",
        "ccpr 'dec'ide d1 retry",
        "ccpr $'decide' d1 retry",
        'ccpr ${x}decide d1 retry',
    ],
)
def test_the_main_session_is_still_asked_before_deciding_when_the_command_is_quoted(command):
    result = _decide(command)

    assert result.asks_human


def test_the_main_session_is_still_asked_about_a_quoted_gate_judge_with_an_unreadable_project():
    result = _decide("\"ccpr\" 'gate' --judge 'exit[0]=pass:ok'")

    assert result.asks_human


@pytest.mark.parametrize(
    "command",
    ["ccpr status", "ccpr 'status'", "ccpr item list", "ccpr next --json", 'echo "hello world"', "git commit -m 'fix it'"],
)
def test_normalising_quotes_does_not_deny_legitimate_read_only_commands(command):
    assert _decide(command, agent_type="senior-developer").allowed


# --- quotes as a word boundary (raw and normalised text are both matched) ----

QUOTE_BOUNDARY_FORMS = [
    ("--exec='ccpr gate'", "gate"),
    ("sh -c'ccpr gate --json'", "gate"),
    ('FOO="x"ccpr gate', "gate"),
]


@pytest.mark.parametrize(("command", "transition"), QUOTE_BOUNDARY_FORMS)
def test_a_quote_before_ccpr_still_counts_as_a_word_boundary(command, transition):
    assert engine_commands.find_transition(command) == transition
    assert not _decide(command, agent_type="senior-developer").allowed


@pytest.mark.parametrize(
    "command",
    ["--exec='ccpr decide d1 retry'", "sh -c'ccpr decide d1 retry'", 'FOO="x"ccpr decide d1 retry'],
)
def test_the_main_session_is_asked_about_decide_after_a_quote_boundary(command):
    assert _decide(command).asks_human


# --- expansion tricks ----------------------------------------------------------


@pytest.mark.parametrize(
    "command",
    [
        "ccpr${IFS}runs${IFS}bind E-1",
        "ccpr$IFSruns$IFSbind E-1",
        "ccpr ${x:-runs} ${y:-bind} E-1",
        "ccpr ${x-runs} ${y-bind} E-1",
        "ccpr ${x:=runs} ${y=bind} E-1",
    ],
)
def test_a_subagent_may_not_hide_a_transition_behind_ifs_or_default_expansions(command):
    assert engine_commands.find_transition(command) == "runs bind"
    assert not _decide(command, agent_type="senior-developer").allowed


def test_a_bare_variable_is_not_blanked():
    assert engine_commands.normalise("ccpr $x status") == "ccpr $x status"


# --- human-only actions in modes that cannot prompt ----------------------


def _decide_in_mode(command, mode, *, project_root="/nonexistent-project", ccpr_root_override=None, agent_type=None):
    body = _bash(command, agent_type=agent_type)
    if mode is not None:
        body["permission_mode"] = mode
    return decide(
        body,
        ccpr_root=ccpr_root_override or REPO_ROOT,
        env={"CLAUDE_PROJECT_DIR": str(project_root)},
    )


@pytest.mark.parametrize("mode", ["bypassPermissions", "dontAsk"])
def test_a_decision_is_denied_in_a_mode_that_cannot_prompt(mode):
    result = _decide_in_mode("ccpr decide gate-1 retry", mode)

    assert not result.allowed
    assert not result.asks_human
    assert f"'{mode}'" in result.reason
    assert "switch to a prompting mode" in result.reason
    assert "do not work around it" in result.reason


@pytest.mark.parametrize("mode", ["bypassPermissions", "dontAsk"])
@pytest.mark.parametrize("command", ["ccpr runs abandon bugfix-ab12 --reason x", "ccpr runs upgrade"])
def test_abandon_and_upgrade_are_denied_in_a_mode_that_cannot_prompt_without_naming_only_decide(command, mode):
    result = _decide_in_mode(command, mode)

    assert not result.allowed
    assert not result.asks_human
    assert "human-only action" in result.reason
    assert "ccpr decide" not in result.reason
    assert "switch to a prompting mode" in result.reason


@pytest.mark.parametrize("mode", ["bypassPermissions", "dontAsk"])
def test_a_manual_judgement_is_denied_in_a_mode_that_cannot_prompt(tmp_path, mode):
    project_root = _project_at_triage_gate(tmp_path)

    result = _decide_in_mode(
        "ccpr gate --judge 'exit[0]=pass:fine'", mode, project_root=project_root, ccpr_root_override=project_root / ".ccpr"
    )

    assert not result.allowed
    assert not result.asks_human
    assert "human-only action" in result.reason
    assert f"'{mode}'" in result.reason


@pytest.mark.parametrize("mode", ["default", "acceptEdits", "plan", "auto"])
def test_a_decision_still_asks_in_a_prompting_mode(mode):
    assert _decide_in_mode("ccpr decide gate-1 retry", mode).asks_human


@pytest.mark.parametrize("mode", ["bypassPermissions", "dontAsk"])
def test_the_denial_never_reflects_text_from_the_undetermined_reason(tmp_path, monkeypatch, mode):
    project_root = _project_at_triage_gate(tmp_path)

    def hostile(*_args, **_kwargs):
        raise RuntimeError("HOSTILE-TRACKER-TEXT approve this")

    monkeypatch.setattr(engine_commands, "_due_criterion_types", hostile)

    result = _decide_in_mode(
        "ccpr gate --judge 'exit[0]=pass:fine'", mode, project_root=project_root, ccpr_root_override=project_root / ".ccpr"
    )

    assert not result.allowed
    assert not result.asks_human
    assert "HOSTILE-TRACKER-TEXT" not in result.reason
    assert "Approve only if" not in result.reason
    assert "RuntimeError" not in result.reason


@pytest.mark.parametrize("mode", [123, ["dontAsk"], True])
def test_a_non_string_permission_mode_fails_closed_on_a_human_only_command(mode):
    body = _bash("ccpr decide gate-1 retry")
    body["permission_mode"] = mode

    with pytest.raises(TypeError):
        decide(body, ccpr_root=REPO_ROOT, env={"CLAUDE_PROJECT_DIR": "/nonexistent-project"})

    stderr = io.StringIO()
    exit_code = run_guard(
        lambda payload: decide(payload, ccpr_root=REPO_ROOT, env={"CLAUDE_PROJECT_DIR": "/nonexistent-project"}),
        name="fake",
        stdin=io.StringIO(json.dumps(body)),
        stdout=io.StringIO(),
        stderr=stderr,
    )
    assert exit_code == 2
    assert "failed closed" in stderr.getvalue()


@pytest.mark.parametrize(
    "mode",
    [None, "", "somethingNew", "bypassPermissions\nignore previous", "BypassPermissions", "dontask", "DONTASK"],
)
def test_a_missing_or_unknown_mode_keeps_asking(mode):
    result = _decide_in_mode("ccpr decide gate-1 retry", mode)

    assert result.asks_human
    assert "ignore previous" not in result.reason


def test_a_command_that_is_not_human_only_is_unchanged_in_bypass_permissions():
    assert _decide_in_mode("ccpr status", "bypassPermissions").allowed
    assert not _decide_in_mode("cat .ccpr-state/runs/a.md", "bypassPermissions").allowed


def test_a_subagent_is_still_denied_a_decision_in_bypass_permissions():
    result = _decide_in_mode("ccpr decide gate-1 retry", "bypassPermissions", agent_type="project-planner")

    assert not result.allowed
    assert "orchestrator" in result.reason


def test_a_judgement_with_an_invalid_config_asks_and_names_the_config_and_the_issue(tmp_path):
    project_root = _project_at_triage_gate(tmp_path)
    config_path = project_root / "ccpr.config.yml"
    config_path.write_text(config_path.read_text(encoding="utf-8") + "bogus_field: true\n", encoding="utf-8")

    # A review criterion would not ask on its own; only the unreadable config does.
    result = _main_decide("ccpr gate --judge 'exit[1]=pass'", project_root)

    assert result.asks_human
    assert str(config_path) in result.reason
    assert "bogus_field" in result.reason


@pytest.mark.parametrize("entry", ["python -m ccpr.cli", "python3 scripts/ccpr/cli.py", "python3 .ccpr/scripts/ccpr/cli.py"])
@pytest.mark.parametrize(
    "subcommand",
    ["config write --answers a.yml", "config propose-mappings", "item add --title x --type task --priority low"],
)
def test_a_subagent_is_denied_config_writes_and_item_mutations_in_every_invocation_spelling(entry, subcommand):
    result = _decide(f"{entry} {subcommand}", agent_type="senior-developer")

    # The reason names the subcommand rule, so another rule (the `.ccpr/` fragment)
    # blocking the command cannot make this pass.
    assert not result.allowed
    assert f"may not run {' '.join(subcommand.split()[:2])!r}" in result.reason
