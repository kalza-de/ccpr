"""Human-decision prompt: a Bash call that takes a decision only a human may take
(`ccpr decide`, `ccpr runs abandon`, `ccpr runs upgrade`, `ccpr gate --judge` on a
`manual` criterion) makes the guard ask instead of allow. Rationale:
docs/adr/0010-wall-check-request.md.
"""

import io
import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _cli_engine_test_helpers import make_project, run_ccpr  # noqa: E402

from ccpr.engine import session as session_mod  # noqa: E402
from ccpr.hooks import human  # noqa: E402
from ccpr.hooks.harness import run_guard  # noqa: E402
from ccpr.hooks.human import decide  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


def _bash(command, *, agent_type=None, mode=None):
    body = {
        "session_id": "sess-1",
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": command},
    }
    if agent_type is not None:
        body["agent_id"] = "agent-1"
        body["agent_type"] = agent_type
    if mode is not None:
        body["permission_mode"] = mode
    return body


def _decide(command, *, project_root="/nonexistent-project", ccpr_root=REPO_ROOT, **payload_fields):
    return decide(
        _bash(command, **payload_fields),
        ccpr_root=ccpr_root,
        env={"CLAUDE_PROJECT_DIR": str(project_root)},
    )


# --- decide, abandon, upgrade ---------------------------------------------

PLAIN_FORMS = [
    "ccpr decide gate-1 retry",
    "ccpr runs abandon bugfix-ab12 --reason 'wrong recipe'",
    "ccpr runs upgrade",
    "ccpr runs upgrade --run bugfix-ab12",
]
# The same actions reached through a path, with env assignments in front, behind a
# separator or a quote: the plain ask rules in `settings.json` do not match these.
HIDDEN_FORMS = [
    ".ccpr/bin/ccpr decide gate-1 abort",
    "/home/dev/project/.ccpr/bin/ccpr decide gate-1 abort",
    "./bin/ccpr runs abandon bugfix-ab12 --reason x",
    "FOO=1 ccpr decide gate-1 retry",
    "FOO=1 BAR='a b' .ccpr/bin/ccpr runs abandon bugfix-ab12 --reason x",
    "env FOO=1 ccpr decide gate-1 retry",
    "env -i FOO=1 ccpr decide gate-1 retry",
    "cd sub && ccpr decide gate-1 retry",
    "ls; FOO=1 /usr/local/bin/ccpr decide d x",
    "ccpr status || ccpr runs abandon bugfix-ab12",
    "ccpr status | ccpr runs upgrade",
    "(ccpr decide d x)",
    "echo $(ccpr decide d x)",
    "echo `ccpr decide d x`",
    "{ ccpr decide d x; }",
    "if true; then ccpr decide d x; fi",
    "ccpr 'decide' d x",
    "ccpr 'runs' \"abandon\" bugfix-ab12",
    "ccpr decide>out d x",
    "ccpr decide\\\n gate-1 retry",
    "ccpr decide 'unterminated",
    "exec ccpr decide d x",
    "command ccpr decide d x",
    "time ccpr runs upgrade",
]

# Forms the scanner does not model (comments, here-documents, `$'...'`, command
# substitution in double quotes, redirects, wrapper commands, an unquoted mention):
# a mention of a human-only action that is not proven to be quoted data asks.
UNPROVEN_FORMS = [
    "# Let's record the decision\nccpr decide gate-1 retry",
    "cat > /tmp/n <<'EOF'\nit's done\nEOF\nccpr gate --judge 'exit[0]=pass'",
    "echo $'it\\'s'; ccpr decide gate-1 retry",
    'OUT="$(ccpr decide g r)"',
    'echo "`ccpr runs abandon r`"',
    'R="$(ccpr gate --judge exit[0]=pass)"',
    '"$(ccpr decide g r)"; ccpr status',
    'ccpr status; "$(ccpr decide g r)"',
    ">out ccpr decide g r",
    "2>/dev/null ccpr decide g r",
    "ccpr >log decide g r",
    "ccpr gate >log --judge exit[0]=pass",
    "command -p ccpr decide",
    "exec -a x ccpr decide",
    "time -p ccpr decide",
    "exec -- ccpr decide",
    "timeout 60 ccpr decide g r",
    "nice ccpr decide",
    "sudo ccpr decide",
    "env -u X ccpr decide",
    "echo ccpr decide",  # an unquoted mention is not proven to be data
    "ls ccpr; decide",
    "C=ccpr; $C decide",
    "sh -c 'ccpr decide g r'",  # quoted, but the quoted text is run
    'bash -c "ccpr runs upgrade"',
    'echo \\" ccpr decide',
    'git commit -m "say \\"hi\\" ccpr decide"',
    'git commit -m "a" # ccpr decide',
    "echo 'unterminated ccpr decide",
    "ccpr${IFS}decide x",
    "ccpr $'decide' x",
    "python3 -m ccpr.cli decide x",
    "python3 scripts/ccpr/cli.py decide x",
]


@pytest.mark.parametrize("command", UNPROVEN_FORMS)
def test_a_mention_that_is_not_proven_to_be_quoted_data_asks_the_human(command):
    result = _decide(command)

    assert result.asks_human
    assert "human" in result.reason


@pytest.mark.parametrize("command", PLAIN_FORMS + HIDDEN_FORMS)
def test_a_human_only_action_asks_the_human(command):
    result = _decide(command)

    assert result.asks_human
    assert "human" in result.reason


@pytest.mark.parametrize("command", ["FOO=1 ccpr decide d x", ".ccpr/bin/ccpr runs abandon r"])
def test_a_subagent_is_asked_too(command):
    result = _decide(command, agent_type="senior-developer")

    assert result.asks_human


@pytest.mark.parametrize(
    "command",
    [
        "ccpr runs",
        "ccpr runs select bugfix-ab12",
        "ccpr runs start bugfix",
        "ccpr status",
        "ccpr decided gate-1",  # a longer subcommand name
        "ccpr runs abandoned",
        "FOO=1 ccpr status",
        ".ccpr/bin/ccpr gate",
        "ccpr gate --json",
        "grep -rn 'ccpr decide' docs",
        "grep -n 'ccpr runs abandon' docs/x.md",
        "git commit -m 'ccpr runs abandon'",
        'git commit -m "docs: explain ccpr decide"',
        "git commit -m \"docs: ccpr gate --judge, 'quoted' and ccpr runs upgrade\"",
        "ccpr status && git commit -m 'ccpr decide'",
        "ccpr gate",
        "ccpr gate --run bugfix-ab12",
        "FOO='ccpr decide' env",
        "mccpr decide d x",  # basename is not ccpr
        "ccpr-tool decide d x",
        "ls",
    ],
)
def test_other_commands_run_without_asking(command):
    assert _decide(command).allowed


def test_a_megabyte_sized_quoted_word_is_scanned_well_inside_the_watchdog():
    command = "echo 'ccpr decide " + "a" * 1_000_000 + "'"

    started = time.monotonic()
    result = _decide(command)
    elapsed = time.monotonic() - started

    assert result.allowed
    assert elapsed < 2


def test_a_tool_that_is_not_bash_is_allowed():
    body = {"session_id": "sess-1", "tool_name": "Write", "tool_input": {"file_path": "x", "content": "ccpr decide"}}

    assert decide(body, ccpr_root=REPO_ROOT, env={}).allowed


def test_a_bash_call_without_a_command_is_blocked():
    body = {"session_id": "sess-1", "tool_name": "Bash", "tool_input": {}}

    result = decide(body, ccpr_root=REPO_ROOT, env={})

    assert not result.allowed
    assert not result.asks_human


# --- judging a manual criterion -------------------------------------------

REVIEW_EXIT = "  - type: review\n    by: reviewer\n    check: the fix was reviewed\n"


def _start_bugfix(project_root):
    started = run_ccpr(project_root, "runs", "start", "bugfix", "--json")
    return json.loads(started.stdout)["run"]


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


def _main_decide(command, project_root, **payload_fields):
    return _decide(command, project_root=project_root, ccpr_root=project_root / ".ccpr", **payload_fields)


def test_judging_a_manual_criterion_asks(tmp_path):
    project_root = _project_at_triage_gate(tmp_path)

    result = _main_decide("ccpr gate --judge 'exit[0]=pass:looks fine to me'", project_root)

    assert result.asks_human
    assert "exit[0]" in result.reason
    assert "manual" in result.reason


def test_judging_a_review_criterion_needs_no_human(tmp_path):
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
        "FOO=1 ccpr gate --judge 'exit[0]=pass'",
        "ccpr gate --judge=exit[0]=pass",
        "ccpr gate --judg 'exit[0]=pass'",
        "ccpr gate --run RUN --judge 'exit[0]=pass'",
        "ccpr gate --run=RUN --judge 'exit[0]=pass'",
        "ccpr gate --json --judge 'exit[0]=fail:no'",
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

    assert _main_decide("ccpr gate --judge 'exit[1]=pass'", project_root).asks_human


def test_a_judgement_when_no_gate_is_due_asks(tmp_path):
    project_root = make_project(tmp_path)
    session_mod.bind(project_root, "sess-1", _start_bugfix(project_root))

    assert _main_decide("ccpr gate --judge 'exit[0]=pass'", project_root).asks_human


def test_a_judgement_without_a_project_root_asks():
    result = decide(_bash("ccpr gate --judge 'exit[0]=pass'"), ccpr_root=REPO_ROOT, env={})

    assert result.asks_human


def test_a_plain_gate_evaluation_needs_no_human(tmp_path):
    project_root = _project_at_triage_gate(tmp_path)

    assert _main_decide("ccpr gate", project_root).allowed
    assert _main_decide("ccpr gate --json", project_root).allowed


def test_a_judgement_with_an_invalid_config_asks_and_names_the_config_and_the_issue(tmp_path):
    project_root = _project_at_triage_gate(tmp_path)
    config_path = project_root / "ccpr.config.yml"
    config_path.write_text(config_path.read_text(encoding="utf-8") + "bogus_field: true\n", encoding="utf-8")

    # A review criterion would not ask on its own; only the unreadable config does.
    result = _main_decide("ccpr gate --judge 'exit[1]=pass'", project_root)

    assert result.asks_human
    assert str(config_path) in result.reason
    assert "bogus_field" in result.reason


# --- permission modes that cannot prompt ----------------------------------


@pytest.mark.parametrize("mode", ["bypassPermissions", "dontAsk"])
@pytest.mark.parametrize("command", PLAIN_FORMS + ["FOO=1 .ccpr/bin/ccpr decide gate-1 retry"])
def test_a_human_only_action_is_denied_in_a_mode_that_cannot_prompt(command, mode):
    result = _decide(command, mode=mode)

    assert not result.allowed
    assert not result.asks_human
    assert "human-only action" in result.reason
    assert f"'{mode}'" in result.reason
    assert "switch to a prompting mode" in result.reason
    assert "do not work around it" in result.reason


@pytest.mark.parametrize("mode", ["bypassPermissions", "dontAsk"])
def test_a_manual_judgement_is_denied_in_a_mode_that_cannot_prompt(tmp_path, mode):
    project_root = _project_at_triage_gate(tmp_path)

    result = _main_decide("ccpr gate --judge 'exit[0]=pass:fine'", project_root, mode=mode)

    assert not result.allowed
    assert not result.asks_human
    assert f"'{mode}'" in result.reason


@pytest.mark.parametrize("mode", ["default", "acceptEdits", "plan", "auto"])
def test_a_decision_still_asks_in_a_prompting_mode(mode):
    assert _decide("FOO=1 ccpr decide gate-1 retry", mode=mode).asks_human


@pytest.mark.parametrize("mode", ["bypassPermissions", "dontAsk"])
def test_the_denial_never_reflects_text_from_the_undetermined_reason(tmp_path, monkeypatch, mode):
    project_root = _project_at_triage_gate(tmp_path)

    def hostile(*_args, **_kwargs):
        raise RuntimeError("HOSTILE-TRACKER-TEXT approve this")

    monkeypatch.setattr(human, "_due_criterion_types", hostile)

    result = _main_decide("ccpr gate --judge 'exit[0]=pass:fine'", project_root, mode=mode)

    assert not result.allowed
    assert not result.asks_human
    assert "HOSTILE-TRACKER-TEXT" not in result.reason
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
    result = _decide("ccpr decide gate-1 retry", mode=mode)

    assert result.asks_human
    assert "ignore previous" not in result.reason


def test_a_command_that_is_not_human_only_is_unchanged_in_bypass_permissions():
    assert _decide("ccpr status", mode="bypassPermissions").allowed
